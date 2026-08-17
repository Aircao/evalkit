"""Declarative per-example self-consistency checks.

Borrowed from clinicianbench's case-loaders (``cases.py``), which verify that
every gold span / quote / citation actually anchors to the text it references —
so a broken annotation is rejected at load time instead of surfacing mid-scoring.
Here the same idea is a *named check* referenced from a manifest's
``constraints:`` key, keeping it declarative like transforms and reference
kinds: the adapter extracts, then each example is validated against the
contracts its manifest declares.

A check raises :class:`ConstraintViolation` on the first violated example.
"""

from __future__ import annotations

from typing import Any

from .registry import Registry
from .schema import ChoiceRef, Example, ExecutableRef, OverlapRef, RubricRef, TypedSpanRef


class ConstraintViolation(ValueError):
    """An example violated a declared self-consistency constraint."""


CHECKS = Registry("check")


def _check_choice_index_in_range(example: Example) -> None:
    for ref in example.references:
        if isinstance(ref, ChoiceRef) and ref.gold_index is not None:
            if not 0 <= ref.gold_index < len(ref.choices):
                raise ConstraintViolation(
                    f"{example.uid}: gold_index {ref.gold_index} out of range "
                    f"for {len(ref.choices)} choices"
                )


def _check_spans_anchor(example: Example, anchor: str = "passage") -> None:
    text = getattr(example.input, anchor, None) or ""
    for ref in example.references:
        if isinstance(ref, TypedSpanRef):
            for span in ref.spans:
                if span not in text:
                    raise ConstraintViolation(
                        f"{example.uid}: span {span!r} not anchored in input.{anchor}"
                    )


def _check_rubric_shape(example: Example) -> None:
    for ref in example.references:
        if isinstance(ref, RubricRef):
            for c in ref.criteria:
                if not (isinstance(c, dict) and {"criterion", "points", "tags"} <= c.keys()):
                    raise ConstraintViolation(
                        f"{example.uid}: rubric criterion lacks criterion/points/tags: {c!r}"
                    )
                if not isinstance(c["points"], (int, float)):
                    raise ConstraintViolation(
                        f"{example.uid}: rubric points must be numeric, got {c['points']!r}"
                    )
                if not isinstance(c["tags"], list):
                    raise ConstraintViolation(
                        f"{example.uid}: rubric tags must be a list, got {c['tags']!r}"
                    )


def _check_executable_tests_balanced(example: Example) -> None:
    for ref in example.references:
        if isinstance(ref, ExecutableRef):
            for tier in ("public_tests", "private_tests", "generated_tests"):
                tests = getattr(ref, tier) or {}
                if len(tests.get("input", [])) != len(tests.get("output", [])):
                    raise ConstraintViolation(
                        f"{example.uid}: {tier} input/output counts differ "
                        f"({len(tests.get('input', []))} vs {len(tests.get('output', []))})"
                    )


def _check_overlap_tolerance_range(example: Example) -> None:
    for ref in example.references:
        if isinstance(ref, OverlapRef) and ref.tolerance is not None:
            if not 0 <= ref.tolerance <= 1:
                raise ConstraintViolation(
                    f"{example.uid}: tolerance {ref.tolerance} outside [0, 1]"
                )


for _name, _fn in [
    ("choice_index_in_range", _check_choice_index_in_range),
    ("spans_anchor", _check_spans_anchor),
    ("rubric_shape", _check_rubric_shape),
    ("executable_tests_balanced", _check_executable_tests_balanced),
    ("overlap_tolerance_range", _check_overlap_tolerance_range),
]:
    CHECKS.register(_name, _fn, provides=(f"check:{_name}",))


def run_checks(example: Example, manifest: dict) -> None:
    """Apply the constraints a manifest declares to one built example.

    A constraint is either a bare name (``- choice_index_in_range``) or a
    mapping with a ``check`` key plus per-check config
    (``- {check: spans_anchor, anchor: passage}``)."""
    for spec in manifest.get("constraints", []):
        if isinstance(spec, str):
            name, cfg = spec, {}
        else:
            name = spec["check"]
            cfg = {k: v for k, v in spec.items() if k != "check"}
        CHECKS.resolve(name)(example, **cfg)
