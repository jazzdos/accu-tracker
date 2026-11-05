"""Export the dbt marts as versioned files for publishing; nothing is uploaded.

Each output is written as ``<stem>-<sha8>.<ext>`` under ``<data root>/reports/export/``, where
``sha8`` is the first eight hex characters of the file's SHA-256, so a changed file always has
a new name and an unchanged one keeps its name. ``manifest.json`` is written last and maps each
logical name to its file, full hash, row count and dates.

A table is exported only when every dataset it derives from has ``redistribute_public`` true
in ``data/SOURCES.md`` (AGENTS.md). A missing row is not true. The check runs before the export
directory is created.

``project-areas-<sha8>.geojson`` holds one feature per current WA project, dissolved from the
curated boundaries (EPSG:7844). Geometries are simplified in EPSG:7844 degrees, then transformed
once to EPSG:4326 for web maps (RFC 7946 has no ``crs`` member); the manifest entry records both
CRS codes, the transformation actually used, the simplification tolerance with its unit and CRS,
and the boundary snapshot date.

``cea-<sha8>.geojson`` holds one feature per curated Carbon Estimation Area polygon of the
current WA projects, read from ``curated/cea.parquet`` (EPSG:7844) and simplified and
transformed exactly as the project areas; its manifest entry carries the same CRS,
transformation and simplification fields plus ``cea_as_of``, the latest CEA snapshot date.
It is written only when the CEA source row in ``data/SOURCES.md`` has ``redistribute_public``
true. Otherwise the file is skipped with a reason printed to stdout and no manifest entry is
added; the rest of the export proceeds. Feature properties are ``project_id`` only, because the
source has no CEA identifier.

The trend outputs follow the same gate. ``marts.fct_vegetation_trend.extent`` is ``cea`` for
projects whose Sentinel-2 pixels were masked to Carbon Estimation Area polygons and
``project_area`` otherwise. While the CEA source row is not true (false or missing),
``trend.parquet``, ``trend-by-project.json`` and the recorded trend grid are built from the rows
whose ``extent`` is not ``cea``, a line ``trend: N CEA-masked row(s) withheld`` is printed with
the reason, and both manifest entries record ``withheld_cea_rows: N``. When the row is true
nothing is withheld and ``withheld_cea_rows`` is 0. Each point in ``trend-by-project.json``
carries its ``extent`` so a reader can tell which rows are CEA-masked.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from collections.abc import Collection
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import geopandas
import numpy as np
import pyproj
import shapely
from geoframe.crs import expect_epsg
from shapely.geometry import mapping

from accu_tracker import sources
from accu_tracker.cea import CEA_SOURCE
from accu_tracker.config import Paths
from accu_tracker.s2_trend import EXTENT_CEA

log = logging.getLogger(__name__)

REGISTER_SOURCE = "CER ACCU Scheme project register"
AREAS_SOURCE = "ACCU Scheme project areas (data.gov.au)"
DEA_S2_SOURCE = "DEA Sentinel-2 ARD (Geoscience Australia)"

TABLE_SOURCES: dict[str, tuple[str, ...]] = {
    "projects": (REGISTER_SOURCE,),
    "issuance": (REGISTER_SOURCE,),
    "changes": (REGISTER_SOURCE,),
    "summary": (REGISTER_SOURCE,),
    # Trend rows with extent EXTENT_CEA also derive from CEA_SOURCE. That source is conditional and
    # deliberately not listed, so a false or missing CEA row withholds those rows (see
    # cea_redistributable and REQUIRED_TABLE_SOURCES) instead of refusing the export.
    "trend": (AREAS_SOURCE, DEA_S2_SOURCE),
    "project-areas": (AREAS_SOURCE, REGISTER_SOURCE),
    "cea": (CEA_SOURCE,),
}
# CEA is optional: a false or missing row skips cea.geojson instead of refusing the export.
REQUIRED_TABLE_SOURCES: dict[str, tuple[str, ...]] = {
    k: v for k, v in TABLE_SOURCES.items() if k != "cea"
}

FORMAT_VERSION = 1
DBT_HINT = "run `accu-tracker dbt build` first"

ISSUANCE_QUERY = "select * from marts.fct_issuance order by project_id, unit_type, fy_start_year"
PROJECTS_QUERY = "select * from marts.dim_project where is_current order by project_id"
ISSUANCE_JSON_QUERY = (
    "select project_id, unit_type, financial_year, fy_start_year, units_issued "
    "from marts.fct_issuance order by project_id, unit_type, fy_start_year"
)
CHANGES_QUERY = "select * from marts.fct_register_changes order by project_id"
PROJECT_AREAS_QUERY = (
    "select a.project_id, p.project_name as name, a.method_family, "
    "(c.project_id is not null) as changed "
    "from marts.fct_project_area a "
    "join marts.dim_project p on p.project_id = a.project_id and p.is_current "
    "left join marts.fct_register_changes c on c.project_id = a.project_id "
    "where a.project_id in "
    "(select project_id from staging.stg_project_state where state = 'Western Australia') "
    "order by a.project_id"
)
BOUNDARIES_AS_OF_QUERY = "select max(boundary_as_of) from marts.fct_project_area"
SIMPLIFY_TOLERANCE = 0.0001
SIMPLIFY_UNIT = "degree"
SOURCE_EPSG = 7844
TARGET_EPSG = 4326
COORDINATE_PRECISION = 1e-6
NO_TRANSFORMATION = "none: no features transformed"


CEA_WITHHELD_REASON = "the CEA source row is not redistributable"
# Exported trend files that carry the extent column.
CEA_TREND_FILES = ("trend.parquet", "trend-by-project.json")


def _trend_filter(withhold_cea: bool) -> str:
    """The where clause that drops CEA-masked trend rows; a fixed string, never user input."""
    return f" where extent is distinct from '{EXTENT_CEA}'" if withhold_cea else ""


def trend_query(withhold_cea: bool) -> str:
    return (
        f"select * from marts.fct_vegetation_trend{_trend_filter(withhold_cea)} "
        "order by project_id, year"
    )


def trend_json_query(withhold_cea: bool) -> str:
    return (
        "select project_id, year, extent, ndvi_median, ndvi_mean, valid_fraction, "
        "observation_count, pixel_count, crs, resolution_m, window_start, window_end "
        f"from marts.fct_vegetation_trend{_trend_filter(withhold_cea)} order by project_id, year"
    )


def trend_grid_query(withhold_cea: bool) -> str:
    return (
        "select distinct crs, resolution_m "
        f"from marts.fct_vegetation_trend{_trend_filter(withhold_cea)} order by crs, resolution_m"
    )


class ExportRefused(ValueError):
    """A table's source dataset is not marked ``redistribute_public`` true."""


