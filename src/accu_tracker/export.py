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
and the boundary snapshot date. Each feature's properties are ``project_id``, ``name``,
``method_family``, ``changed`` and the four trend fields ``trend_class``, ``slope_per_year``,
``mk_p_value`` and ``fitted_years`` (``PROJECT_AREA_TREND_FIELDS``), read from
``marts.fct_vegetation_summary``. ``trend_class`` is ``rising`` or ``falling`` when the
Mann-Kendall p-value is below 0.10 on at least 4 fitted years and the Theil-Sen slope is positive
or negative, ``no_clear_trend`` otherwise and ``not_tested`` below 4 years (the same rule as the
offsets page); a project with no summary row is ``not_tested`` with 0 fitted years. While the
CEA source row is not true, a project with any CEA-masked trend row gets ``not_tested`` and null
slope, p-value and fitted years, because the class would derive from CEA rows. ``FORMAT_VERSION``
is unchanged because the new properties are additive.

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

Four WA offsets files follow the ACCU files: ``offsets-<sha8>.geojson`` (one dissolved,
simplified feature per current offset at the latest offsets ``as_of`` that has a curated
geometry, in EPSG:4326), ``offset-trend-<sha8>.json``, ``offset-overlap-<sha8>.json`` and
``offset-trend-sensitivity-<sha8>.json`` (the class counts of
``marts.fct_offset_trend_sensitivity`` at Mann-Kendall alphas 0.05, 0.10 and 0.20 and at the
pre-v2 slope cut-offs). They are all-or-nothing and never a refusal. They are skipped, with the
reason printed to stdout (full paths) and recorded under ``skipped.offsets`` in the
manifest (path-free, because the manifest is uploaded; ``skipped`` is always present, ``{}``
when nothing is skipped), when the offsets row in ``data/SOURCES.md`` is missing or not
``redistribute_public`` true, when an offsets mart is absent from the DuckDB file, when
``marts.fct_offset_area`` has no ``as_of``, or when the curated geometry parquet for that
``as_of`` is missing. Only the fields in ``OFFSET_FEATURE_FIELDS``, ``OFFSET_TREND_FIELDS``,
``OFFSET_OVERLAP_FIELDS`` and ``OFFSET_SENSITIVITY_FIELDS`` are published; the free-text and
party fields in
``OFFSET_WITHHELD_FIELDS`` are never written. Each offsets manifest entry records the offsets
``as_of``, the CRS pair, the area CRS and unit, the licence and the attribution. Current
offsets with no curated polygon, normally the fund-only ones, are left out of the GeoJSON and
counted in ``fund_only_offsets``; the count includes any other current offset with no polygon.

``offset-overlap`` follows the CEA gate too: its ``touches_cea`` column is derived from the
curated CEA. While the CEA source row is not true (false or missing), every row is still written,
with ``touches_cea`` null, a line ``offset-overlap: N touches_cea value(s) withheld`` is printed
with the reason (N is the number of non-null values nulled), and the manifest entry records
``withheld_touches_cea_rows: N``. When the row is true the file and entry are unchanged and the
key is absent.

