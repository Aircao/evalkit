# evalkit

Config-driven benchmark manifest engine. Structure (field extraction, renaming,
nested construction) lives in a YAML manifest; the handful of things that need
code — hashing, bullet splitting, id-precision QA, `task_type` routing — are
named transforms in `TRANSFORM_REGISTRY`. Adding a new academic dataset is
"write a manifest", not "write a mapper function".

## What this repo ships

- `src/evalkit/manifest.py` — the engine: dotpath resolution, transforms,
  `build_example`, and `ConfigDrivenAdapter`. Manifests are validated at load
  time (unknown transform/reference kind raises a typed error, not a `KeyError`).
  `build_example` assigns a canonical, always-string `Example.uid` (namespaced by
  manifest entry when run through the loader) and demotes the raw source id to
  `meta.source_id` + `meta.source_id_trust` (`trusted`/`corrupted`/`missing`).
- `src/evalkit/schema.py` — canonical `Example`/`Input`/`LayerRefs` and the nine
  polymorphic `Reference` kinds (`Example.uid` is the canonical identity;
  `Example.id` is a deprecated alias of it).
- `src/evalkit/readers.py` — per-format row readers (parquet/jsonl/csv/prod-log);
  parquet streams via `ParquetFile.iter_batches` instead of loading whole shards.
- `src/evalkit/registry.py` — a unified component `Registry` (name + `provides`/
  `requires` spec) that replaces the old ad-hoc dicts and gives future
  scorers/LayerResolvers a structural contract.
- `src/evalkit/checks.py` — declarative per-example self-consistency checks
  (`constraints:` in a manifest): gold spans must anchor in the passage, choice
  indices in range, rubric criteria well-formed, test tiers balanced. A violated
  constraint raises `ConstraintViolation` at iteration time.
- `src/evalkit/loader.py` — `ManifestRegistry`, a declarative loader with
  digest-driven incremental reconciliation (add/no-op/replace per entry).
- `manifests/` — ten YAML manifests (schema `evalkit/v1`).
- `scripts/smoke_test.py` — normalizes the first real example of each dataset
  and checks the loader/registry invariants.
- `scripts/design_audit.py` — the elegance gate (DESIGN.md §6/§9): asserts the
  one-dispatch / one-failure-policy / symmetric-registry / closed-surface
  invariants mechanically. FAIL = a new elegance violation.

## Run

```bash
python3 scripts/smoke_test.py
```

The smoke test reads real datasets from paths that are currently hardcoded
(`/mnt/data2/Admin/benchs/papers/datasets`, `/home/Admin/benchs/dataset1.jsonl`).
Point `DATASETS_DIR` elsewhere if your data lives somewhere else.

## Scope

This repo currently implements the *ingestion/normalization* half of the
pipeline: raw rows → canonical `Example` objects. Scoring (`*Scorer`),
layer resolution (`LayerResolver`), and prediction (`Predictor`) are referenced
in the schema/docstrings but live in the downstream components not yet included
here.

## Documentation

Rendered HTML docs (overview / architecture / layering / scorers / examples)
live in the repo root and are published via GitHub Pages.