def _redistributable(row: sources.SourceRow) -> bool:
    return row.redistribute_public.strip().lower() == "true"


def check_redistributable(
    sources_md: Path, tables: dict[str, tuple[str, ...]] = REQUIRED_TABLE_SOURCES
) -> None:
    """Raise ``ExportRefused`` naming every table with a source that is missing or not true."""
    by_source = {row.source: row for row in sources.read_rows(sources_md)}
    lines: list[str] = []
    for table, needed in tables.items():
        for source in needed:
            row = by_source.get(source)
            if row is None:
                lines.append(f"table '{table}': source '{source}' has no row in {sources_md}")
            elif not _redistributable(row):
                lines.append(
                    f"table '{table}': source '{source}' has redistribute_public "
                    f"'{row.redistribute_public}'"
                )
    if lines:
        raise ExportRefused("\n".join(lines))


def cea_redistributable(sources_md: Path) -> bool:
    """True when the CEA source row exists and is redistribute_public true."""
    by_source = {row.source: row for row in sources.read_rows(sources_md)}
    row = by_source.get(CEA_SOURCE)
    return row is not None and _redistributable(row)


def cea_skip_reason(sources_md: Path) -> str | None:
    """Why ``cea.geojson`` must not be written, or None when its source is redistributable."""
    if cea_redistributable(sources_md):
        return None
    try:
        check_redistributable(sources_md, {"cea": TABLE_SOURCES["cea"]})
    except ExportRefused as exc:
        return f"cea.geojson skipped: {exc}"
    return None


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


