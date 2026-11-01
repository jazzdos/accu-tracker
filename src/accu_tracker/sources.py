"""Maintain ``data/SOURCES.md``, the manifest the research-code profile requires.

The table header is the framework template's. Rows are keyed by the Source
column; ``upsert`` replaces or appends and rewrites the file in place.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, fields
from pathlib import Path

HEADER = "| Source | URL | Licence | Fetch date | Checksum | CRS | redistribute_public | Notes |"
SEPARATOR = "| --- | --- | --- | --- | --- | --- | --- | --- |"
PREAMBLE = (
    "# Data sources\n\n"
    "One row per dataset, added in the commit that first uses it. Checksum is SHA-256 "
    "(`geoframe.data.sha256sum`). `redistribute_public` records whether derived outputs may "
    "be published. `accu-tracker ingest` adds a row for a new dataset and updates it only "
    "when its URL, licence, CRS or redistribute_public change; every fetch is logged in "
    "`<data root>/manifest/fetches.jsonl`.\n\n"
)


@dataclass(frozen=True)
class SourceRow:
    source: str
    url: str
    licence: str
    fetch_date: str
    checksum: str
    crs: str
    redistribute_public: str
    notes: str

    def to_line(self) -> str:
        cells = [
            str(getattr(self, field.name)).replace("|", "/").replace("\n", " ").strip()
            for field in fields(self)
        ]
        return "| " + " | ".join(cells) + " |"

    @classmethod
    def from_line(cls, line: str) -> SourceRow:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != len(fields(cls)):
            raise ValueError(f"expected {len(fields(cls))} cells, got {len(cells)}: {line!r}")
        return cls(*cells)


def _split(text: str) -> tuple[list[str], list[SourceRow], list[str]]:
    """Split text into lines before the table, the table's rows, and lines after it.

    Only the contiguous block of ``|`` lines directly under the header and separator is the
    table; anything after it is returned untouched. Text with no header is all "before".
    """
    lines = text.splitlines()
    if HEADER not in lines:
        return lines, [], []
    head = lines.index(HEADER)
    if head + 1 >= len(lines) or lines[head + 1] != SEPARATOR:
        raise ValueError("SOURCES.md has the table header but no separator line under it")
    end = head + 2
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    rows = [SourceRow.from_line(line) for line in lines[head + 2 : end]]
    return lines[:head], rows, lines[end:]


def read_rows(path: Path) -> list[SourceRow]:
    if not path.is_file():
        return []
    return _split(path.read_text(encoding="utf-8"))[1]


def upsert(path: Path, row: SourceRow) -> list[SourceRow]:
    """Replace the row whose Source matches, or append; return the rows now in the file.

    Existing text outside the table is kept. A file with no table gets one appended after its
    text; a missing file starts from ``PREAMBLE``. The write goes through a temp file and
    ``os.replace`` so a failure cannot leave a half-written manifest.
    """
    before: list[str]
    after: list[str]
    if path.is_file():
        before, existing, after = _split(path.read_text(encoding="utf-8"))
        if before and not any(HEADER == line for line in before) and before[-1].strip():
            before = [*before, ""]
    else:
        before, existing, after = PREAMBLE.rstrip("\n").splitlines() + [""], [], []
    rows = [old for old in existing if old.source != row.source]
    rows.append(row)
    table = [HEADER, SEPARATOR, *(r.to_line() for r in rows)]
    text = "\n".join([*before, *table, *after]) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return rows
