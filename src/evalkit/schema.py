"""Canonical Example schema + polymorphic Reference kinds.

Reference is deliberately a *list* on Example, not a single value: academic
datasets produce a singleton list, but the production clinical-note case
needs several reference kinds (lexicon + template + voice + rubric) checked
against the same example at once — see DATA_DECONSTRUCTION.md.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Input:
    """Model-facing content. Only the keys a given mapper fills are set."""

    question: str | None = None
    passage: str | None = None
    choices: list[str] | None = None
    problem: str | None = None
    prompt: Any = None
    dialogue: str | None = None
    transcript: str | None = None
    patient_details: str | None = None
    query: str | None = None
    image: bytes | None = None


@dataclass
class ChoiceRef:
    choices: list[str]
    gold_index: int | None  # None = gold withheld (e.g. MedMCQA test split) — cannot self-score
    kind: str = "choice"


@dataclass
class ExactMatchRef:
    answer: str
    kind: str = "exact_match"


@dataclass
class TypedSpanRef:
    spans: list[str]
    types: list[str]
    kind: str = "typed_span"


@dataclass
class ExecutableRef:
    public_tests: dict
    private_tests: dict
    generated_tests: dict
    time_limit: dict
    memory_limit_bytes: int
    kind: str = "executable"


@dataclass
class OverlapRef:
    reference_text: str
    granularity: str = "document"  # "document" | "section" — see DATA_DECONSTRUCTION.md finding 6
    section_header: str | None = None
    tolerance: float | None = None  # e.g. ChartQA relaxed-accuracy numeric tolerance
    kind: str = "overlap"


@dataclass
class RubricRef:
    criteria: list[dict]  # each: {criterion, points, tags} — authored (HealthBench) or input-embedded (personalization_insights)
    kind: str = "rubric"


@dataclass
class LexiconRef:
    raw_text: str  # spelling_preference block; word pairs parsed by the scorer, not the adapter
    kind: str = "lexicon"


@dataclass
class TemplateStructureRef:
    raw_text: str  # raw template text; component parsing + template_id resolution happens downstream
    kind: str = "template_structure"


@dataclass
class VoiceArchetypeRef:
    raw_text: str  # raw voice text; archetype classification happens downstream via LayerResolver
    kind: str = "voice_archetype"


REFERENCE_CONSTRUCTORS = {
    "choice": ChoiceRef,
    "exact_match": ExactMatchRef,
    "typed_span": TypedSpanRef,
    "executable": ExecutableRef,
    "overlap": OverlapRef,
    "rubric": RubricRef,
    "lexicon": LexiconRef,
    "template_structure": TemplateStructureRef,
    "voice_archetype": VoiceArchetypeRef,
}


@dataclass
class LayerRefs:
    """Layer0-2 stay as raw content/hashes here — an adapter concern is only
    extraction, never clustering. A separate LayerResolver fills in the
    canonical prompt_version / voice_archetype / template_id afterward."""

    prompt_version_raw_hash: str | None = None
    prompt_version: str | None = None
    voice_raw_hash: str | None = None
    voice_archetype: str | None = None
    template_raw_hash: str | None = None
    template_id: str | None = None


@dataclass
class Example:
    input: Input
    references: list[Any]
    task_type: str = "unknown"
    id: str | None = None
    layers: LayerRefs = field(default_factory=LayerRefs)
    meta: dict = field(default_factory=dict)
    output: str | None = None  # filled by Predictor; present already for prod-log replay data
