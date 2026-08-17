"""Proves the manifest engine actually normalizes real local files into
Example objects — not just aspirational YAML — and exercises the loader /
registry invariants (digest-driven reconciliation, typed validation errors)
plus id provenance (canonical uid + source_id/source_id_trust in meta).
Run: python3 smoke_test.py
"""

import re
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from evalkit import (  # noqa: E402
    ComponentNotFound,
    ConstraintViolation,
    Example,
    Input,
    ManifestError,
    ReloadStatus,
    run_checks,
)
from evalkit.loader import ManifestRegistry  # noqa: E402
from evalkit.manifest import load_manifest  # noqa: E402
from evalkit.schema import ChoiceRef, TypedSpanRef  # noqa: E402
from evalkit.readers import (  # noqa: E402
    csv_reader,
    jsonl_reader,
    parquet_reader,
    prod_log_reader,
)

DATASETS_DIR = Path("/mnt/data2/Admin/benchs/papers/datasets")
MANIFESTS_DIR = ROOT / "manifests"


def show(name, example):
    d = asdict(example)
    d["input"] = {k: (str(v)[:80] + "…" if isinstance(v, (str, bytes)) and len(str(v)) > 80 else v)
                  for k, v in d["input"].items() if v is not None}
    for ref in d["references"]:
        for k, v in list(ref.items()):
            if isinstance(v, str) and len(v) > 80:
                ref[k] = v[:80] + "…"
    print(f"\n=== {name} ===")
    print(f"  uid={d['uid']!r}  source_id={d['meta'].get('source_id')!r}  trust={d['meta'].get('source_id_trust')!r}  task_type={d['task_type']!r}")
    print(f"  input={d['input']}")
    for ref in d["references"]:
        print(f"  reference[{ref['kind']}]={ {k: v for k, v in ref.items() if k != 'kind'} }")


def first(adapter):
    return next(adapter.iter_examples())


CASES = [
    ("MMLU/college_medicine", "mmlu.yaml",
     lambda: parquet_reader([("test", str(DATASETS_DIR / "MMLU/college_medicine/test-00000-of-00001.parquet"))])),
    ("HellaSwag", "hellaswag.yaml",
     lambda: parquet_reader([("validation", str(DATASETS_DIR / "HellaSwag/data/validation-00000-of-00001.parquet"))])),
    ("DROP", "drop.yaml",
     lambda: parquet_reader([("validation", str(DATASETS_DIR / "DROP/data/validation-00000-of-00001.parquet"))])),
    ("MedMCQA (test split — expect gold_index=None)", "medmcqa.yaml",
     lambda: parquet_reader([("test", str(DATASETS_DIR / "medical/MedMCQA/data/test-00000-of-00001.parquet"))])),
    ("CodeContests", "code_contests.yaml",
     lambda: parquet_reader([("train", str(DATASETS_DIR / "CodeContests/data/train-00010-of-00039-6de28ba20654f69b.parquet"))])),
    ("ChartQA", "chartqa.yaml",
     lambda: parquet_reader([("train", str(DATASETS_DIR / "ChartQA/data/train-00001-of-00003.parquet"))])),
    ("HealthBench", "healthbench.yaml",
     lambda: jsonl_reader(str(DATASETS_DIR / "medical/HealthBench/2025-05-07-06-14-12_oss_eval.jsonl"))),
    ("ACI-Bench", "aci_bench.yaml",
     lambda: parquet_reader([("test1", str(DATASETS_DIR / "medical/ACI-Bench/aci/test1.parquet"))])),
    ("MTS-Dialog", "mts_dialog.yaml",
     lambda: csv_reader(str(DATASETS_DIR / "medical/MTS-Dialog-Clinical-Note/MTS-Dialog-TrainingSet (SDHP).csv"))),
    ("Production log (dataset1.jsonl)", "prod_log.yaml",
     lambda: prod_log_reader("/home/Admin/benchs/dataset1.jsonl")),
]


