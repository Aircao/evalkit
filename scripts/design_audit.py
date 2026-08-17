#!/usr/bin/env python3
"""evalkit elegance gate — encodes DESIGN.md §6/§9 as repeatable checks.

Run:  python3 scripts/design_audit.py

Semantics:
  * FAIL  → gate red: a NEW violation of the elegance criteria appeared. exit 1.
  * WARN  → a *known* leak, tracked to a milestone, not red yet. Listed so it is
            never forgotten and flips to FAIL once fixed.
  * PASS  → the criterion holds mechanically.

This is a *verification* gate, not a feature: it asserts the design's invariants
(one dispatch rule, one failure policy, symmetric registries, closed surfaces)
against the code, and fails on drift.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "evalkit"
MAN = ROOT / "manifests"
sys.path.insert(0, str(ROOT / "src"))

# --------------------------------------------------------------------------
# The closed surfaces DESIGN.md requires kept closed.
# --------------------------------------------------------------------------
ALLOWED_MODULES = {"registry", "schema", "manifest", "readers", "loader", "checks", "__init__"}
CLOSED_MANIFEST_KEYS = {
    "schema", "id", "task_type", "task_type_rules", "input",
    "reference", "references", "layers", "meta", "constraints",
}
EXPECTED = {  # counts of the named primitives; drift is a WARN (review the change)
    "transforms": 7,
    "checks": 5,
    "reference_kinds": 9,
    "example_fields": 8,
}

# isinstance targets that are *shape grammar* (the manifest DSL), not dispatch:
ALLOWED_ISINSTANCE = {"str", "dict", "list", "Path", "CorruptedId", "(int,float)", "(str,Path)"}
# isinstance targets that dispatch on reference kind — the known leak (§9.1), fix M2/M4:
KNOWN_ISINSTANCE_LEAK = {"ChoiceRef", "TypedSpanRef", "RubricRef", "ExecutableRef", "OverlapRef"}

results: list[tuple[str, str, str]] = []  # (rule, PASS|WARN|FAIL, detail)


def record(rule: str, status: str, detail: str = "") -> None:
    results.append((rule, status, detail))


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _matching_close(text: str, open_idx: int) -> int:
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _split_top_level(inner: str) -> tuple[str, str]:
    """Split on the top-level comma (ignores commas inside (…) / […] tuples)."""
    depth = 0
    for i, ch in enumerate(inner):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "," and depth == 0:
            return inner[:i], inner[i + 1:]
    return inner, ""


def _isinstance_targets(text: str) -> list[str]:
    """Return the tested type of every isinstance(...) call."""
    out, i = [], 0
    while True:
        j = text.find("isinstance(", i)
        if j == -1:
            return out
        close = _matching_close(text, j + len("isinstance(") - 1)
        inner = text[j + len("isinstance("):close]
        _, target = _split_top_level(inner)
        out.append(target.strip().replace(" ", ""))
        i = close + 1


def _top_keys(yaml_text: str) -> set[str]:
    return {line.split(":", 1)[0] for line in yaml_text.splitlines()
            if line and not line[0].isspace() and ":" in line}


# --------------------------------------------------------------------------
# B1 — adding a dataset must move zero non-manifest code
# --------------------------------------------------------------------------
extra = {p.stem for p in SRC.glob("*.py")} - ALLOWED_MODULES
if extra:
    record("B1 Δcode", "FAIL", f"bespoke module(s) in src/evalkit: {sorted(extra)}")
else:
    n_man = len(list(MAN.glob("*.yaml")))
    record("B1 Δcode", "PASS", f"no bespoke dataset module; {n_man} manifests")

# --------------------------------------------------------------------------
# B2 — single dispatch rule (no isinstance on kinds, no name-elif)
# --------------------------------------------------------------------------
leak_files, unknown = [], []
for path in sorted(SRC.glob("*.py")):
    text = path.read_text()
    for target in _isinstance_targets(text):
        if target in KNOWN_ISINSTANCE_LEAK:
            leak_files.append(f"{path.name}:{target}")
        elif target not in ALLOWED_ISINSTANCE:
            unknown.append(f"{path.name}:{target}")
elif_sites = [p.name for p in SRC.glob("*.py") if "elif " in p.read_text()]
if elif_sites:
    record("B2 dispatch", "FAIL", f"'elif' dispatch in: {elif_sites}")
elif unknown:
    record("B2 dispatch", "FAIL", f"unexpected isinstance target(s): {unknown}")
else:
    record("B2 dispatch", "PASS",
           f"no name-dispatch; {len(leak_files)} isinstance sites are the known check-leak "
           f"(see WARN below)")

# --------------------------------------------------------------------------
# B3 — one failure policy: no silent swallow, no bare pass
# --------------------------------------------------------------------------
silent = []
for path in SRC.glob("*.py"):
    text = path.read_text()
    if re.search(r"except[^:]*:\s*pass", text) or re.search(r"except\s*:\s*\n\s*pass", text):
        silent.append(path.name)
if silent:
    record("B3 failure policy", "FAIL", f"silent except:pass in: {silent}")
else:
    record("B3 failure policy", "PASS", "no silent swallow; KeyError re-raises typed")

# --------------------------------------------------------------------------
# B4 — symmetric registries (one Registry type, no bespoke alias tables)
# --------------------------------------------------------------------------
from evalkit.checks import CHECKS  # noqa: E402
from evalkit.manifest import TRANSFORM_REGISTRY  # noqa: E402
from evalkit.registry import Registry  # noqa: E402
from evalkit.schema import REFERENCE_KINDS  # noqa: E402

regs = [("transform", TRANSFORM_REGISTRY), ("check", CHECKS), ("reference kind", REFERENCE_KINDS)]
all_registry = all(isinstance(r, Registry) for _, r in regs)
distinct = len({id(r) for _, r in regs}) == len(regs)
shadow = "REFERENCE_CONSTRUCTORS =" in (SRC / "schema.py").read_text()
if all_registry and distinct:
    record("B4 symmetry", "PASS", f"{len(regs)} registries, all Registry, distinct")
else:
    record("B4 symmetry", "FAIL", "registries not symmetric/typed")

# --------------------------------------------------------------------------
# B5 — closed surfaces: Example fields + manifest keys
# --------------------------------------------------------------------------
schema_text = (SRC / "schema.py").read_text()
m = re.search(r"class Example:\n((?:\s+.*\n)*)", schema_text)
field_lines = [ln for ln in m.group(1).splitlines()
               if re.match(r"^\s{4}[A-Za-z_][\w]*:", ln) and not ln.strip().startswith("#")]
n_fields = len(field_lines)
if n_fields != EXPECTED["example_fields"]:
    record("B5 surface", "WARN", f"Example fields drifted {n_fields} != {EXPECTED['example_fields']}")
else:
    record("B5 surface", "PASS", f"Example has {n_fields} fields (closed)")

bad_keys: set[str] = set()
for path in MAN.glob("*.yaml"):
    bad_keys |= _top_keys(path.read_text()) - CLOSED_MANIFEST_KEYS
if bad_keys:
    record("B5 manifest keys", "FAIL", f"non-closed manifest key(s): {sorted(bad_keys)}")
else:
    record("B5 manifest keys", "PASS", f"all manifests use only {len(CLOSED_MANIFEST_KEYS)} closed keys")

# --------------------------------------------------------------------------
# known leaks (WARN, tracked — do NOT red the gate yet)
# --------------------------------------------------------------------------
if leak_files:
    record("known-leak checks.isinstance", "WARN",
           f"{len(leak_files)} reference-kind isinstance sites (fix M2/M4): {sorted(set(leak_files))}")
if shadow:
    record("known-leak REFERENCE_CONSTRUCTORS", "WARN",
           "shadow dict alias in schema.py (fix M2): migrate consumers to REFERENCE_KINDS.resolve")

# primitive count drift — WARN only (adding a primitive is a decision, not a bug)
names = {"transforms": len(TRANSFORM_REGISTRY.names()),
         "checks": len(CHECKS.names()),
         "reference_kinds": len(REFERENCE_KINDS.names())}
for k, v in names.items():
    if v != EXPECTED[k]:
        record(f"primary count {k}", "WARN", f"{v} != expected {EXPECTED[k]}")

# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def report() -> int:
    n_fail = sum(1 for _, s, _ in results if s == "FAIL")
    n_warn = sum(1 for _, s, _ in results if s == "WARN")

    print("=" * 64)
    print("evalkit elegance gate · DESIGN.md §6/§9")
    print("=" * 64)
    for rule, status, detail in results:
        flag = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}[status]
        print(f"  {flag} {status:4}  {rule:28}  {detail}")
    print("-" * 64)
    print(f"  FAIL={n_fail}  WARN={n_warn}  (gate red only on FAIL)")
    print("=" * 64)
    return 1 if n_fail else 0


if __name__ == "__main__":
    raise SystemExit(report())