def _trend_by_project(
    con: duckdb.DuckDBPyConnection, withhold_cea: bool
) -> dict[str, list[dict[str, Any]]]:
    series: dict[str, list[dict[str, Any]]] = {}
    for record in _records(con, trend_json_query(withhold_cea)):
        project_id = record.pop("project_id")
        series.setdefault(project_id, []).append(record)
    return series


def _trend_grid(con: duckdb.DuckDBPyConnection, withhold_cea: bool) -> dict[str, Any]:
    """Operation CRS and cell size behind the exported trend pixel counts (practice P-313)."""
    rows = con.execute(trend_grid_query(withhold_cea)).fetchall()
    return {
        "crs": sorted({row[0] for row in rows}),
        "resolution_m": sorted({float(row[1]) for row in rows}),
        "resolution_unit": "metre",
    }


def _polygonal(geometry: Any) -> Any | None:
    """Keep only the polygon parts of ``geometry``; None when no non-empty polygon remains.

    ``make_valid`` can return a GeometryCollection holding polygons and lines, and
    ``set_precision`` can collapse a sliver to an empty polygon; neither belongs in a
    Polygon/MultiPolygon-only feature collection.
    """
    if geometry is None or geometry.is_empty:
        return None
    polygons = [
        part
        for part in shapely.get_parts(geometry)
        if isinstance(part, shapely.Polygon) and not part.is_empty
    ]
    if not polygons:
        return None
    if len(polygons) == 1 and geometry.geom_type == "Polygon":
        return polygons[0]
    return shapely.MultiPolygon(polygons)


def _project_area_collection(
    parquet_path: Path, attributes: list[dict[str, Any]]
) -> tuple[dict[str, Any], str]:
    """GeoJSON FeatureCollection of dissolved, simplified project areas in EPSG:4326.

    Returns the collection and the description of the transformation pyproj actually used,
    or ``NO_TRANSFORMATION`` when no feature was transformed. Only polygonal parts are kept;
    a project whose geometry has none is dropped with a logged reason.
    """
    if not parquet_path.is_file():
        raise FileNotFoundError(
            f"no curated boundaries at {parquet_path}; run `accu-tracker curate boundaries`"
        )
    gdf = geopandas.read_parquet(parquet_path, columns=["project_id", "geometry"])
    expect_epsg(gdf.crs, SOURCE_EPSG)
    wanted = [attrs["project_id"] for attrs in attributes]
    dissolved = gdf[gdf["project_id"].isin(wanted)].dissolve(by="project_id")
    # Simplify while still in the source CRS, where the tolerance is in degrees.
    simplified = dissolved.geometry.simplify(SIMPLIFY_TOLERANCE, preserve_topology=True)

    items: list[tuple[dict[str, Any], Any]] = []
    for attrs in attributes:
        project_id = attrs["project_id"]
        if project_id not in simplified.index:
            log.warning("project %s dropped from project areas: no curated boundary", project_id)
            continue
        properties = {
            "project_id": project_id,
            "name": attrs["name"],
            "method_family": attrs["method_family"],
            "changed": bool(attrs["changed"]),
        }
        items.append((properties, simplified.loc[project_id]))
    features, description = _web_features(items, "project areas")
    return {"type": "FeatureCollection", "features": features}, description


