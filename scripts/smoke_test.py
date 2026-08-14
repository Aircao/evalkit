"""Proves the manifest engine actually normalizes real local files into
Example objects — not just aspirational YAML. Run: python3 smoke_test.py
"""

import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from evalkit.manifest import ConfigDrivenAdapter  # noqa: E402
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
    print(f"  id={d['id']!r}  task_type={d['task_type']!r}  meta_keys={list(d['meta'].keys())}")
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

if __name__ == "__main__":
    failures = []
    for name, manifest_file, reader_factory in CASES:
        try:
            adapter = ConfigDrivenAdapter(str(MANIFESTS_DIR / manifest_file), reader_factory())
            show(name, first(adapter))
        except Exception as e:  # noqa: BLE001
            failures.append((name, repr(e)))
            print(f"\n=== {name} ===\n  FAILED: {e!r}")

    print("\n" + "=" * 60)
    if failures:
        print(f"{len(failures)}/{len(CASES)} manifests FAILED:")
        for name, err in failures:
            print(f"  - {name}: {err}")
        sys.exit(1)
    print(f"All {len(CASES)} manifests normalized their first real example successfully.")