def check_loader_invariants():
    """Digest-driven reconciliation + typed validation failures at load time."""
    print("\n--- loader / registry invariants ---")

    # Reconciliation: ADDED → NOOP (unchanged) → REPLACED (touched).
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "tmp_manifest.yaml"
        path.write_text(
            "schema: evalkit/v1\nid: x\ninput: {}\ntask_type: t\n"
            "reference: {kind: choice, choices: c, gold_index: 0}\n"
        )
        registry = ManifestRegistry()
        _, s0 = registry.reconcile(path)
        _, s1 = registry.reconcile(path)
        path.write_text(path.read_text() + "\n# touched\n")
        _, s2 = registry.reconcile(path)
        assert (s0, s1, s2) == (ReloadStatus.ADDED, ReloadStatus.NOOP, ReloadStatus.REPLACED), (s0, s1, s2)
        print(f"  reconciliation ADDED→NOOP→REPLACED ok ({len(registry)} entry)")

    # Unknown reference kind fails typed at load time.
    try:
        load_manifest({"schema": "evalkit/v1", "id": "x", "input": {}, "task_type": "t",
                       "reference": {"kind": "nope"}})
        raise AssertionError("unknown reference kind was not rejected")
    except ComponentNotFound:
        print("  unknown reference kind → ComponentNotFound ok")

    # Unknown transform fails typed at load time.
    try:
        load_manifest({"schema": "evalkit/v1", "id": {"path": "a", "transform": "nope"},
                       "input": {}, "task_type": "t",
                       "reference": {"kind": "choice", "choices": "c", "gold_index": 0}})
        raise AssertionError("unknown transform was not rejected")
    except ComponentNotFound:
        print("  unknown transform → ComponentNotFound ok")

    # Unsupported schema version fails typed at load time.
    try:
        load_manifest({"schema": "evalkit/v99", "id": "x", "input": {}, "task_type": "t",
                       "reference": {"kind": "choice", "choices": "c", "gold_index": 0}})
        raise AssertionError("unsupported schema was not rejected")
    except ManifestError:
        print("  unsupported schema → ManifestError ok")


def check_id_provenance(examples):
    """Canonical uid is uniform; source id is demoted to typed provenance."""
    print("\n--- id provenance ---")

    hs = examples["HellaSwag"]
    assert hs.uid == "hellaswag:24", hs.uid
    assert hs.meta["source_id"] == 24 and isinstance(hs.meta["source_id"], int)
    assert hs.meta["source_id_trust"] == "trusted"

    mts = examples["MTS-Dialog"]
    assert mts.uid == "mts_dialog:0" and isinstance(mts.uid, str), mts.uid

    pl = examples["Production log (dataset1.jsonl)"]
    assert pl.uid is None and pl.id is None, (pl.uid, pl.id)
    assert pl.meta["source_id_trust"] == "corrupted"
    assert re.match(r"^\d(\.\d+)?e\+\d+$", str(pl.meta["source_id"]), re.IGNORECASE)
    print(f"  HellaSwag uid={hs.uid!r} source_id={hs.meta['source_id']!r} (int preserved)")
    print(f"  MTS-Dialog uid={mts.uid!r} (str)")
    print(f"  prod_log uid={pl.uid!r} trust={pl.meta['source_id_trust']!r} raw={pl.meta['source_id']!r}")


def check_constraints():
    """Declarative self-consistency checks (borrowed from clinicianbench)."""
    print("\n--- constraints (self-consistency) ---")

    # A declared constraint that is violated raises at iteration time.
    bad = Example(input=Input(), references=[ChoiceRef(choices=["a", "b"], gold_index=7)])
    try:
        run_checks(bad, {"constraints": ["choice_index_in_range"]})
        raise AssertionError("out-of-range gold_index was not caught")
    except ConstraintViolation:
        print("  choice_index_in_range → ConstraintViolation ok")

    # An anchored span passes.
    good = Example(
        input=Input(passage="the cat sat"),
        references=[TypedSpanRef(spans=["cat"], types=["span"])],
    )
    run_checks(good, {"constraints": [{"check": "spans_anchor", "anchor": "passage"}]})
    print("  spans_anchor passes when span anchored ok")


if __name__ == "__main__":
    registry = ManifestRegistry()
    failures = []
    examples = {}
    for name, manifest_file, reader_factory in CASES:
        try:
            adapter = registry.adapter(str(MANIFESTS_DIR / manifest_file), reader_factory())
            example = first(adapter)
            examples[name] = example
            show(name, example)
        except Exception as e:  # noqa: BLE001
            failures.append((name, repr(e)))
            print(f"\n=== {name} ===\n  FAILED: {e!r}")

    check_loader_invariants()
    check_id_provenance(examples)
    check_constraints()

    print("\n" + "=" * 60)
    if failures:
        print(f"{len(failures)}/{len(CASES)} manifests FAILED:")
        for name, err in failures:
            print(f"  - {name}: {err}")
        sys.exit(1)
    print(f"All {len(CASES)} manifests normalized their first real example successfully.")
    print(f"Registry holds {len(registry)} manifest entries.")
