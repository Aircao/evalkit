"""Declarative manifest loader (borrowed from Cordis 5.2.2, simplified).

The Cordis component loader separates *imperative* fiber operations (the core
library) from *declarative* orchestration: an orchestrator writes the desired
composition as a persistent record, and the loader translates changes to that
record into the minimum set of operations — reconciling incrementally rather
than tearing everything down and rebuilding it (Cordis 5.2.1, Theorem 73).

Here the "record" is a YAML manifest and the "fiber" is its parsed+validated
form. :class:`ManifestRegistry` keeps one :class:`ManifestEntry` per manifest,
keyed by the file's stem as its stable reconciliation key, and a content digest
drives the change detection: a manifest that has not changed is a no-op, and a
changed one is re-validated and swapped in place without disturbing the others.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

from .manifest import ConfigDrivenAdapter, TRANSFORM_REGISTRY, validate_manifest
from .registry import Registry
from .schema import REFERENCE_KINDS


class ReloadStatus(Enum):
    ADDED = "added"      # key was not previously loaded
    NOOP = "noop"        # digest unchanged; nothing re-parsed
    REPLACED = "replaced"  # digest changed; entry re-validated and swapped in


@dataclass(frozen=True)
class ManifestEntry:
    key: str          # reconciliation key (path stem by default)
    path: Path
    schema: str
    digest: str       # sha256 of the raw bytes, for change detection
    data: dict        # parsed + validated manifest


def _parse(path: Path, transforms: Registry, reference_kinds: Registry) -> tuple[str, str, dict]:
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    data = yaml.safe_load(raw.decode("utf-8"))
    validate_manifest(data, transforms, reference_kinds)
    return digest, data.get("schema", "evalkit/v1"), data


class ManifestRegistry:
    """Owns the loaded manifests and reconciles them against their files.

    Reconciliation is *incremental*: a change to one file re-parses and
    replaces only that entry; every other entry keeps its already-validated
    data. An entry built from ``entry.data`` (see :meth:`adapter`) performs no
    file I/O, since the manifest was already validated at :meth:`reconcile`
    time."""

    def __init__(
        self,
        transforms: Registry = TRANSFORM_REGISTRY,
        reference_kinds: Registry = REFERENCE_KINDS,
    ):
        self.transforms = transforms
        self.reference_kinds = reference_kinds
        self._entries: dict[str, ManifestEntry] = {}

    def reconcile(self, path: str | Path, key: str | None = None) -> tuple[ManifestEntry, ReloadStatus]:
        path = Path(path)
        key = key or path.stem
        digest, schema, data = _parse(path, self.transforms, self.reference_kinds)

        existing = self._entries.get(key)
        if existing is None:
            entry = ManifestEntry(key=key, path=path, schema=schema, digest=digest, data=data)
            self._entries[key] = entry
            return entry, ReloadStatus.ADDED
        if existing.digest == digest:
            return existing, ReloadStatus.NOOP
        entry = ManifestEntry(key=key, path=path, schema=schema, digest=digest, data=data)
        self._entries[key] = entry
        return entry, ReloadStatus.REPLACED

    def adapter(self, path: str | Path, reader, key: str | None = None) -> ConfigDrivenAdapter:
        """Reconcile ``path`` and return an adapter over its validated data.

        The adapter is constructed from ``entry.data`` (already parsed and
        validated), so iteration performs no additional file access."""
        entry, _ = self.reconcile(path, key)
        return ConfigDrivenAdapter(entry.data, reader, namespace=entry.key)

    def get(self, key: str) -> ManifestEntry:
        return self._entries[key]

    def keys(self) -> list[str]:
        return sorted(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: str) -> bool:
        return key in self._entries
