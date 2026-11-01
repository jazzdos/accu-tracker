"""Export the dbt marts as versioned files for publishing; nothing is uploaded.

Each output is written as ``<stem>-<sha8>.<ext>`` under ``<data root>/reports/export/``, where
``sha8`` is the first eight hex characters of the file's SHA-256, so a changed file always has
a new name and an unchanged one keeps its name. ``manifest.json`` is written last and maps each
logical name to its file, full hash, row count and dates.

A table is exported only when every dataset it derives from has ``redistribute_public`` true
in ``data/SOURCES.md`` (AGENTS.md). A missing row is not true. The check runs before the export
directory is created.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from accu_tracker import sources
from accu_tracker.config import Paths

REGISTER_SOURCE = "CER ACCU Scheme project register"
AREAS_SOURCE = "ACCU Scheme project areas (data.gov.au)"
DEA_S2_SOURCE = "DEA Sentinel-2 ARD (Geoscience Australia)"

TABLE_SOURCES: dict[str, tuple[str, ...]] = {
    "projects": (REGISTER_SOURCE,),
    "issuance": (REGISTER_SOURCE,),
    "changes": (REGISTER_SOURCE,),
    "summary": (REGISTER_SOURCE,),
    "trend": (AREAS_SOURCE, DEA_S2_SOURCE),
}

FORMAT_VERSION = 1
DBT_HINT = "run `accu-tracker dbt build` first"

TREND_QUERY = "select * from marts.fct_vegetation_trend order by project_id, year"
ISSUANCE_QUERY = "select * from marts.fct_issuance order by project_id, unit_type, fy_start_year"
PROJECTS_QUERY = "select * from marts.dim_project where is_current order by project_id"
ISSUANCE_JSON_QUERY = (
    "select project_id, unit_type, financial_year, fy_start_year, units_issued "
    "from marts.fct_issuance order by project_id, unit_type, fy_start_year"
)
TREND_JSON_QUERY = (
    "select project_id, year, ndvi_median, ndvi_mean, valid_fraction, observation_count, "
    "pixel_count, crs, resolution_m, window_start, window_end "
    "from marts.fct_vegetation_trend order by project_id, year"
)
CHANGES_QUERY = "select * from marts.fct_register_changes order by project_id"
TREND_GRID_QUERY = (
    "select distinct crs, resolution_m from marts.fct_vegetation_trend order by crs, resolution_m"
)


class ExportRefused(ValueError):
    """A table's source dataset is not marked ``redistribute_public`` true."""