def _web_features(
    items: list[tuple[dict[str, Any], Any]], layer: str
) -> tuple[list[dict[str, Any]], str]:
    """GeoJSON features in EPSG:4326 from (properties, simplified EPSG:7844 geometry) pairs.

    Returns the features and the description of the transformation pyproj actually used, or
    ``NO_TRANSFORMATION`` when no feature was transformed. Only polygonal parts are kept; an
    item whose geometry has none is dropped with a logged reason naming ``layer``.
    """
    expect_epsg(pyproj.CRS.from_epsg(TARGET_EPSG), TARGET_EPSG)
    transformer = pyproj.Transformer.from_crs(SOURCE_EPSG, TARGET_EPSG, always_xy=True)

    def reproject(coords: Any) -> Any:
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    features: list[dict[str, Any]] = []
    transformed = False
    for properties, source_geometry in items:
        project_id = properties["project_id"]
        geometry = _polygonal(source_geometry)
        if geometry is None:
            log.warning("project %s dropped from %s: no polygonal geometry", project_id, layer)
            continue
        geometry = shapely.transform(geometry, reproject)
        transformed = True
        geometry = _polygonal(shapely.set_precision(geometry, COORDINATE_PRECISION))
        if geometry is None:
            log.warning(
                "project %s dropped from %s: geometry empty after rounding to %s degree",
                project_id,
                layer,
                COORDINATE_PRECISION,
            )
            continue
        geometry = shapely.orient_polygons(geometry, exterior_cw=False)
        features.append(
            {"type": "Feature", "geometry": mapping(geometry), "properties": properties}
        )
    if not transformed:
        return features, NO_TRANSFORMATION
    # Only valid after a transform ran; it raises ProjError before that.
    return features, transformer.get_last_used_operation().description


def _cea_collection(
    parquet_path: Path, project_ids: Collection[str]
) -> tuple[dict[str, Any], str, str]:
    """GeoJSON FeatureCollection of simplified CEA polygons in EPSG:4326.

    One feature per curated polygon row of ``project_ids``, with ``project_id`` as the only
    property. Returns the collection, the transformation description and the latest ``as_of``
    of the kept rows (empty when none).
    """
    if not parquet_path.is_file():
        raise FileNotFoundError(f"no curated CEA at {parquet_path}; run `accu-tracker curate cea`")
    gdf = geopandas.read_parquet(
        parquet_path, columns=["project_id", "feature_index", "geometry", "as_of"]
    )
    expect_epsg(gdf.crs, SOURCE_EPSG)
    kept = gdf[gdf["project_id"].isin(set(project_ids))]
    kept = kept.sort_values(["project_id", "feature_index"])
    # Simplify while still in the source CRS, where the tolerance is in degrees.
    simplified = kept.geometry.simplify(SIMPLIFY_TOLERANCE, preserve_topology=True)
    items = [
        ({"project_id": project_id}, geometry)
        for project_id, geometry in zip(kept["project_id"], simplified, strict=True)
    ]
    features, description = _web_features(items, "cea")
    as_of = str(kept["as_of"].max()) if len(kept) else ""
    return {"type": "FeatureCollection", "features": features}, description, as_of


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


def _write_json(payload: Any, export_dir: Path, stem: str, ext: str = "json") -> tuple[str, str]:
    tmp = export_dir / f".{stem}.tmp.{ext}"
    try:
        tmp.write_bytes(_json_bytes(payload))
        return _install(tmp, export_dir, stem, ext)
    finally:
        tmp.unlink(missing_ok=True)


