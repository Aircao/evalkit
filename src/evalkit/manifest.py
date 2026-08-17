"""Config-driven DatasetAdapter engine.

Structure (field extraction, renaming, nested construction) lives in a YAML
manifest. The handful of things that genuinely need code — hashing, bullet
splitting, id-precision QA, task_type routing rules — are named transforms
in :data:`TRANSFORM_REGISTRY`, referenced by name from the manifest. Adding a
new academic dataset is "write a manifest", not "write a mapper function".

A manifest is now validated at load time (:func:`load_manifest`): an unknown
transform or reference kind raises a typed error immediately, instead of a
bare ``KeyError`` on the first normalized row.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .checks import run_checks
from .registry import ComponentNotFound, Registry
from .schema import REFERENCE_KINDS, Example, Input, LayerRefs

SCHEMA_VERSIONS = {"evalkit/v1"}


class ManifestError(ValueError):
    """A manifest is structurally invalid (bad schema, missing keys, ...)."""


@dataclass(frozen=True)
class CorruptedId:
    """Returned by ``fix_scientific_notation_id`` when a source id has already
    lost precision (a float serialized into scientific notation). Carries the
    corrupted string so callers can *see* what was dropped, instead of the id
    silently turning into ``None``."""

    raw: str


def get_by_dotpath(row: dict, path: str) -> Any:
    cur = row
    for part in path.split("."):
        if cur is None:
            return None
        cur = cur.get(part) if isinstance(cur, dict) else getattr(cur, part, None)
    return cur


def split_bullets(text: str | None) -> list[dict]:
    """personalization_insights → input-embedded RubricRef criteria.
    No author-assigned points (unlike HealthBench), so weight defaults to 1."""
    if not text:
        return []
    return [
        {"criterion": line.strip().lstrip("-").strip(), "points": 1, "tags": []}
        for line in text.splitlines()
        if line.strip().startswith("-")
    ]


_SCIENTIFIC_NOTATION = re.compile(r"^\d(\.\d+)?e\+\d+$", re.IGNORECASE)


def fix_scientific_notation_id(raw_id: Any) -> str | CorruptedId | None:
    """DATA_DECONSTRUCTION.md finding: some session_ids were serialized as
    floats and already lost precision (e.g. "2.911267161e+38"). There is no
    way to recover the original — return a :class:`CorruptedId` marker (not a
    silent ``None``) so the caller can flag/drop *and* keep the corrupted
    string for forensics."""
    if raw_id is None:
        return None
    s = str(raw_id)
    if _SCIENTIFIC_NOTATION.match(s):
        return CorruptedId(s)
    return s


def one_indexed_to_zero_indexed_or_none(value: Any) -> int | None:
    """MedMCQA's `cop` is 1-4, but the test split uses -1 as a sentinel for
    "answer withheld" (see BENCHMARK_DESIGN_PRINCIPLES.md #6 — a real,
    field-level implementation of a private holdout). Normalize both the
    off-by-one indexing *and* the sentinel here, once, so ChoiceLogprobScorer
    never has to know per-dataset indexing conventions."""
    if value is None:
        return None
    v = int(value)
    return None if v < 0 else v - 1


TRANSFORM_REGISTRY = Registry("transform")

TRANSFORM_REGISTRY.register(
    "sha1", lambda s: hashlib.sha1((s or "").encode()).hexdigest(), provides=("transform:sha1",)
)
TRANSFORM_REGISTRY.register(
    "split_bullets", split_bullets, provides=("transform:split_bullets",)
)
TRANSFORM_REGISTRY.register(
    "fix_scientific_notation_id",
    fix_scientific_notation_id,
    provides=("transform:fix_scientific_notation_id",),
)
TRANSFORM_REGISTRY.register(
    "json_loads", lambda s: json.loads(s) if s else None, provides=("transform:json_loads",)
)
TRANSFORM_REGISTRY.register(
    "identity", lambda s: s, provides=("transform:identity",)
)
TRANSFORM_REGISTRY.register(
    "to_int",
    lambda s: int(s) if s is not None and str(s).strip() != "" else None,
    provides=("transform:to_int",),
)
TRANSFORM_REGISTRY.register(
    "one_indexed_to_zero_indexed_or_none",
    one_indexed_to_zero_indexed_or_none,
    provides=("transform:one_indexed_to_zero_indexed_or_none",),
)


def _iter_transform_names(spec: Any) -> list[str]:
    """Collect every ``transform: <name>`` referenced in a spec tree."""
    if isinstance(spec, dict):
        names = []
        if "transform" in spec and isinstance(spec["transform"], str):
            names.append(spec["transform"])
        for value in spec.values():
            names.extend(_iter_transform_names(value))
        return names
    if isinstance(spec, list):
        return [n for value in spec for n in _iter_transform_names(value)]
    return []


def validate_manifest(
    manifest: dict,
    transforms: Registry = TRANSFORM_REGISTRY,
    reference_kinds: Registry = REFERENCE_KINDS,
) -> None:
    """Raise a typed error the moment a manifest names something that does
    not exist — before any row is ever normalized."""
    if not isinstance(manifest, dict) or not manifest:
        raise ManifestError("manifest must be a non-empty mapping")

    schema = manifest.get("schema", "evalkit/v1")
    if schema not in SCHEMA_VERSIONS:
        raise ManifestError(
            f"unsupported manifest schema {schema!r}; expected one of {sorted(SCHEMA_VERSIONS)}"
        )

    if "id" not in manifest:
        raise ManifestError("manifest must declare an 'id' field spec")
    if "input" not in manifest:
        raise ManifestError("manifest must declare an 'input' mapping")
    if not ("task_type" in manifest or "task_type_rules" in manifest):
        raise ManifestError("manifest must declare 'task_type' or 'task_type_rules'")

    ref_specs = manifest["references"] if "references" in manifest else [manifest["reference"]]
    if not ref_specs:
        raise ManifestError("manifest must declare 'reference' or 'references'")

    for name in _iter_transform_names(manifest):
        if name not in transforms:
            raise ComponentNotFound(f"unknown transform: {name!r}")

    for ref_spec in ref_specs:
        kind = ref_spec.get("kind")
        if kind not in reference_kinds:
            raise ComponentNotFound(f"unknown reference kind: {kind!r}")


def load_manifest(
    source: str | Path | dict,
    transforms: Registry = TRANSFORM_REGISTRY,
    reference_kinds: Registry = REFERENCE_KINDS,
) -> dict:
    """Parse (or accept) a manifest and validate it before returning."""
    if isinstance(source, (str, Path)):
        with open(source) as f:
            manifest = yaml.safe_load(f)
    else:
        manifest = source
    validate_manifest(manifest, transforms, reference_kinds)
    return manifest


def resolve(spec: Any, row: dict) -> Any:
    if isinstance(spec, str):
        return get_by_dotpath(row, spec)
    if "compose" in spec:
        # gather several scalar fields into one list — e.g. MedMCQA's
        # opa/opb/opc/opd, which don't arrive as a single choices field.
        return [resolve(sub, row) for sub in spec["compose"]]
    if "value" in spec:
        value = spec["value"]
    else:
        value = get_by_dotpath(row, spec["path"])
    if "transform" in spec:
        value = TRANSFORM_REGISTRY.resolve(spec["transform"])(value)
    return value


def resolve_task_type(manifest: dict, row: dict) -> str:
    if "task_type" in manifest:
        return manifest["task_type"]
    for rule in manifest.get("task_type_rules", []):
        if "default" in rule:
            return rule["default"]
        val = get_by_dotpath(row, rule["if_present"])
        if val is not None and str(val).strip() not in ("", "."):
            return rule["then"]
    return "unknown"


def resolve_identity(
    manifest: dict, row: dict, namespace: str | None = None
) -> tuple[str | None, Any, str]:
    """Resolve an example's identity into ``(uid, source_id, trust)``.

    ``uid`` is the engine's canonical, always-string identity — uniform in type
    and, when ``namespace`` is supplied, disambiguated across datasets. The raw
    source id is demoted to ``source_id`` (type preserved) with a ``trust``
    marker ("trusted" | "corrupted" | "missing"), so a corrupted id is flagged
    rather than silently dropped.
    """
    if "id" not in manifest:
        return None, None, "missing"

    raw = resolve(manifest["id"], row)
    if isinstance(raw, CorruptedId):
        return None, raw.raw, "corrupted"
    if raw is None:
        return None, None, "missing"
    value = str(raw)
    uid = f"{namespace}:{value}" if namespace else value
    return uid, raw, "trusted"


def build_example(
    manifest: dict, row: dict, source_meta: dict | None = None, namespace: str | None = None
) -> Example:
    input_obj = Input(**{k: resolve(v, row) for k, v in manifest.get("input", {}).items()})

    ref_specs = manifest["references"] if "references" in manifest else [manifest["reference"]]
    references = []
    for ref_spec in ref_specs:
        kind = ref_spec["kind"]
        fields = {k: resolve(v, row) for k, v in ref_spec.items() if k != "kind"}
        references.append(REFERENCE_KINDS.resolve(kind)(**fields))

    layers = {k: resolve(v, row) for k, v in manifest.get("layers", {}).items()}
    meta = {k: resolve(v, row) for k, v in manifest.get("meta", {}).items()}
    if source_meta:
        meta = {**source_meta, **meta}

    uid, source_id, trust = resolve_identity(manifest, row, namespace)
    meta["source_id"] = source_id
    meta["source_id_trust"] = trust

    return Example(
        uid=uid,
        id=uid,
        task_type=resolve_task_type(manifest, row),
        input=input_obj,
        references=references,
        layers=LayerRefs(**layers),
        meta=meta,
    )


class ConfigDrivenAdapter:
    """DatasetAdapter implementation: manifest + a row reader = iter_examples().
    The reader supplies (row, source_meta) pairs; row is a flat-ish dict the
    manifest's dot-paths can walk (readers.py does any format-specific
    flattening, e.g. XML-tag extraction for production logs, before this).

    ``manifest`` may be a path (str/Path) or an already-loaded dict; either
    way it is validated at construction time. ``namespace`` (e.g. a manifest's
    entry key) disambiguates ``Example.uid`` across datasets."""

    def __init__(self, manifest: str | Path | dict, reader, namespace: str | None = None):
        self.manifest = load_manifest(manifest)
        self.reader = reader
        self.namespace = namespace

    def iter_examples(self):
        for row, source_meta in self.reader():
            example = build_example(self.manifest, row, source_meta, namespace=self.namespace)
            run_checks(example, self.manifest)
            yield example
