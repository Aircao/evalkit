"""Format-specific row readers. These are the only per-format (not
per-dataset) code the adapter layer needs — parquet/jsonl/csv I/O is
generic; the one exception is prod_log_reader, which must extract the
XML-tag substructure embedded inside a single message string before the
manifest's dot-paths have anything flat to walk."""

import csv
import json
import re

import pyarrow.parquet as pq

PROD_LOG_TAGS = [
    "clinician_info", "template", "voice", "structure", "requirements",
    "healthcare_encounter", "patient_details", "transcript", "contextual_notes",
    "current_context", "note_edits", "personalization_insights",
    "spelling_preference", "word_library", "refer_clinician", "refer_patient",
    "activity_log",
]


def parquet_reader(split_paths: list[tuple[str, str]]):
    """split_paths: [(split_name, file_path), ...]

    Streams via ``ParquetFile.iter_batches`` rather than ``read_table`` +
    ``to_pylist``, so a 300 MB shard is materialized one batch at a time and
    consumed lazily. This is the reusable pattern behind Cordis's revertible
    effects: the acquire (open the file) is paired with a guaranteed release
    (close it) so the handle is reclaimed even if iteration is abandoned."""

    def _iter():
        for split, path in split_paths:
            parquet_file = pq.ParquetFile(path)
            try:
                for batch in parquet_file.iter_batches():
                    yield from ((row, {"split": split}) for row in batch.to_pylist())
            finally:
                parquet_file.close()

    return _iter


def jsonl_reader(path: str):
    def _iter():
        with open(path) as f:
            for line in f:
                if line.strip():
                    yield json.loads(line), {}

    return _iter


def csv_reader(path: str):
    def _iter():
        with open(path) as f:
            for row in csv.DictReader(f):
                yield row, {}

    return _iter


def _extract_tag(content: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", content, re.S)
    if not m:
        return None
    text = m.group(1).strip()
    return text or None


def prod_log_reader(path: str):
    """Flattens {session_id, messages:[user, assistant]} + embedded XML tags
    into one flat dict the manifest can address by simple top-level keys."""

    def _iter():
        with open(path) as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                user_content = row["messages"][0]["content"]
                flat = {"session_id": row["session_id"], "output": row["messages"][1]["content"]}
                for tag in PROD_LOG_TAGS:
                    flat[tag] = _extract_tag(user_content, tag)
                yield flat, {}

    return _iter