Two map files are written with the offsets files. ``offset-points-<sha8>.geojson`` holds one
Point per offset kept in ``offsets-<sha8>.geojson``, so the two files hold the same offsets in
the same order by construction, also when an offset is dropped from ``offsets`` for an empty
polygon, with ``offset_id`` and ``trend_class`` as its only properties. The
point is ``shapely.point_on_surface`` of the stored, unsimplified EPSG:7844 polygon, transformed
once to EPSG:4326 and rounded to ``COORDINATE_PRECISION`` degrees (the unrounded point is kept
when rounding would move it off the stored polygon). Its manifest entry carries the offsets
fields (as_of, CRS pair, area CRS and unit, licence, attribution), the transformation actually
used and ``point_method``. ``wa-boundary-<sha8>.geojson`` holds one feature, the Western
Australia polygon from the newest raw ABS snapshot (``raw/abs-states/<as_of>/wa-boundary.json``,
EPSG:7844), simplified in EPSG:7844 degrees and transformed once to EPSG:4326. Its manifest
entry carries the CRS pair, the transformation, the simplification tolerance, unit and CRS,
``boundary_as_of`` (the raw snapshot date), the licence ``ABS_LICENCE`` (CC BY 4.0) and
``ABS_ATTRIBUTION``. Both files are attempted only when the offsets files are written. The
boundary is skipped on its own, with ``skipped['wa-boundary']`` (path-free) and a stdout line,
when the ABS row in ``data/SOURCES.md`` is missing or not ``redistribute_public`` true or when
no raw snapshot exists (``accu-tracker ingest abs-states --yes``); the offsets files and the
rest of the export still proceed. ``accu-tracker monthly`` does not fetch the boundary.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from collections.abc import Callable, Collection, Sequence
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
from accu_tracker.abs_states import ABS_STATES_SOURCE, latest_snapshot, read_wa_boundary
from accu_tracker.cea import CEA_SOURCE
from accu_tracker.config import Paths
from accu_tracker.offsets import OFFSETS_SOURCE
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
    # cea_redistributable and REQUIRED_TABLE_SOURCES) instead of refusing the export. The same
    # holds for offset-overlap: its touches_cea comes from the curated CEA, so a false or missing
    # CEA row nulls that column (see _write_offsets) rather than refusing the export.
    "trend": (AREAS_SOURCE, DEA_S2_SOURCE),
    "project-areas": (AREAS_SOURCE, REGISTER_SOURCE),
    "cea": (CEA_SOURCE,),
    "offsets": (OFFSETS_SOURCE, DEA_S2_SOURCE),
    "offset-trend": (OFFSETS_SOURCE, DEA_S2_SOURCE),
    "offset-overlap": (OFFSETS_SOURCE, REGISTER_SOURCE, AREAS_SOURCE),
    "offset-trend-sensitivity": (OFFSETS_SOURCE, DEA_S2_SOURCE),
    "offset-points": (OFFSETS_SOURCE, DEA_S2_SOURCE),
    "wa-boundary": (ABS_STATES_SOURCE,),
}
OFFSET_LOGICALS = ("offsets", "offset-trend", "offset-overlap", "offset-trend-sensitivity")
# The two map files written with the offsets files. They are not in OFFSET_LOGICALS, which lists
# the files the offsets page links to.
OFFSET_MAP_LOGICALS = ("offset-points", "wa-boundary")
# CEA and the offsets files are optional: a false or missing row skips them instead of refusing
# the export.
OPTIONAL_TABLES = frozenset({"cea", *OFFSET_LOGICALS, *OFFSET_MAP_LOGICALS})
REQUIRED_TABLE_SOURCES: dict[str, tuple[str, ...]] = {
    k: v for k, v in TABLE_SOURCES.items() if k not in OPTIONAL_TABLES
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
PROJECT_AREA_TREND_FIELDS = ("trend_class", "slope_per_year", "mk_p_value", "fitted_years")


def project_areas_query(withhold_cea: bool) -> str:
    """Project-area attributes with the vegetation trend class from the summary mart.

    A project with no summary row is ``not_tested`` with zero fitted years. While
    ``withhold_cea`` is true, a project with any CEA-masked trend row gets the
    ``not_tested`` class and null slope, p-value and fitted years, so nothing derived from CEA
    rows is published.
    """
    masked = (
        "a.project_id in (select project_id from marts.fct_vegetation_trend "
        f"where extent = '{EXTENT_CEA}')"
        if withhold_cea
        else "false"
    )
    return (
        "select a.project_id, p.project_name as name, a.method_family, "
        "(c.project_id is not null) as changed, "
        f"case when {masked} then 'not_tested' "
        "else coalesce(v.trend_class, 'not_tested') end as trend_class, "
        f"case when {masked} then null else v.ndvi_slope_per_year end as slope_per_year, "
        f"case when {masked} then null else v.mk_p_value end as mk_p_value, "
        f"case when {masked} then null else coalesce(v.fitted_years, 0) end as fitted_years "
        "from marts.fct_project_area a "
        "join marts.dim_project p on p.project_id = a.project_id and p.is_current "
        "left join marts.fct_register_changes c on c.project_id = a.project_id "
        "left join marts.fct_vegetation_summary v on v.project_id = a.project_id "
        "where a.project_id in "
        "(select project_id from staging.stg_project_state where state = 'Western Australia') "
        "order by a.project_id"
    )


PROJECT_AREAS_QUERY = project_areas_query(False)
BOUNDARIES_AS_OF_QUERY = "select max(boundary_as_of) from marts.fct_project_area"
SIMPLIFY_TOLERANCE = 0.0001
SIMPLIFY_UNIT = "degree"
SOURCE_EPSG = 7844
AREA_EPSG = 3577
TARGET_EPSG = 4326
COORDINATE_PRECISION = 1e-6
NO_TRANSFORMATION = "none: no features transformed"

# The published fields of the offsets files; nothing else is written.
OFFSET_FEATURE_FIELDS = (
    "offset_id",
    "offset_type",
    "statutory_part",
    "offset_bioregions",
    "stated_area_ha",
    "computed_area_ha",
    "decision_year",
    "trend_class",
    "slope_per_year",
    "mk_p_value",
    "fitted_years",
    "is_small_site",
    "surroundings_class",
    "surroundings_reason",
    "surroundings_slope",
    "surroundings_p",
    "surroundings_ring_class",
)
OFFSET_TREND_FIELDS = (
    "offset_id",
    "year",
    "ndvi_median",
    "valid_fraction",
    "observation_count",
    "ring_ndvi_median",
)
OFFSET_OVERLAP_FIELDS = (
    "offset_id",
    "project_id",
    "project_name",
    "overlap_ha",
    "share_of_offset",
    "share_of_project",
    "touches_cea",
    "is_sliver",
)
OFFSET_SENSITIVITY_FIELDS = ("method", "parameter", "trend_class", "offset_count")
# Fields that must never be published. Used by tests only; the queries select by name.
OFFSET_WITHHELD_FIELDS = (
    "proponent",
    "delivery_agent",
    "security_arrangements",
    "governance_arrangements",
    "rationale",
    "offset_conditions",
    "offset_location",
    "project_location",
    "project_name",
    "project_number",
    "decision_number",
)
OFFSETS_MARTS = (
    "dim_offset",
    "fct_offset_area",
    "fct_offset_vegetation_summary",
    "fct_offset_vegetation_trend",
    "fct_offset_accu_overlap",
    "fct_offset_trend_sensitivity",
    "fct_offset_surroundings",
    "fct_offset_ring_trend",
)
OFFSETS_LICENCE = "CC BY-NC 4.0"
OFFSETS_ATTRIBUTION = (
    'Source: Department of Water and Environmental Regulation, layer "WA Offsets Register '
    '(DWER-078)", licensed under CC BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/). '
    "The data was modified: fields were selected, areas, vegetation trends and ACCU overlaps "
    "were computed, and geometries were dissolved, simplified and reprojected."
)
OFFSETS_SKIP_PREFIX = "offsets files skipped: "
WA_BOUNDARY_SKIP_PREFIX = "wa-boundary skipped: "
ABS_LICENCE = "CC BY 4.0"
ABS_ATTRIBUTION = (
    "Based on Australian Bureau of Statistics data (CC BY 4.0). Source: Australian Bureau of "
    "Statistics, Australian Statistical Geography Standard (ASGS) Edition 3, 2021, States and "
    "Territories (generalised), licensed under CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/). The data was modified: Western Australia "
    "was selected, simplified and reprojected."
)
POINT_METHOD = "shapely point_on_surface of the stored EPSG:7844 polygon, before simplification"
WA_STATE_PROPERTIES = {"state_code": "5", "state_name": "Western Australia"}
SOURCES_MD_NAME = "SOURCES.md"
OFFSETS_FEATURES_QUERY = (
    "select s.offset_id, s.offset_type, s.statutory_part, s.offset_bioregions, "
    "a.stated_area_ha, a.computed_area_ha, s.decision_year, s.trend_class, "
    "s.slope_per_year, s.mk_p_value, s.fitted_years, s.is_small_site, "
    "v.comparison_class as surroundings_class, v.not_compared_reason as surroundings_reason, "
    "v.gap_slope_per_year as surroundings_slope, v.gap_mk_p_value as surroundings_p, "
    "v.ring_trend_class as surroundings_ring_class "
    "from marts.fct_offset_vegetation_summary s "
    "left join marts.fct_offset_area a on a.offset_id = s.offset_id and a.as_of = ? "
    "left join marts.fct_offset_surroundings v on v.offset_id = s.offset_id"
)
OFFSET_TREND_QUERY = (
    "select t.offset_id, t.year, t.ndvi_median, t.valid_fraction, t.observation_count, "
    "case when v.comparison_class <> 'not_compared' then r.ndvi_median end as ring_ndvi_median "
    "from marts.fct_offset_vegetation_trend t "
    "left join marts.fct_offset_surroundings v on v.offset_id = t.offset_id "
    "left join marts.fct_offset_ring_trend r on r.offset_id = t.offset_id and r.year = t.year "
    "order by t.offset_id, t.year"
)
OFFSET_OVERLAP_QUERY = (
    "select offset_id, project_id, project_name, overlap_ha, share_of_offset, "
    "share_of_project, touches_cea, is_sliver "
    "from marts.fct_offset_accu_overlap order by offset_id, project_id"
)
OFFSET_SENSITIVITY_QUERY = (
    "select method, parameter, trend_class, offset_count "
    "from marts.fct_offset_trend_sensitivity order by method, parameter, trend_class"
)
OFFSET_TREND_GRID_QUERY = (
    "select crs, resolution_m, window_start, window_end from marts.fct_offset_vegetation_trend"
)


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
    sources_md: Path,
    tables: dict[str, tuple[str, ...]] = REQUIRED_TABLE_SOURCES,
    *,
    where: str | None = None,
) -> None:
    """Raise ``ExportRefused`` naming every table with a source that is missing or not true.

    ``where`` replaces the SOURCES.md path in the message, for text that is published.
    """
    by_source = {row.source: row for row in sources.read_rows(sources_md)}
    lines: list[str] = []
    for table, needed in tables.items():
        for source in needed:
            row = by_source.get(source)
            if row is None:
                lines.append(
                    f"table '{table}': source '{source}' has no row in {where or sources_md}"
                )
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