def check_redistributable(
    sources_md: Path, tables: dict[str, tuple[str, ...]] = TABLE_SOURCES
) -> None:
    """Raise ``ExportRefused`` naming every table with a source that is missing or not true."""
    by_source = {row.source: row for row in sources.read_rows(sources_md)}
    lines: list[str] = []
    for table, needed in tables.items():
        for source in needed:
            row = by_source.get(source)
            if row is None:
                lines.append(f"table '{table}': source '{source}' has no row in {sources_md}")
            elif row.redistribute_public.strip().lower() != "true":
                lines.append(
                    f"table '{table}': source '{source}' has redistribute_public "
                    f"'{row.redistribute_public}'"
                )
    if lines:
        raise ExportRefused("\n".join(lines))


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    return value


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(
        _jsonable(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _records(con: duckdb.DuckDBPyConnection, query: str) -> list[dict[str, Any]]:
    cursor = con.execute(query)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _count(con: duckdb.DuckDBPyConnection, query: str) -> int:
    row = con.execute(f"select count(*) from ({query})").fetchone()
    return int(row[0]) if row else 0


def _summary(con: duckdb.DuckDBPyConnection, as_of: str) -> dict[str, Any]:
    def one(sql: str) -> Any:
        row = con.execute(sql).fetchone()
        return row[0] if row else None

    current = "select project_id from marts.dim_project where is_current"
    by_unit = dict(
        con.execute(
            "select unit_type, sum(units_issued) from marts.fct_issuance group by 1"
        ).fetchall()
    )
    return {
        "as_of": as_of,
        "projects": one(f"select count(distinct project_id) from ({current})"),
        "wa_projects": one(
            "select count(distinct project_id) from staging.stg_project_state "
            f"where state = 'Western Australia' and project_id in ({current})"
        ),
        "issuance": {
            "total_units": one("select coalesce(sum(units_issued), 0) from marts.fct_issuance"),
            "by_unit_type": by_unit,
            "projects_with_issuance": one(
                "select count(distinct project_id) from marts.fct_issuance"
            ),
        },
    }


def _trend_by_project(con: duckdb.DuckDBPyConnection) -> dict[str, list[dict[str, Any]]]:
    series: dict[str, list[dict[str, Any]]] = {}
    for record in _records(con, TREND_JSON_QUERY):
        project_id = record.pop("project_id")
        series.setdefault(project_id, []).append(record)
    return series


def _trend_grid(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Operation CRS and cell size behind the trend pixel counts (practice P-313)."""
    rows = con.execute(TREND_GRID_QUERY).fetchall()
    return {
        "crs": sorted({row[0] for row in rows}),
        "resolution_m": sorted({float(row[1]) for row in rows}),
        "resolution_unit": "metre",
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _install(tmp: Path, export_dir: Path, stem: str, ext: str) -> tuple[str, str]:
    """Move ``tmp`` to ``<stem>-<sha8>.<ext>``; an identical existing file is left alone."""
    digest = _sha256(tmp)
    final = export_dir / f"{stem}-{digest[:8]}.{ext}"
    if not (final.is_file() and _sha256(final) == digest):
        os.replace(tmp, final)
    return final.name, digest


def _write_parquet(
    con: duckdb.DuckDBPyConnection, query: str, export_dir: Path, stem: str
) -> tuple[str, str]:
    tmp = export_dir / f".{stem}.tmp.parquet"
    literal = str(tmp).replace("'", "''")
    try:
        con.execute(f"copy ({query}) to '{literal}' (format parquet)")
        return _install(tmp, export_dir, stem, "parquet")
    finally:
        tmp.unlink(missing_ok=True)


def _write_json(payload: Any, export_dir: Path, stem: str) -> tuple[str, str]:
    tmp = export_dir / f".{stem}.tmp.json"
    try:
        tmp.write_bytes(_json_bytes(payload))
        return _install(tmp, export_dir, stem, "json")
    finally:
        tmp.unlink(missing_ok=True)


def run_export(paths: Paths, sources_md: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """Write the versioned outputs and the manifest; return the manifest."""
    check_redistributable(sources_md)
    if not paths.duckdb.is_file():
        raise FileNotFoundError(f"no DuckDB file at {paths.duckdb}; {DBT_HINT}")
    stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        try:
            latest = con.execute("select max(as_of) from staging.stg_register").fetchone()
            if latest is None or latest[0] is None:
                raise ValueError("staging.stg_register has no rows")
            as_of_date: date = latest[0]
            as_of = as_of_date.isoformat()
            parquet_queries = {
                "trend": TREND_QUERY,
                "issuance": ISSUANCE_QUERY,
                "projects": PROJECTS_QUERY,
                "changes": CHANGES_QUERY,
            }
            parquet_rows = {stem: _count(con, query) for stem, query in parquet_queries.items()}
            changes = _records(con, CHANGES_QUERY)
            issuance = _records(con, ISSUANCE_JSON_QUERY)
            trend = _trend_by_project(con)
            trend_grid = _trend_grid(con)
            summary = _summary(con, as_of)
        except duckdb.CatalogException as exc:
            raise ValueError(f"warehouse is missing a table ({exc}); {DBT_HINT}") from exc

        json_payloads: dict[str, tuple[Any, int]] = {
            "summary": (summary, 1),
            "trend-by-project": (trend, len(trend)),
            "changes": (changes, len(changes)),
            "issuance": (issuance, len(issuance)),
        }
        paths.export_dir.mkdir(parents=True, exist_ok=True)
        files: dict[str, dict[str, Any]] = {}

        def record(logical: str, written: tuple[str, str], rows: int) -> None:
            name, digest = written
            files[logical] = {
                "file": name,
                "sha256": digest,
                "rows": rows,
                "as_of": as_of,
                "generated_at": stamp,
            }
            if logical in ("trend.parquet", "trend-by-project.json"):
                files[logical].update(trend_grid)

        for stem, query in parquet_queries.items():
            written = _write_parquet(con, query, paths.export_dir, stem)
            record(f"{stem}.parquet", written, parquet_rows[stem])
        for stem, (payload, rows) in json_payloads.items():
            written = _write_json(payload, paths.export_dir, stem)
            record(f"{stem}.json", written, rows)
    finally:
        con.close()

    manifest: dict[str, Any] = {
        "format_version": FORMAT_VERSION,
        "generated_at": stamp,
        "as_of": as_of,
        "files": files,
    }
    tmp = paths.export_dir / ".manifest.tmp.json"
    try:
        tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, paths.export_dir / "manifest.json")
    finally:
        tmp.unlink(missing_ok=True)
    return manifest
