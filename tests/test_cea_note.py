"""Checks that the CEA zip spike note records the facts the CEA ingest needs."""

import re
from pathlib import Path

import pytest

NOTE = Path(__file__).resolve().parents[1] / "docs" / "research" / "2026-10-30-cea-zip-format.md"


@pytest.fixture(scope="module")
def note() -> str:
    return NOTE.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    match = re.search(rf"^## {heading}\b.*?(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, f"missing '## {heading}' section"
    return match.group(0)


def test_note_records_the_source_url(note: str) -> None:
    pattern = r"https://cer\.gov\.au/sites/default/files/projectFiles/\w+_CEA\.zip"
    assert re.search(pattern, note)


def test_note_records_a_sha256(note: str) -> None:
    assert re.search(r"\b[0-9a-f]{64}\b", note)


def test_note_records_an_epsg_code(note: str) -> None:
    assert re.search(r"EPSG:\d+", note)


@pytest.mark.parametrize("heading", ["Fields", "Features", "Licence"])
def test_note_has_the_required_headings(note: str, heading: str) -> None:
    _section(note, heading)


def test_note_decides_redistribute_public(note: str) -> None:
    assert re.search(r"redistribute_public: (true|false)", note)


def test_note_quotes_the_licence_wording(note: str) -> None:
    licence = _section(note, "Licence")
    blockquote = re.search(r"^>\s*\S", licence, flags=re.MULTILINE)
    quoted_sentence = re.search(r'"[^"\n]{20,}"', licence)
    assert blockquote or quoted_sentence


def test_note_states_the_feature_count(note: str) -> None:
    features = _section(note, "Features")
    assert re.search(r"(?i)feature count[^\n]*\d+|\d+\s+features?", features)