def offsets_redistributable(sources_md: Path) -> bool:
    """True when the offsets source row exists and is redistribute_public true."""
    by_source = {row.source: row for row in sources.read_rows(sources_md)}
    row = by_source.get(OFFSETS_SOURCE)
    return row is not None and _redistributable(row)


def offsets_skip_reason(sources_md: Path, *, public: bool = False) -> str | None:
    """Why the offsets files must not be written, or None when their source is redistributable.

    The default text names full paths, for stdout. ``public=True`` gives the path-free text
    that goes in the manifest, which is uploaded.
    """
    if offsets_redistributable(sources_md):
        return None
    where = SOURCES_MD_NAME if public else str(sources_md)
    try:
        check_redistributable(sources_md, {"offsets": (OFFSETS_SOURCE,)}, where=where)
    except ExportRefused as exc:
        return f"{OFFSETS_SKIP_PREFIX}{exc}; set redistribute_public to true in {where}"
    return None


def abs_states_redistributable(sources_md: Path) -> bool:
    """True when the ABS states source row exists and is redistribute_public true."""
    by_source = {row.source: row for row in sources.read_rows(sources_md)}
    row = by_source.get(ABS_STATES_SOURCE)
    return row is not None and _redistributable(row)


def wa_boundary_skip_reason(sources_md: Path, paths: Paths, *, public: bool = False) -> str | None:
    """Why ``wa-boundary`` must not be written, or None when it can be.

    The default text may name full paths, for stdout. ``public=True`` gives the path-free text
    that goes in the manifest, which is uploaded.
    """
    where = SOURCES_MD_NAME if public else str(sources_md)
    if not abs_states_redistributable(sources_md):
        try:
            check_redistributable(
                sources_md, {"wa-boundary": TABLE_SOURCES["wa-boundary"]}, where=where
            )
        except ExportRefused as exc:
            return f"{WA_BOUNDARY_SKIP_PREFIX}{exc}; set redistribute_public to true in {where}"
        return None
    if latest_snapshot(paths) is None:
        return (
            f"{WA_BOUNDARY_SKIP_PREFIX}no raw ABS states snapshot; "
            "run `accu-tracker ingest abs-states --yes`"
        )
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
            **{field: _jsonable(attrs[field]) for field in PROJECT_AREA_TREND_FIELDS},
        }
        items.append((properties, simplified.loc[project_id]))
    features, description = _web_features(items, "project areas")
    return {"type": "FeatureCollection", "features": features}, description


