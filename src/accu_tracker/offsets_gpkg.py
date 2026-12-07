"""Write the WA offsets as one local GeoPackage for a desktop GIS; nothing is exported or uploaded.

``offsets-<as_of>.gpkg`` goes under ``<data root>/reports/offsets/`` by default and holds three
layers. ``offsets`` has one MultiPolygon feature per current offset (EPSG:7844, the source CRS)
with the register attributes, the area figures and the Sentinel-2 NDVI trend summary from the
dbt marts; an offset with no curated geometry keeps a null geometry. ``offset_accu_overlap`` is
``marts.fct_offset_accu_overlap`` as a table without geometry. ``about`` is a key and value
table that records the source row from ``data/SOURCES.md`` (licence and ``redistribute_public``
verbatim), the source and area CRS, area units, the NDVI window and years, the trend method
(Theil-Sen slope, Mann-Kendall test) with its alpha and minimum fitted years, the snapshot date
and the write time.

The file is local only. It is never written under ``reports/export/``, which the upload reads,
and the export writes its own offsets files from the marts, never from this file. The curated
geometry and the warehouse must come from the same snapshot; otherwise nothing is written. The
write goes through a hidden temp file in the target folder and ``os.replace``, so a failed run
leaves no partial file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import geopandas
import pandas
import pyogrio
import shapely
from geoframe.crs import expect_epsg

from accu_tracker import sources
from accu_tracker.boundaries import AREA_EPSG
from accu_tracker.budget import WINDOW, YEARS
from accu_tracker.config import Paths
from accu_tracker.offsets import OFFSETS_CRS, OFFSETS_EPSG, OFFSETS_SOURCE

DBT_HINT = "run `accu-tracker dbt build` first"
TREND_ALPHA = 0.1
"""Mann-Kendall two-sided p below which a fitted trend is rising or falling.

