"""Count the ACCU vegetation trend classes before and after the Mann-Kendall change.

The ACCU page used to classify each mapped project by the least-squares slope of the annual NDVI
median against a fixed cut-off (``ndviSlope`` and ``trendClass`` in ``site/dashboard.js``: rising
above 0.005 per year, falling below -0.005, flat between, none without two usable years). It now
uses the rule of ``marts.fct_offset_vegetation_summary``: rising or falling when the Mann-Kendall
p is below 0.10 on at least four fitted years and the Theil-Sen slope has that sign,
no_clear_trend otherwise, not_tested below four fitted years.

This script prints the class counts under both rules for the mapped WA projects, and a transition
table (before class by after class).

    python -m accu_tracker.trend_class_counts --duckdb PATH [--withhold-cea] [--json]
    python -m accu_tracker.trend_class_counts --export DIR [--json]

It is strictly read-only: DuckDB is opened with ``read_only=True``, export files are only read,
and nothing is written except stdout. Exit 0 on success, 2 when a file or table is missing.

Before: the exported series (all ``ok`` rows of ``marts.fct_vegetation_trend`` with finite year
and NDVI median, ordered by year); fewer than two points or no variance in year is ``none``.
After: the fitted series (observation_count >= 3, NDVI median not null, year at or after the
registration year when there is one); fewer than four fitted years or a null p is ``not_tested``
(a constant series counts as p = 1.0, as in the dbt macro, so it is no_clear_trend).
A mapped project with no series is ``none`` before and ``not_tested`` after.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import warnings
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
from scipy import stats

from accu_tracker.s2_trend import EXTENT_CEA

# Same constants as site/dashboard.js.
TREND_THRESHOLD = 0.005
SLOPE_EPSILON = 1e-9
# Same values as the dbt vars of the offsets summary.
MIN_OBSERVATIONS = 3
ALPHA = 0.10
MIN_YEARS = 4

BEFORE_CLASSES = ("rising", "flat", "falling", "none")
AFTER_CLASSES = ("rising", "falling", "no_clear_trend", "not_tested")

# Same pattern as SAFE_FILE_NAME in site/dashboard.js.
SAFE_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
FILE_TREND = "trend-by-project.json"
FILE_AREAS = "project-areas.geojson"
FILE_PROJECTS = "projects.parquet"

# The WA project set the export maps (from, join and where of export.PROJECT_AREAS_QUERY), with
# only the registration year selected so the query does not depend on the summary mart.
MAPPED_QUERY = (
    "select a.project_id, p.registration_year "
    "from marts.fct_project_area a "
    "join marts.dim_project p on p.project_id = a.project_id and p.is_current "
    "where a.project_id in "
    "(select project_id from staging.stg_project_state where state = 'Western Australia') "
    "order by a.project_id"
)
AS_OF_QUERY = "select max(as_of) from staging.stg_register"
CROSSCHECK_COLUMN_QUERY = (
    "select count(*) from information_schema.columns "
    "where table_schema = 'marts' and table_name = 'fct_vegetation_summary' "
    "and column_name = 'trend_class'"
)
DBT_CLASS_QUERY = "select project_id, trend_class from marts.fct_vegetation_summary"

Point = Mapping[str, Any]


class MissingInput(Exception):
    """A required file or table is missing; the message names it."""


def _is_finite(value: Any) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def least_squares_slope(series: Iterable[Point]) -> float | None:
    """Slope of ndvi_median on year; None for fewer than two points or no variance in year."""
    points = [
        point
        for point in series
        if point and _is_finite(point.get("year")) and _is_finite(point.get("ndvi_median"))
    ]
    if len(points) < 2:
        return None
    point_count = len(points)
    mean_year = sum(float(point["year"]) for point in points) / point_count
    mean_ndvi = sum(float(point["ndvi_median"]) for point in points) / point_count
    year_variance = 0.0
    covariance = 0.0
    for point in points:
        year_offset = float(point["year"]) - mean_year
        year_variance += year_offset * year_offset
        covariance += year_offset * (float(point["ndvi_median"]) - mean_ndvi)
    return None if year_variance == 0 else covariance / year_variance


def before_class(series: Iterable[Point] | None) -> str:
    """The old client-side class: rising, flat, falling or none."""
    slope = least_squares_slope(series or [])
    if slope is None:
        return "none"
    if slope > TREND_THRESHOLD + SLOPE_EPSILON:
        return "rising"
    if slope < -TREND_THRESHOLD - SLOPE_EPSILON:
        return "falling"
    return "flat"


def after_class(series: Iterable[Point] | None, registration_year: int | None) -> str:
    """The Mann-Kendall class: rising, falling, no_clear_trend or not_tested."""
    fitted: list[tuple[float, float]] = []
    for point in series or []:
        count = point.get("observation_count")
        if count is None or not _is_finite(count) or float(count) < MIN_OBSERVATIONS:
            continue
        if not _is_finite(point.get("ndvi_median")) or not _is_finite(point.get("year")):
            continue
        year = float(point["year"])
        if registration_year is not None and year < registration_year:
            continue
        fitted.append((year, float(point["ndvi_median"])))
    if len(fitted) < MIN_YEARS:
        return "not_tested"
    years = [year for year, _ in fitted]
    values = [value for _, value in fitted]
    with warnings.catch_warnings():
        # A constant series makes scipy warn and return a NaN p.
        warnings.simplefilter("ignore")
        p_value = float(stats.kendalltau(years, values).pvalue)
        slope = float(stats.theilslopes(values, years).slope)
    if math.isnan(p_value):
        # The dbt macro gives p = 1.0 when the Mann-Kendall S is 0, which a constant series has;
        # follow it so the two classes agree. Any other NaN p is not_tested.
        return "no_clear_trend" if len(set(values)) == 1 else "not_tested"
    if p_value < ALPHA and slope > 0:
        return "rising"
    if p_value < ALPHA and slope < 0:
        return "falling"
    return "no_clear_trend"


def class_counts(classes: Iterable[str], names: Sequence[str]) -> dict[str, int]:
    """Count per class in ``names`` order, with zeros for classes that do not occur."""
    counts = dict.fromkeys(names, 0)
    for name in classes:
        counts[name] += 1
    return counts


def _transitions(before: Mapping[str, str], after: Mapping[str, str]) -> dict[str, dict[str, int]]:
    table = {name: dict.fromkeys(AFTER_CLASSES, 0) for name in BEFORE_CLASSES}
    for project_id, before_name in before.items():
        table[before_name][after[project_id]] += 1
    return table


def _result(
    mode: str,
    as_of: str | None,
    mapped: Mapping[str, int | None],
    series: Mapping[str, list[Point]],
) -> tuple[dict[str, Any], dict[str, str]]:
    before = {project_id: before_class(series.get(project_id)) for project_id in mapped}
    after = {
        project_id: after_class(series.get(project_id), registration_year)
        for project_id, registration_year in mapped.items()
    }
    result: dict[str, Any] = {
        "mode": mode,
        "as_of": as_of,
        "total": len(mapped),
        "before": class_counts(before.values(), BEFORE_CLASSES),
        "after": class_counts(after.values(), AFTER_CLASSES),
        "transitions": _transitions(before, after),
    }
    return result, after


def _text_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


def _fetch(con: duckdb.DuckDBPyConnection, sql: str, what: str) -> list[tuple[Any, ...]]:
    try:
        return con.execute(sql).fetchall()
    except duckdb.CatalogException as err:
        raise MissingInput(f"a table the {what} reads is missing ({err})") from err


def duckdb_result(path: Path, *, withhold_cea: bool) -> dict[str, Any]:
    """Counts from a warehouse file, opened read-only."""
    if not path.is_file():
        raise MissingInput(f"{path} does not exist")
    con = duckdb.connect(str(path), read_only=True)
    try:
        mapped = dict(_fetch(con, MAPPED_QUERY, "mapped project set"))
        # A fixed string, never user input.
        where = f" where extent is distinct from '{EXTENT_CEA}'" if withhold_cea else ""
        trend_rows = _fetch(
            con,
            "select project_id, year, ndvi_median, observation_count "
            f"from marts.fct_vegetation_trend{where} order by project_id, year",
            "trend series",
        )
        as_of_rows = _fetch(con, AS_OF_QUERY, "register date")
        as_of = _text_or_none(as_of_rows[0][0]) if as_of_rows else None
        has_trend_class = _fetch(con, CROSSCHECK_COLUMN_QUERY, "cross-check")[0][0] > 0
        dbt_classes = dict(_fetch(con, DBT_CLASS_QUERY, "cross-check")) if has_trend_class else {}
    finally:
        con.close()
    series: dict[str, list[Point]] = {}
    for project_id, year, ndvi_median, observation_count in trend_rows:
        series.setdefault(project_id, []).append(
            {"year": year, "ndvi_median": ndvi_median, "observation_count": observation_count}
        )
    result, after = _result("duckdb", as_of, mapped, series)
    result["withhold_cea"] = withhold_cea
    if has_trend_class:
        # A project with no summary row is not_tested, as in the export.
        mismatched = sorted(
            project_id
            for project_id, name in after.items()
            if dbt_classes.get(project_id, "not_tested") != name
        )
        result["dbt_crosscheck"] = {
            "available": True,
            "mismatches": len(mismatched),
            "mismatched_projects": mismatched[:20],
            "note": "dbt trend_class compared with the Python class per mapped project",
        }
    else:
        result["dbt_crosscheck"] = {"available": False, "note": "dbt mart not rebuilt yet"}
    return result


def _safe_name(manifest: Mapping[str, Any], logical: str) -> str:
    entry = (manifest.get("files") or {}).get(logical)
    if entry is None:
        raise MissingInput(f"manifest.json has no entry for '{logical}'")
    name = entry.get("file") if isinstance(entry, dict) else None
    if not isinstance(name, str) or not SAFE_FILE_NAME.match(name) or ".." in name:
        raise MissingInput(f"manifest entry '{logical}' has an unsafe or missing file name")
    return name


def export_result(directory: Path) -> dict[str, Any]:
    """Counts from an export directory, resolving file names through its manifest."""
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise MissingInput(f"{manifest_path} does not exist")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    paths: dict[str, Path] = {}
    for logical in (FILE_TREND, FILE_AREAS, FILE_PROJECTS):
        path = directory / _safe_name(manifest, logical)
        if not path.is_file():
            raise MissingInput(f"{path} does not exist")
        paths[logical] = path
    areas = json.loads(paths[FILE_AREAS].read_text(encoding="utf-8"))
    trend = json.loads(paths[FILE_TREND].read_text(encoding="utf-8"))
    con = duckdb.connect()
    try:
        registration_years = dict(
            con.execute(
                "select project_id, registration_year from read_parquet(?) where is_current",
                [str(paths[FILE_PROJECTS])],
            ).fetchall()
        )
    finally:
        con.close()
    mapped: dict[str, int | None] = {}
    for feature in areas["features"]:
        project_id = feature["properties"]["project_id"]
        mapped[project_id] = registration_years.get(project_id)
    result, _ = _result("export", _text_or_none(manifest.get("generated_at")), mapped, trend)
    return result


def format_text(result: Mapping[str, Any]) -> str:
    """The plain-text report."""
    lines = [f"Trend class counts ({result['mode']} mode), source as_of {result['as_of']}"]
    lines.append(f"Total mapped projects: {result['total']}")
    lines.append("Before (fixed slope cut-off):")
    lines += [f"  {name}: {count}" for name, count in result["before"].items()]
    lines.append("After (Mann-Kendall classes):")
    lines += [f"  {name}: {count}" for name, count in result["after"].items()]
    lines.append("Transitions (rows before, columns after):")
    width = max(len(name) for name in AFTER_CLASSES) + 2
    lines.append("  " + " " * width + "".join(f"{name:>{width}}" for name in AFTER_CLASSES))
    for before_name, row in result["transitions"].items():
        cells = "".join(f"{row[name]:>{width}}" for name in AFTER_CLASSES)
        lines.append(f"  {before_name:<{width}}{cells}")
    crosscheck = result.get("dbt_crosscheck")
    if crosscheck is not None:
        if crosscheck["available"]:
            lines.append(f"dbt cross-check mismatches: {crosscheck['mismatches']}")
        else:
            lines.append(f"dbt cross-check: {crosscheck['note']}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m accu_tracker.trend_class_counts",
        description=(__doc__ or "").split("\n", maxsplit=1)[0],
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--duckdb", type=Path, help="path to accu.duckdb, opened read-only")
    source.add_argument("--export", type=Path, help="export directory holding manifest.json")
    parser.add_argument(
        "--withhold-cea", action="store_true", help="duckdb mode: drop CEA-extent trend rows"
    )
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)
    if args.withhold_cea and args.duckdb is None:
        parser.error("--withhold-cea applies to --duckdb mode only")
    try:
        result = (
            duckdb_result(args.duckdb, withhold_cea=args.withhold_cea)
            if args.duckdb is not None
            else export_result(args.export)
        )
    except MissingInput as err:
        print(f"trend_class_counts: {err}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else format_text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
