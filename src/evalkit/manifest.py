"""Config-driven DatasetAdapter engine.

Structure (field extraction, renaming, nested construction) lives in a YAML
manifest. The handful of things that genuinely need code — hashing, bullet
splitting, id-precision QA, task_type routing rules — are named transforms
in TRANSFORM_REGISTRY, referenced by name from the manifest. Adding a new
academic dataset is "write a manifest", not "write a mapper function".
"""

import hashlib
import json
import re
from typing import Any

import yaml

from .schema import REFERENCE_CONSTRUCTORS, Example, Input, LayerRefs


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


def fix_scientific_notation_id(raw_id: Any) -> str | None:
    """DATA_DECONSTRUCTION.md finding: some session_ids were serialized as
    floats and already lost precision (e.g. "2.911267161e+38"). There is no
    way to recover the original — return None so callers can flag/drop
    instead of silently trusting a corrupted id."""
    s = str(raw_id) if raw_id is not None else ""
    if re.match(r"^\d(\.\d+)?e\+\d+$", s, re.IGNORECASE):
        return None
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


TRANSFORM_REGISTRY = {
    "sha1": lambda s: hashlib.sha1((s or "").encode()).hexdigest(),
    "split_bullets": split_bullets,
    "fix_scientific_notation_id": fix_scientific_notation_id,
    "json_loads": lambda s: json.loads(s) if s else None,
    "identity": lambda s: s,
    "to_int": lambda s: int(s) if s is not None and str(s).strip() != "" else None,
    "one_indexed_to_zero_indexed_or_none": one_indexed_to_zero_indexed_or_none,
}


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
        value = TRANSFORM_REGISTRY[spec["transform"]](value)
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


def build_example(manifest: dict, row: dict, source_meta: dict | None = None) -> Example:
    input_obj = Input(**{k: resolve(v, row) for k, v in manifest.get("input", {}).items()})

    ref_specs = manifest["references"] if "references" in manifest else [manifest["reference"]]
    references = []
    for ref_spec in ref_specs:
        kind = ref_spec["kind"]
        fields = {k: resolve(v, row) for k, v in ref_spec.items() if k != "kind"}
        references.append(REFERENCE_CONSTRUCTORS[kind](**fields))

    layers = {k: resolve(v, row) for k, v in manifest.get("layers", {}).items()}
    meta = {k: resolve(v, row) for k, v in manifest.get("meta", {}).items()}
    if source_meta:
        meta = {**source_meta, **meta}

    example_id = resolve(manifest["id"], row) if "id" in manifest else None

    return Example(
        id=example_id,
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
    flattening, e.g. XML-tag extraction for production logs, before this)."""

    def __init__(self, manifest_path: str, reader):
        with open(manifest_path) as f:
            self.manifest = yaml.safe_load(f)
        self.reader = reader

    def iter_examples(self):
        for row, source_meta in self.reader():
            yield build_example(self.manifest, row, source_meta)
