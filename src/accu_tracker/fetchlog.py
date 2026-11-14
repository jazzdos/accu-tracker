"""Per-fetch manifest and conditional SOURCES.md update.

Every fetch appends one JSON line to ``manifest/fetches.jsonl`` in the data
root. The tracked ``data/SOURCES.md`` row is rewritten only when the row is
missing or its url, licence, crs or redistribute_public changed, so a routine
monthly fetch does not dirty the repository.

A caller can pass ``keep_existing_terms=True`` for a dataset whose licence and
redistribute_public are decided by hand in SOURCES.md. Once a row exists, that file is the
only authority for those two columns; url and crs drift still rewrites the row.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from accu_tracker.config import Paths
from accu_tracker.sources import SourceRow, read_rows, upsert


def record_fetch(
    paths: Paths,
    *,
    sources_md: Path,
    row: SourceRow,
    dataset: str,
    as_of: str,
    path: Path,
    created: bool,
    url: str | None = None,
    keep_existing_terms: bool = False,
) -> bool:
    """Log a fetch; return True when the SOURCES.md row was added or rewritten.

    ``url`` is the address actually fetched and defaults to ``row.url``. It goes in the
    manifest only, so a download URL that differs from the stable row URL never rewrites
    SOURCES.md.

    With ``keep_existing_terms`` and an existing row for the same source, SOURCES.md is the
    only authority for ``licence`` and ``redistribute_public`` after the first fetch: the
    existing values replace the ones in ``row`` for both the comparison and any rewrite. A
    url or crs difference still rewrites the row. With no existing row, ``row`` is written
    as given.
    """
    try:
        recorded_path = path.relative_to(paths.root).as_posix()
    except ValueError:
        recorded_path = str(path)
    entry = {
        "dataset": dataset,
        "as_of": as_of,
        "fetched_on": row.fetch_date,
        "url": url or row.url,
        "checksum": row.checksum,
        "path": recorded_path,
        "created": created,
    }
    paths.manifest_dir.mkdir(parents=True, exist_ok=True)
    with paths.fetch_manifest.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
        handle.flush()

    existing = next((r for r in read_rows(sources_md) if r.source == row.source), None)
    if existing is not None and keep_existing_terms:
        row = replace(
            row, licence=existing.licence, redistribute_public=existing.redistribute_public
        )
    if existing is not None and _same_metadata(existing, row):
        return False
    upsert(sources_md, row)
    return True


def _same_metadata(a: SourceRow, b: SourceRow) -> bool:
    return (a.url, a.licence, a.crs, a.redistribute_public) == (
        b.url,
        b.licence,
        b.crs,
        b.redistribute_public,
    )
