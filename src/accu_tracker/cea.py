"""Fetch the Carbon Estimation Area (CEA) mapping zips of the WA planting subset.

Flow: ``subset_project_ids`` asks the DuckDB marts which projects are in the
Sentinel-2 subset; ``latest_register_urls`` reads each project's CEA mapping file
URL from the newest raw register snapshot; ``ingest_cea`` validates every URL
(https, host exactly ``cer.gov.au``) before the first request, then fetches one
zip per project and stores it as an append-only raw snapshot at
``raw/cea/<as_of>/<project_id>.zip`` (``as_of`` is the response Last-Modified date).
Each fetch is logged in the data-root manifest and the first fetch adds one
``data/SOURCES.md`` row. Zips are stored as raw bytes only; reading their
contents is a later step. Nothing here reaches the network unless the caller
passes a ``fetch`` callable (the CLI does so only after ``--yes``).
"""

from __future__ import annotations

import csv
import http.client
import io
import urllib.parse
import zipfile
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from accu_tracker.config import Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.ingest import (
    PROJECT_ID_PATTERN,
    Fetch,
    Snapshot,
    as_of_from_headers,
    store_project_snapshot,
)
from accu_tracker.s2_trend import FAMILIES, STATES
from accu_tracker.sources import SourceRow

CEA_HOST = "cer.gov.au"
CEA_SOURCE = "CER Carbon Estimation Area zips (WA plantings subset)"
CEA_URL_TEMPLATE = "https://cer.gov.au/sites/default/files/projectFiles/<project_id>_CEA.zip"
CEA_LICENCE = (
    "Not stated for project files; cer.gov.au copyright page licenses most website content "
    "CC BY 4.0 unless marked otherwise (https://cer.gov.au/about-us/our-policies/copyright)"
)
CEA_CRS = "EPSG:7844"
CEA_REDISTRIBUTE_PUBLIC = "false"
NO_CEA = frozenset({"", "n/a"})
"""Lower-cased register values that mean the project has no CEA mapping file URL."""

PROJECT_ID_COLUMN = "Project ID"
CEA_URL_COLUMN = "Carbon Estimation Area mapping file URL"


def latest_register_urls(paths: Paths) -> dict[str, str]:
    """``{project_id: url}`` from the newest register snapshot, for projects that have a URL."""
    snapshots = paths.register_snapshots()
    if not snapshots:
        raise FileNotFoundError(
            "no raw register snapshot; run `accu-tracker ingest register` first"
        )
    text = snapshots[-1][1].read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    for column in (PROJECT_ID_COLUMN, CEA_URL_COLUMN):
        if column not in (reader.fieldnames or []):
            raise ValueError(f"register snapshot has no {column!r} column")
    urls: dict[str, str] = {}
    for row in reader:
        url = (row[CEA_URL_COLUMN] or "").strip()
        if url.lower() not in NO_CEA:
            urls[(row[PROJECT_ID_COLUMN] or "").strip()] = url
    return urls


def validate_cea_url(project_id: str, url: str) -> None:
    """Raise unless ``url`` is an https URL whose host is exactly ``cer.gov.au``."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        parts, host = None, None
    if parts is None or parts.scheme != "https" or host != CEA_HOST or "@" in parts.netloc:
        raise ValueError(f"CEA URL for {project_id} must be https://{CEA_HOST}/...: {url!r}")


def validate_cea_bytes(project_id: str, data: bytes) -> None:
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError(f"CEA download for {project_id} is not a zip archive")


def subset_project_ids(
    paths: Paths, states: Sequence[str] = STATES, families: Sequence[str] = FAMILIES
) -> set[str]:
    """Project ids of the Sentinel-2 subset in ``marts.fct_project_area``."""
    if not paths.duckdb.is_file():
        raise FileNotFoundError(
            f"{paths.duckdb} not found; run `accu-tracker load` and `accu-tracker dbt build` first"
        )
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        # Mirrors s2_trend.load_subset's filter; a test pins the two together.
        rows = con.execute(
            "select project_id from marts.fct_project_area "
            "where list_contains(?, method_family) "
            "and list_has_any(string_split(states, ','), ?) "
            "order by project_id",
            [list(families), list(states)],
        ).fetchall()
    finally:
        con.close()
    return {project_id for (project_id,) in rows}


@dataclass(frozen=True)
class CeaResult:
    snapshots: list[Snapshot]
    without_url: int
    """Subset projects with no CEA URL in the latest register snapshot."""

    @property
    def created(self) -> int:
        return sum(1 for snapshot in self.snapshots if snapshot.created)

    @property
    def unchanged(self) -> int:
        return len(self.snapshots) - self.created


def _notes(as_of: str) -> str:
    return (
        f"one zip per project at raw/cea/{as_of}/<project_id>.zip; per-file checksums, URLs and "
        "as_of dates are in manifest/fetches.jsonl and the checksum cell is the first zip "
        "fetched; as_of is the response Last-Modified date; ESRI Shapefile zip whose .prj "
        "(GCS_GDA2020) carries no EPSG authority, EPSG:7844 by content; see "
        "docs/research/2026-10-30-cea-zip-format.md; CEA-derived outputs stay local until CER "
        "confirms the licence"
    )


def ingest_cea(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch | None,
    project_ids: Collection[str],
    today: str | None = None,
    progress: Callable[[Snapshot], None] | None = None,
) -> CeaResult:
    """Snapshot the CEA zip of every project in ``project_ids`` that has a register URL.

    ``progress`` is called with each project's snapshot as soon as it is stored and logged,
    so a caller can report a long run as it goes. A failed download raises ``ValueError``
    naming the project id and URL; earlier projects stay stored and logged.
    """
    if fetch is None:
        raise ValueError("downloading needs --yes on a metered connection (no fetch function)")
    fetched_on = today or datetime.now(UTC).date().isoformat()
    urls = latest_register_urls(paths)
    targets = sorted(pid for pid in project_ids if pid in urls)
    without_url = sum(1 for pid in project_ids if pid not in urls)
    for project_id in targets:
        if not PROJECT_ID_PATTERN.fullmatch(project_id):
            raise ValueError(f"project_id {project_id!r} must match [A-Za-z0-9_-]+")
        validate_cea_url(project_id, urls[project_id])
    snapshots: list[Snapshot] = []
    for project_id in targets:
        url = urls[project_id]
        try:
            data, headers = fetch(url)
        except (OSError, http.client.HTTPException) as error:
            raise ValueError(f"CEA download for {project_id} failed ({url}): {error}") from error
        validate_cea_bytes(project_id, data)
        as_of = as_of_from_headers(headers, fetched_on)
        snapshot = store_project_snapshot(
            paths, "cea", as_of, project_id, data, f"{project_id}.zip"
        )
        record_fetch(
            paths,
            sources_md=sources_md,
            dataset="cea",
            as_of=snapshot.as_of,
            path=snapshot.path,
            created=snapshot.created,
            url=url,
            row=SourceRow(
                source=CEA_SOURCE,
                url=CEA_URL_TEMPLATE,
                licence=CEA_LICENCE,
                fetch_date=fetched_on,
                checksum=snapshot.checksum,
                crs=CEA_CRS,
                redistribute_public=CEA_REDISTRIBUTE_PUBLIC,
                notes=_notes(snapshot.as_of),
            ),
        )
        snapshots.append(snapshot)
        if progress is not None:
            progress(snapshot)
    return CeaResult(snapshots, without_url)