def _web_features(
    items: list[tuple[dict[str, Any], Any]], layer: str, id_key: str = "project_id"
) -> tuple[list[dict[str, Any]], str]:
    """GeoJSON features in EPSG:4326 from (properties, simplified EPSG:7844 geometry) pairs.

    Returns the features and the description of the transformation pyproj actually used, or
    ``NO_TRANSFORMATION`` when no feature was transformed. Only polygonal parts are kept; an
    item whose geometry has none is dropped with a logged reason naming ``layer``; the item is
    identified by ``properties[id_key]``.
    """
    expect_epsg(pyproj.CRS.from_epsg(TARGET_EPSG), TARGET_EPSG)
    transformer = pyproj.Transformer.from_crs(SOURCE_EPSG, TARGET_EPSG, always_xy=True)

    def reproject(coords: Any) -> Any:
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    noun = id_key.removesuffix("_id")
    features: list[dict[str, Any]] = []
    transformed = False
    for properties, source_geometry in items:
        item_id = properties[id_key]
        geometry = _polygonal(source_geometry)
        if geometry is None:
            log.warning("%s %s dropped from %s: no polygonal geometry", noun, item_id, layer)
            continue
        geometry = shapely.transform(geometry, reproject)
        transformed = True
        geometry = _polygonal(shapely.set_precision(geometry, COORDINATE_PRECISION))
        if geometry is None:
            log.warning(
                "%s %s dropped from %s: geometry empty after rounding to %s degree",
                noun,
                item_id,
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


def _offsets_data_skip_reason(
    con: duckdb.DuckDBPyConnection, paths: Paths
) -> tuple[tuple[str, str] | None, str]:
    """Why the offsets files cannot be built from the warehouse, and the offsets ``as_of``.

    The reason is a (manifest text, stdout text) pair: the manifest text is path-free, the
    stdout text names the full paths.

    Checks the marts exist before any query so a missing one is a skip, not a CatalogException.
    """
    present = {
        row[0]
        for row in con.execute(
            "select table_name from information_schema.tables where table_schema = 'marts'"
        ).fetchall()
    }
    absent = [name for name in OFFSETS_MARTS if name not in present]
    if absent:
        listed = ", ".join(f"marts.{name}" for name in absent)
        hint = "run `accu-tracker dbt build --offsets` first"
        return (
            (
                f"{OFFSETS_SKIP_PREFIX}{listed} not in the DuckDB file; {hint}",
                f"{OFFSETS_SKIP_PREFIX}{listed} not in {paths.duckdb}; {hint}",
            ),
            "",
        )
    row = con.execute("select max(as_of) from marts.fct_offset_area").fetchone()
    if row is None or row[0] is None:
        text = (
            f"{OFFSETS_SKIP_PREFIX}marts.fct_offset_area has no as_of; "
            "run `accu-tracker dbt build --offsets` first"
        )
        return (text, text), ""
    as_of = row[0].isoformat()
    geometry = paths.offsets_geometry_parquet(as_of)
    if not geometry.is_file():
        hint = "run `accu-tracker curate offsets`"
        relative = geometry.relative_to(paths.root).as_posix()
        return (
            (
                f"{OFFSETS_SKIP_PREFIX}no curated offsets geometry at {relative} "
                f"under the data root; {hint}",
                f"{OFFSETS_SKIP_PREFIX}no curated offsets geometry at {geometry}; {hint}",
            ),
            as_of,
        )
    return None, as_of


def _offset_order(offset_id: str) -> tuple[int, int, str]:
    """Numeric order for all-digit ids, string order otherwise; a total order either way."""
    return (0, int(offset_id), offset_id) if offset_id.isdigit() else (1, 0, offset_id)


def _offsets_collection(
    con: duckdb.DuckDBPyConnection, geometry_path: Path, as_of: str
) -> tuple[dict[str, Any], str, int]:
    """GeoJSON FeatureCollection of the current offsets in EPSG:4326.

    Returns the collection, the transformation description and the number of current offsets
    with no curated geometry. A missing geometry that is not a fund-only offset is logged.
    """
    cursor = con.execute(OFFSETS_FEATURES_QUERY, [date.fromisoformat(as_of)])
    attributes = [dict(zip(OFFSET_FEATURE_FIELDS, row, strict=True)) for row in cursor.fetchall()]
    ordered = sorted(attributes, key=lambda attrs: _offset_order(attrs["offset_id"]))
    gdf = geopandas.read_parquet(geometry_path, columns=["offset_id", "geometry"])
    expect_epsg(gdf.crs, SOURCE_EPSG)
    # Simplify while still in the source CRS, where the tolerance is in degrees.
    simplified = gdf.set_index("offset_id").geometry.simplify(
        SIMPLIFY_TOLERANCE, preserve_topology=True
    )
    fund_only = {
        row[0]
        for row in con.execute(
            "select offset_id from staging.stg_offsets "
            "where is_fund_only and as_of = (select max(as_of) from staging.stg_offsets)"
        ).fetchall()
    }
    items: list[tuple[dict[str, Any], Any]] = []
    without_geometry = 0
    for attrs in ordered:
        offset_id = attrs["offset_id"]
        if offset_id not in simplified.index:
            without_geometry += 1
            if offset_id not in fund_only:
                log.warning(
                    "offset %s left out of offsets: no curated geometry and not fund-only",
                    offset_id,
                )
            continue
        items.append((attrs, simplified.loc[offset_id]))
    features, description = _web_features(items, "offsets", id_key="offset_id")
    return {"type": "FeatureCollection", "features": features}, description, without_geometry


def _offset_points_collection(
    geometry_path: Path, kept: Sequence[tuple[str, str]]
) -> tuple[dict[str, Any], str]:
    """GeoJSON FeatureCollection of one point per offset kept in ``offsets``.

    ``kept`` holds (offset_id, trend_class) of the features ``_offsets_collection`` kept, in
    their order: the offsets and their order are those of that collection, so an offset dropped
    there (no polygon, or empty after simplification and rounding) is dropped here. Each point is
    ``point_on_surface`` of the stored (unsimplified) EPSG:7844 polygon, transformed to
    EPSG:4326 with the transformer of ``_web_features`` and rounded to ``COORDINATE_PRECISION``;
    when the rounded point is no longer covered by the stored polygon the unrounded point is
    kept. Returns the collection and the description of the transformation actually used, or
    ``NO_TRANSFORMATION`` when no point was transformed.
    """
    gdf = geopandas.read_parquet(geometry_path, columns=["offset_id", "geometry"])
    expect_epsg(gdf.crs, SOURCE_EPSG)
    stored = gdf.set_index("offset_id").geometry
    expect_epsg(pyproj.CRS.from_epsg(TARGET_EPSG), TARGET_EPSG)
    transformer = pyproj.Transformer.from_crs(SOURCE_EPSG, TARGET_EPSG, always_xy=True)
    back = pyproj.Transformer.from_crs(TARGET_EPSG, SOURCE_EPSG, always_xy=True)
    features: list[dict[str, Any]] = []
    transformed = False
    for offset_id, trend_class in kept:
        polygon = stored.loc[offset_id]
        point = shapely.point_on_surface(polygon)
        lon, lat = transformer.transform(point.x, point.y)
        transformed = True
        exact = shapely.Point(lon, lat)
        rounded = shapely.set_precision(exact, COORDINATE_PRECISION)
        x, y = back.transform(rounded.x, rounded.y)
        chosen = rounded if polygon.covers(shapely.Point(x, y)) else exact
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(chosen),
                "properties": {"offset_id": offset_id, "trend_class": trend_class},
            }
        )
    # Only valid after a transform ran; it raises ProjError before that.
    description = transformer.get_last_used_operation().description if transformed else None
    return {"type": "FeatureCollection", "features": features}, description or NO_TRANSFORMATION