def run_export(paths: Paths, sources_md: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """Write the versioned outputs and the manifest; return the manifest."""
    check_redistributable(sources_md)
    if not paths.duckdb.is_file():
        raise FileNotFoundError(f"no DuckDB file at {paths.duckdb}; {DBT_HINT}")
    stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    withhold_cea = not cea_redistributable(sources_md)
    skip_reason = cea_skip_reason(sources_md) if withhold_cea else None
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        try:
            latest = con.execute("select max(as_of) from staging.stg_register").fetchone()
            if latest is None or latest[0] is None:
                raise ValueError("staging.stg_register has no rows")
            as_of_date: date = latest[0]
            as_of = as_of_date.isoformat()
            parquet_queries = {
                "trend": trend_query(withhold_cea),
                "issuance": ISSUANCE_QUERY,
                "projects": PROJECTS_QUERY,
                "changes": CHANGES_QUERY,
            }
            parquet_rows = {stem: _count(con, query) for stem, query in parquet_queries.items()}
            changes = _records(con, CHANGES_QUERY)
            issuance = _records(con, ISSUANCE_JSON_QUERY)
            trend = _trend_by_project(con, withhold_cea)
            trend_grid = _trend_grid(con, withhold_cea)
            withheld_cea_rows = 0
            if withhold_cea:
                withheld_row = con.execute(
                    f"select count(*) from marts.fct_vegetation_trend where extent = '{EXTENT_CEA}'"
                ).fetchone()
                withheld_cea_rows = int(withheld_row[0]) if withheld_row else 0
            summary = _summary(con, as_of)
            area_attributes = _records(con, PROJECT_AREAS_QUERY)
            boundary_row = con.execute(BOUNDARIES_AS_OF_QUERY).fetchone()
            if boundary_row is None or boundary_row[0] is None:
                raise ValueError("marts.fct_project_area has no boundary snapshot")
            boundaries_as_of = str(_jsonable(boundary_row[0]))
        except duckdb.CatalogException as exc:
            raise ValueError(f"warehouse is missing a table ({exc}); {DBT_HINT}") from exc

        areas, transformation = _project_area_collection(
            paths.boundaries_parquet(boundaries_as_of), area_attributes
        )
        cea: dict[str, Any] | None = None
        cea_transformation = ""
        cea_as_of = ""
        if skip_reason:
            print(skip_reason, flush=True)
        message = f"trend: {withheld_cea_rows} CEA-masked row(s) withheld"
        print(f"{message} ({CEA_WITHHELD_REASON})" if withhold_cea else message, flush=True)
        if not skip_reason:
            cea, cea_transformation, cea_as_of = _cea_collection(
                paths.cea_parquet, [attrs["project_id"] for attrs in area_attributes]
            )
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
            if logical in CEA_TREND_FILES:
                files[logical].update(trend_grid)
                files[logical]["withheld_cea_rows"] = withheld_cea_rows

        for stem, query in parquet_queries.items():
            written = _write_parquet(con, query, paths.export_dir, stem)
            record(f"{stem}.parquet", written, parquet_rows[stem])
        for stem, (payload, rows) in json_payloads.items():
            written = _write_json(payload, paths.export_dir, stem)
            record(f"{stem}.json", written, rows)
        written = _write_json(areas, paths.export_dir, "project-areas", ext="geojson")
        record("project-areas.geojson", written, len(areas["features"]))
        files["project-areas.geojson"].update(
            {
                "source_crs": f"EPSG:{SOURCE_EPSG}",
                "target_crs": f"EPSG:{TARGET_EPSG}",
                "transformation": transformation,
                "simplify_tolerance": SIMPLIFY_TOLERANCE,
                "simplify_unit": SIMPLIFY_UNIT,
                "simplify_crs": f"EPSG:{SOURCE_EPSG}",
                "boundaries_as_of": boundaries_as_of,
            }
        )
        if cea is not None:
            written = _write_json(cea, paths.export_dir, "cea", ext="geojson")
            record("cea.geojson", written, len(cea["features"]))
            files["cea.geojson"].update(
                {
                    "source_crs": f"EPSG:{SOURCE_EPSG}",
                    "target_crs": f"EPSG:{TARGET_EPSG}",
                    "transformation": cea_transformation,
                    "simplify_tolerance": SIMPLIFY_TOLERANCE,
                    "simplify_unit": SIMPLIFY_UNIT,
                    "simplify_crs": f"EPSG:{SOURCE_EPSG}",
                    "cea_as_of": cea_as_of,
                }
            )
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