Mirrors dbt var ``offset_trend_alpha``.
"""
TREND_MIN_YEARS = 4
"""Fitted years below which an offset is not tested; mirrors dbt var ``offset_trend_min_years``."""
MIN_OBSERVATIONS = 3
"""Observation times (distinct acquisition times in a year's window) a year needs.

Mirrors dbt var ``min_observations``.
"""
SMALL_SITE_MIN_PIXELS = 50
"""Pixel count below which a site is small; mirrors dbt var ``offset_min_pixels``."""

OFFSET_COLUMNS = (
    "offset_id",
    "project_number",
    "project_name",
    "proponent",
    "statutory_part",
    "offset_type",
    "condition_status",
    "decision_date",
    "stated_area_ha",
    "computed_area_ha",
    "polygon_count",
    "offset_bioregions",
    "slope_per_year",
    "trend_class",
    "n_years",
    "mean_before",
    "mean_after",
    "pixel_count",
    "is_small_site",
    "no_trend_reason",
)

OFFSETS_QUERY = """
select o.offset_id, o.project_number, o.project_name, o.proponent, v.statutory_part,
       o.offset_type, o.condition_status, o.decision_date, o.stated_area_ha,
       a.computed_area_ha, a.polygon_count, v.offset_bioregions, v.slope_per_year,
       v.trend_class, v.n_years, v.mean_before, v.mean_after, v.pixel_count, v.is_small_site,
       v.no_trend_reason
from marts.dim_offset o
join marts.fct_offset_vegetation_summary v using (offset_id)
left join marts.fct_offset_area a on a.offset_id = o.offset_id and a.as_of = cast(? as date)
where o.is_current
order by try_cast(o.offset_id as bigint), o.offset_id
"""
OVERLAP_QUERY = "select * from marts.fct_offset_accu_overlap order by offset_id, project_id"


@dataclass(frozen=True)
class OffsetsGpkg:
    path: Path
    as_of: str
    offsets: int
    overlaps: int

    def summary(self) -> str:
        return (
            f"offsets gpkg {self.as_of}: {self.offsets} offsets, {self.overlaps} overlap rows "
            f"-> {self.path}"
        )


def default_path(paths: Paths, as_of: str) -> Path:
    return paths.reports / "offsets" / f"offsets-{as_of}.gpkg"


def _latest_geometry(paths: Paths) -> Path:
    folder = paths.offsets_curated / "geometry"
    files = sorted(folder.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(
            f"no curated offsets geometry under {folder}; run `accu-tracker curate offsets` first"
        )
    return files[-1]


def _source_row(sources_md: Path) -> sources.SourceRow:
    for row in sources.read_rows(sources_md):
        if row.source == OFFSETS_SOURCE:
            return row
    raise ValueError(f"no row for {OFFSETS_SOURCE!r} in {sources_md}")


def _query_marts(paths: Paths, as_of: str) -> tuple[pandas.DataFrame, pandas.DataFrame]:
    if not paths.duckdb.is_file():
        raise FileNotFoundError(f"no DuckDB file at {paths.duckdb}; {DBT_HINT}")
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        try:
            latest = con.execute("select max(as_of) from marts.fct_offset_area").fetchone()
            warehouse_as_of = str(latest[0]) if latest and latest[0] is not None else None
            if warehouse_as_of != as_of:
                raise ValueError(
                    f"the warehouse ({warehouse_as_of}) and the curated geometry ({as_of}) are "
                    "from different snapshots; rerun `accu-tracker curate offsets`, "
                    "`accu-tracker load` and `accu-tracker dbt build`"
                )
            offsets = con.execute(OFFSETS_QUERY, [as_of]).df()
            overlaps = con.execute(OVERLAP_QUERY).df()
        except duckdb.CatalogException as exc:
            raise ValueError(f"warehouse is missing a table ({exc}); {DBT_HINT}") from exc
    finally:
        con.close()
    return offsets, overlaps


def _multipolygon(geometry: shapely.Geometry | None) -> shapely.Geometry | None:
    if geometry is not None and geometry.geom_type == "Polygon":
        return shapely.MultiPolygon([geometry])
    return geometry


def _offsets_layer(
    offsets: pandas.DataFrame, geometry_path: Path, as_of: str
) -> geopandas.GeoDataFrame:
    curated = geopandas.read_parquet(geometry_path, columns=["offset_id", "geometry"])
    expect_epsg(curated.crs, OFFSETS_EPSG)
    merged = offsets.merge(
        pandas.DataFrame(curated), on="offset_id", how="left", validate="one_to_one"
    )
    merged["decision_date"] = pandas.to_datetime(merged["decision_date"])
    merged["as_of"] = as_of
    merged["geometry"] = [_multipolygon(geometry) for geometry in merged["geometry"]]
    layer = geopandas.GeoDataFrame(
        merged[[*OFFSET_COLUMNS, "as_of", "geometry"]], geometry="geometry", crs=OFFSETS_CRS
    )
    expect_epsg(layer.crs, OFFSETS_EPSG)
    return layer


def _window_text() -> str:
    """The NDVI window as words, for example ``1 August to 31 October``."""
    start, end = (datetime.strptime(f"2001-{part}", "%Y-%m-%d") for part in WINDOW)
    return f"{start.day} {start:%B} to {end.day} {end:%B}"


def _about_table(row: sources.SourceRow, as_of: str, now: datetime | None) -> pandas.DataFrame:
    stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    entries = [
        ("source_name", row.source),
        ("source_url", row.url),
        ("licence", row.licence),
        ("redistribute_public", row.redistribute_public),
        ("source_crs", OFFSETS_CRS),
        ("area_crs", f"EPSG:{AREA_EPSG}"),
        ("area_units", "hectares"),
        ("ndvi_window", _window_text()),
        ("ndvi_years", f"{min(YEARS)} to {max(YEARS)}"),
        ("slope_method", "Theil-Sen: median of pairwise slopes of annual median NDVI"),
        (
            "trend_test",
            "Mann-Kendall, two-sided: exact p from the null distribution for 4 to 10 fitted "
            "years without ties, tie-corrected normal approximation otherwise",
        ),
        (
            "trend_class_rule",
            f"rising or falling when Mann-Kendall p is below alpha {TREND_ALPHA:.2f} and the "
            f"Theil-Sen slope is above or below 0, with at least {TREND_MIN_YEARS} fitted years; "
            f"no_clear_trend when p is {TREND_ALPHA:.2f} or above; not_tested with fewer than "
            f"{TREND_MIN_YEARS} fitted years or no measurement",
        ),
        ("trend_alpha", f"{TREND_ALPHA:.2f}"),
        ("trend_min_fitted_years", str(TREND_MIN_YEARS)),
        ("min_clear_observations_per_year", str(MIN_OBSERVATIONS)),
        ("small_site_min_pixels", str(SMALL_SITE_MIN_PIXELS)),
        ("as_of", as_of),
        ("written_at", stamp),
    ]
    return pandas.DataFrame(entries, columns=["key", "value"])


def write_offsets_gpkg(
    paths: Paths,
    sources_md: Path,
    *,
    out: Path | None = None,
    now: datetime | None = None,
) -> OffsetsGpkg:
    """Write the offsets GeoPackage and return what was written."""
    geometry_path = _latest_geometry(paths)
    as_of = geometry_path.stem
    target = out if out is not None else default_path(paths, as_of)
    if target.resolve().is_relative_to(paths.export_dir.resolve()):
        raise ValueError(
            f"the offsets file must not be written under reports/export ({target}), "
            "which the upload reads"
        )
    row = _source_row(sources_md)
    offsets, overlaps = _query_marts(paths, as_of)
    layer = _offsets_layer(offsets, geometry_path, as_of)
    about = _about_table(row, as_of, now)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.stem}.tmp.gpkg")
    tmp.unlink(missing_ok=True)
    try:
        layer.to_file(tmp, layer="offsets", driver="GPKG", engine="pyogrio")
        pyogrio.write_dataframe(
            overlaps, tmp, layer="offset_accu_overlap", driver="GPKG", append=True
        )
        pyogrio.write_dataframe(about, tmp, layer="about", driver="GPKG", append=True)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return OffsetsGpkg(path=target, as_of=as_of, offsets=len(layer), overlaps=len(overlaps))