def _wa_boundary_collection(paths: Paths) -> tuple[dict[str, Any], str, str]:
    """GeoJSON FeatureCollection of the simplified WA polygon in EPSG:4326.

    Returns the collection, the transformation description and the raw snapshot ``as_of``.
    """
    latest = latest_snapshot(paths)
    if latest is None:
        raise FileNotFoundError("no raw ABS states snapshot; run `accu-tracker ingest abs-states`")
    boundary_as_of, snapshot_file = latest
    frame = read_wa_boundary(snapshot_file)
    expect_epsg(frame.crs, SOURCE_EPSG)
    # Simplify while still in the source CRS, where the tolerance is in degrees.
    simplified = frame.geometry.iloc[0].simplify(SIMPLIFY_TOLERANCE, preserve_topology=True)
    features, description = _web_features(
        [(dict(WA_STATE_PROPERTIES), simplified)], "wa-boundary", id_key="state_code"
    )
    return {"type": "FeatureCollection", "features": features}, description, boundary_as_of


def _offsets_area_crs(con: duckdb.DuckDBPyConnection, as_of: str) -> str:
    """The area CRS recorded in ``marts.fct_offset_area`` at ``as_of``, asserted EPSG:3577."""
    rows = con.execute(
        "select distinct area_crs from marts.fct_offset_area where as_of = ?",
        [date.fromisoformat(as_of)],
    ).fetchall()
    for (value,) in rows:
        expect_epsg(pyproj.CRS.from_user_input(value), AREA_EPSG)
    return f"EPSG:{AREA_EPSG}"


def _write_offsets(
    con: duckdb.DuckDBPyConnection,
    paths: Paths,
    as_of: str,
    record: Callable[[str, tuple[str, str], int], None],
    files: dict[str, dict[str, Any]],
    *,
    withhold_cea: bool = False,
) -> None:
    """Write the four offsets files and add their manifest entries to ``files``.

    With ``withhold_cea`` every ``touches_cea`` value of the overlap rows is nulled, because it
    derives from the curated CEA, and the count of non-null values nulled is recorded and printed.
    """
    collection, transformation, fund_only = _offsets_collection(
        con, paths.offsets_geometry_parquet(as_of), as_of
    )
    trend = _records(con, OFFSET_TREND_QUERY)
    overlap = _records(con, OFFSET_OVERLAP_QUERY)
    withheld_touches_cea = 0
    if withhold_cea:
        for row in overlap:
            if row["touches_cea"] is not None:
                withheld_touches_cea += 1
                row["touches_cea"] = None
        print(
            f"offset-overlap: {withheld_touches_cea} touches_cea value(s) withheld "
            f"({CEA_WITHHELD_REASON})",
            flush=True,
        )
    grid = con.execute(OFFSET_TREND_GRID_QUERY).fetchall()
    common = {
        "offsets_as_of": as_of,
        "source_crs": f"EPSG:{SOURCE_EPSG}",
        "target_crs": f"EPSG:{TARGET_EPSG}",
        "area_crs": _offsets_area_crs(con, as_of),
        "area_unit": "ha",
        "licence": OFFSETS_LICENCE,
        "attribution": OFFSETS_ATTRIBUTION,
    }
    written = _write_json(collection, paths.export_dir, "offsets", ext="geojson")
    record("offsets", written, len(collection["features"]))
    files["offsets"].update(
        {
            **common,
            "transformation": transformation,
            "simplify_tolerance": SIMPLIFY_TOLERANCE,
            "simplify_unit": SIMPLIFY_UNIT,
            "simplify_crs": f"EPSG:{SOURCE_EPSG}",
            "fund_only_offsets": fund_only,
        }
    )
    written = _write_json(trend, paths.export_dir, "offset-trend")
    record("offset-trend", written, len(trend))
    starts = [row[2] for row in grid if row[2] is not None]
    ends = [row[3] for row in grid if row[3] is not None]
    files["offset-trend"].update(
        {
            **common,
            "crs": sorted({row[0] for row in grid}),
            "resolution_m": sorted({float(row[1]) for row in grid}),
            "resolution_unit": "metre",
            "window_start": _jsonable(min(starts)) if starts else None,
            "window_end": _jsonable(max(ends)) if ends else None,
        }
    )
    written = _write_json(overlap, paths.export_dir, "offset-overlap")
    record("offset-overlap", written, len(overlap))
    files["offset-overlap"].update(common)
    if withhold_cea:
        files["offset-overlap"]["withheld_touches_cea_rows"] = withheld_touches_cea
    sensitivity = _records(con, OFFSET_SENSITIVITY_QUERY)
    written = _write_json(sensitivity, paths.export_dir, "offset-trend-sensitivity")
    record("offset-trend-sensitivity", written, len(sensitivity))
    files["offset-trend-sensitivity"].update(common)
    kept = [
        (f["properties"]["offset_id"], f["properties"]["trend_class"])
        for f in collection["features"]
    ]
    points, points_transformation = _offset_points_collection(
        paths.offsets_geometry_parquet(as_of), kept
    )
    written = _write_json(points, paths.export_dir, "offset-points", ext="geojson")
    record("offset-points", written, len(points["features"]))
    files["offset-points"].update(
        {**common, "transformation": points_transformation, "point_method": POINT_METHOD}
    )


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
    offsets_reason = offsets_skip_reason(sources_md, public=True)
    offsets_stdout = offsets_skip_reason(sources_md)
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
            area_attributes = _records(con, project_areas_query(withhold_cea))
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
        skipped: dict[str, str] = {}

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
        if offsets_reason is None:
            data_reason, offsets_as_of = _offsets_data_skip_reason(con, paths)
            if data_reason is not None:
                offsets_reason, offsets_stdout = data_reason
        if offsets_reason is None:
            _write_offsets(con, paths, offsets_as_of, record, files, withhold_cea=withhold_cea)
            boundary_reason = wa_boundary_skip_reason(sources_md, paths, public=True)
            if boundary_reason is not None:
                skipped["wa-boundary"] = boundary_reason
                print(wa_boundary_skip_reason(sources_md, paths), flush=True)
            else:
                boundary, boundary_transformation, boundary_as_of = _wa_boundary_collection(paths)
                written = _write_json(boundary, paths.export_dir, "wa-boundary", ext="geojson")
                record("wa-boundary", written, len(boundary["features"]))
                files["wa-boundary"].update(
                    {
                        "source_crs": f"EPSG:{SOURCE_EPSG}",
                        "target_crs": f"EPSG:{TARGET_EPSG}",
                        "transformation": boundary_transformation,
                        "simplify_tolerance": SIMPLIFY_TOLERANCE,
                        "simplify_unit": SIMPLIFY_UNIT,
                        "simplify_crs": f"EPSG:{SOURCE_EPSG}",
                        "boundary_as_of": boundary_as_of,
                        "licence": ABS_LICENCE,
                        "attribution": ABS_ATTRIBUTION,
                    }
                )
        else:
            skipped["offsets"] = offsets_reason
            print(offsets_stdout, flush=True)
    finally:
        con.close()

    manifest: dict[str, Any] = {
        "format_version": FORMAT_VERSION,
        "generated_at": stamp,
        "as_of": as_of,
        "files": files,
        "skipped": skipped,
    }
    tmp = paths.export_dir / ".manifest.tmp.json"
    try:
        tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, paths.export_dir / "manifest.json")
    finally:
        tmp.unlink(missing_ok=True)
    return manifest
