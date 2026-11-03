"""Annual NDVI medians inside project areas from DEA Sentinel-2 ARD, via ``geoframe.dea``.

Grid: EPSG:3577 at 10 m, the project-fixed area CRS (AGENTS.md; P-091, P-240).
Window: August to October each year. NDVI uses the NBART reflectance that
``geoframe.dea.load_ard`` has already masked and scaled exactly once (P-012);
an annual median needs ``MIN_CLEAR_OBS`` clear observations per pixel.
Polygons are reprojected onto the raster grid, never the other way round.

``pooled_project_year`` is the per-project path ``run`` uses: the stage-1 chain runs once
per load unit (``load_units.group_load_units``) on the unit's bounding box, each unit's
annual median is masked to its parcels, and the valid pixel values of all units are pooled
before one median and mean, so a project-year is still one row. ``project_year`` loads the
whole project bounding box once and stays as the stage-1 reference.

Extent: a project's vegetation geometry is the union of its CEA polygons (``curated/cea.parquet``)
where one exists, and its project-area polygon otherwise; ``Project.extent`` and the ``extent``
column of every row record which (``cea`` or ``project_area``).
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, fields
from datetime import UTC, date, datetime

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import shapely
import xarray as xr
from geoframe import dea, expect_epsg
from odc.geo.geobox import GeoBox
from rasterio.features import geometry_mask
from shapely.geometry.base import BaseGeometry

from accu_tracker.boundaries import AREA_EPSG, STORAGE_EPSG
from accu_tracker.budget import LOAD_UNIT_BUFFER_M, YEARS, window
from accu_tracker.config import Paths
from accu_tracker.load_units import LoadUnit, explode_parcels, group_load_units

MIN_CLEAR_OBS = 3
GRID_EPSG = AREA_EPSG
RESOLUTION_M = 10
BANDS = ("nbart_red", "nbart_nir_1")
MAX_CLOUD_COVER = 60
STATES = ("Western Australia",)
FAMILIES = ("environmental plantings", "plantation forestry", "other vegetation")
EXTENT_PROJECT_AREA = "project_area"
EXTENT_CEA = "cea"

SearchFn = Callable[..., pystac.ItemCollection]
LoadFn = Callable[..., xr.Dataset]


@dataclass(frozen=True)
class Project:
    """A project and the geometry its pixels are masked to.

    ``geometry`` is the extent geometry (the CEA union or the project-area polygon, named by
    ``extent``) in ``geometry_crs``. ``area_ha`` stays the project-area hectares whichever
    extent is used.
    """

    project_id: str
    method_family: str | None
    registration_year: int | None
    area_ha: float
    geometry: BaseGeometry
    geometry_crs: int = STORAGE_EPSG
    extent: str = EXTENT_PROJECT_AREA


@dataclass(frozen=True)
class ZonalStats:
    ndvi_median: float | None
    ndvi_mean: float | None
    valid_fraction: float
    pixel_count: int
    valid_pixels: int


@dataclass(frozen=True)
class TrendRow:
    """One row of ``curated/vegetation_trend.parquet`` (matches ``load.VEGETATION_TREND_DDL``).

    ``extent`` names the geometry the pixels were masked to (``cea`` where the project has
    CEA polygons, else ``project_area``). ``load_units`` counts the raster loads behind the
    row, ``pixel_count`` the pixels inside the extent and ``valid_pixels`` those with an
    annual median, pooled over every load unit. ``observation_count`` counts distinct
    acquisition times over the loads.
    """

    project_id: str
    year: int
    extent: str
    load_units: int
    ndvi_median: float | None
    ndvi_mean: float | None
    valid_fraction: float
    pixel_count: int
    valid_pixels: int
    observation_count: int
    item_ids: str
    crs: str
    resolution_m: float
    window_start: date
    window_end: date
    run_at: datetime


def ndvi(ds: xr.Dataset) -> xr.DataArray:
    """NDVI from a dataset that ``geoframe.dea.load_ard`` has masked and scaled."""
    if ds.attrs.get("geoframe:scaled") != "true":
        raise ValueError("ndvi expects a dataset geoframe.dea.load_ard has masked and scaled")
    red = ds["nbart_red"]
    nir = ds["nbart_nir_1"]
    index = (nir - red) / (nir + red)
    index = index.where(np.isfinite(index))
    index.name = "ndvi"
    index.attrs = dict(ds.attrs)
    return index


def annual_median(index: xr.DataArray, *, min_clear_obs: int = MIN_CLEAR_OBS) -> xr.DataArray:
    """Per-pixel median over time; pixels with fewer than ``min_clear_obs`` clear values are NaN."""
    clear = index.notnull().sum("time")
    median = index.median("time", skipna=True).where(clear >= min_clear_obs)
    median.attrs = dict(index.attrs)
    median.attrs["accu_tracker:min_clear_obs"] = str(min_clear_obs)
    return median


def _inside_values(
    da: xr.DataArray, geometry: BaseGeometry, geometry_crs: int | str
) -> tuple[int, np.ndarray]:
    """Pixels of ``da`` inside ``geometry`` (centre rule) and the finite values among them."""
    gbox = da.odc.geobox
    if gbox is None:
        raise ValueError("array has no geobox; load it with geoframe.dea.load_ard")
    expect_epsg(gbox.crs.to_wkt(), GRID_EPSG)
    projected = gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(gbox.crs.to_wkt())
    inside = geometry_mask(
        [projected.iloc[0]], out_shape=gbox.shape.yx, transform=gbox.affine, invert=True
    )
    values = np.asarray(da.values, dtype="float64")
    if values.shape != inside.shape:
        raise ValueError(f"expected a 2-D array of shape {inside.shape}, got {values.shape}")
    selected = values[inside]
    return int(inside.sum()), selected[np.isfinite(selected)]


def _unit_pixel_count(geometry: BaseGeometry, crs_epsg: int) -> int:
    """Pixels of the 10 m EPSG:3577 grid inside ``geometry`` (centre rule), with no raster load."""
    gbox = GeoBox.from_bbox(geometry.bounds, crs=f"EPSG:{GRID_EPSG}", resolution=RESOLUTION_M)
    projected = gpd.GeoSeries([geometry], crs=crs_epsg).to_crs(epsg=GRID_EPSG)
    inside = geometry_mask(
        [projected.iloc[0]], out_shape=gbox.shape.yx, transform=gbox.affine, invert=True
    )
    return int(inside.sum())


def summarise(valid: np.ndarray, pixel_count: int) -> ZonalStats:
    """Median, mean and valid fraction of the finite values ``valid`` out of ``pixel_count``."""
    if pixel_count == 0:
        return ZonalStats(None, None, 0.0, 0, 0)
    if valid.size == 0:
        return ZonalStats(None, None, 0.0, pixel_count, 0)
    return ZonalStats(
        ndvi_median=float(np.median(valid)),
        ndvi_mean=float(valid.mean()),
        valid_fraction=float(valid.size / pixel_count),
        pixel_count=pixel_count,
        valid_pixels=int(valid.size),
    )


def zonal_stats(da: xr.DataArray, geometry: BaseGeometry, geometry_crs: int | str) -> ZonalStats:
    """Statistics of ``da`` inside ``geometry``, computed on the raster's own 3577 grid."""
    pixel_count, valid = _inside_values(da, geometry, geometry_crs)
    return summarise(valid, pixel_count)


def _cea_geometries(paths: Paths) -> dict[str, BaseGeometry]:
    """Union of each project's CEA polygons in feature order, empty without ``cea.parquet``.

    Read directly rather than through ``accu_tracker.cea``, which imports this module.
    """
    if not paths.cea_parquet.is_file():
        return {}
    frame = gpd.read_parquet(paths.cea_parquet, columns=["project_id", "feature_index", "geometry"])
    expect_epsg(frame.crs, STORAGE_EPSG)
    frame = frame.sort_values(["project_id", "feature_index"])
    return {
        str(project_id): shapely.union_all(list(group.geometry))
        for project_id, group in frame.groupby("project_id", sort=True)
    }


def load_subset(
    paths: Paths, *, states: Sequence[str] = STATES, families: Sequence[str] = FAMILIES
) -> list[Project]:
    """Projects in ``marts.fct_project_area`` for ``states`` and ``families``, with polygons.

    A project with CEA polygons gets their union as its geometry and extent ``cea``; the
    others get the project-area polygon from the boundaries GeoParquet and ``project_area``.
    """
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.execute(
            "select project_id, method_family, registration_year, area_ha_3577, boundary_as_of "
            "from marts.fct_project_area "
            "where list_contains(?, method_family) "
            "and list_has_any(string_split(states, ','), ?) "
            "order by project_id",
            [list(families), list(states)],
        ).fetchall()
    finally:
        con.close()
    if not rows:
        return []
    as_of = rows[0][4]
    frame = gpd.read_parquet(paths.boundaries_parquet(as_of.isoformat()))
    expect_epsg(frame.crs, STORAGE_EPSG)
    geometries = frame.set_index("project_id").geometry
    cea = _cea_geometries(paths)
    return [
        Project(
            project_id=project_id,
            method_family=family,
            registration_year=None if year is None else int(year),
            area_ha=float(area),
            geometry=cea[project_id] if project_id in cea else geometries.loc[project_id],
            extent=EXTENT_CEA if project_id in cea else EXTENT_PROJECT_AREA,
        )
        for project_id, family, year, area, _ in rows
    ]


def stratified_sample(
    projects: Sequence[Project], n: int, *, seed: int = 20261029
) -> list[Project]:
    """Round-robin over (method_family, registration_year) strata, each shuffled with ``seed``."""
    rng = random.Random(seed)
    strata: dict[tuple[str, int], list[Project]] = defaultdict(list)
    for project in projects:
        strata[(project.method_family or "", project.registration_year or 0)].append(project)
    queues = []
    for key in sorted(strata):
        members = sorted(strata[key], key=lambda p: p.project_id)
        rng.shuffle(members)
        queues.append(members)
    chosen: list[Project] = []
    while len(chosen) < n and any(queues):
        for queue in queues:
            if queue and len(chosen) < n:
                chosen.append(queue.pop())
    return sorted(chosen, key=lambda p: p.project_id)


def _lonlat_bbox(geometry: BaseGeometry, crs: int | str) -> tuple[float, float, float, float]:
    bounds = gpd.GeoSeries([geometry], crs=crs).to_crs(epsg=4326)
    minx, miny, maxx, maxy = (float(v) for v in bounds.total_bounds)
    return (minx, miny, maxx, maxy)


def _trend_row(
    project_id: str,
    year: int,
    stats: ZonalStats,
    *,
    load_units: int,
    observation_count: int,
    item_ids: str,
    crs: str,
    run_at: datetime,
    extent: str = EXTENT_PROJECT_AREA,
) -> TrendRow:
    start, end = window(year).split("/")
    return TrendRow(
        project_id=project_id,
        year=year,
        extent=extent,
        load_units=load_units,
        ndvi_median=stats.ndvi_median,
        ndvi_mean=stats.ndvi_mean,
        valid_fraction=stats.valid_fraction,
        pixel_count=stats.pixel_count,
        valid_pixels=stats.valid_pixels,
        observation_count=observation_count,
        item_ids=item_ids,
        crs=crs,
        resolution_m=float(RESOLUTION_M),
        window_start=date.fromisoformat(start),
        window_end=date.fromisoformat(end),
        run_at=run_at,
    )


def project_year(
    project: Project,
    year: int,
    *,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
    run_at: datetime | None = None,
) -> TrendRow:
    """Search, load, mask, NDVI, annual median and zonal statistics for one project-year.

    The stage-1 reference: one load of the whole project bounding box (``load_units`` 1).
    """
    stamp = run_at or datetime.now(UTC)
    bbox = _lonlat_bbox(project.geometry, project.geometry_crs)
    items = search(dea.SENTINEL2_COLLECTIONS, bbox, window(year), max_cloud_cover=MAX_CLOUD_COVER)
    if len(items) == 0:
        return _trend_row(
            project.project_id,
            year,
            summarise(np.empty(0), 0),
            load_units=1,
            observation_count=0,
            item_ids="",
            crs=f"EPSG:{GRID_EPSG}",
            run_at=stamp,
            extent=project.extent,
        )
    ds = load(items, list(BANDS), crs=f"EPSG:{GRID_EPSG}", resolution=RESOLUTION_M, bbox=bbox)
    stats = zonal_stats(annual_median(ndvi(ds)), project.geometry, project.geometry_crs)
    return _trend_row(
        project.project_id,
        year,
        stats,
        load_units=1,
        observation_count=int(ds.sizes["time"]),
        item_ids=str(ds.attrs.get("geoframe:item_ids", "")),
        crs=str(ds.attrs.get("geoframe:crs", f"EPSG:{GRID_EPSG}")),
        run_at=stamp,
        extent=project.extent,
    )


def project_load_units(project: Project, *, buffer_m: float = LOAD_UNIT_BUFFER_M) -> list[LoadUnit]:
    """The project's polygon parts grouped into load units (``load_units.group_load_units``)."""
    geometry = gpd.GeoSeries([project.geometry], crs=project.geometry_crs).to_crs(epsg=STORAGE_EPSG)
    frame = gpd.GeoDataFrame(
        {"project_id": [project.project_id]}, geometry=[geometry.iloc[0]], crs=STORAGE_EPSG
    )
    return group_load_units(explode_parcels(frame), buffer_m)


def pooled_project_year(
    project: Project,
    year: int,
    *,
    units: Sequence[LoadUnit] | None = None,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
    run_at: datetime | None = None,
) -> TrendRow:
    """The stage-1 chain once per load unit, with valid pixels pooled over the project.

    Each unit is searched and loaded on its own bounding box (lon/lat for STAC, the
    EPSG:3577 10 m grid for the load), and its annual median is masked to the unit's
    polygons (parts of the project's extent geometry, CEA or project area). The masked
    values of every unit are concatenated before the median and mean, so the median is
    over pixels, not over unit medians. A unit whose search returns no items adds its
    in-extent pixels (counted on its own 10 m grid, no load) to ``pixel_count`` and no
    valid values, so ``valid_fraction`` falls accordingly.
    ``units`` defaults to ``project_load_units(project)``.
    """
    stamp = run_at or datetime.now(UTC)
    chosen = list(project_load_units(project) if units is None else units)
    if not chosen:
        raise ValueError(f"{project.project_id}: no load units")
    for unit in chosen:
        if unit.project_id != project.project_id:
            raise ValueError(f"load unit of {unit.project_id} passed for {project.project_id}")
        expect_epsg(f"EPSG:{unit.crs_epsg}", GRID_EPSG)
    pixel_count = 0
    pooled: list[np.ndarray] = []
    times: set[np.datetime64] = set()
    item_ids: dict[str, None] = {}
    crs = f"EPSG:{GRID_EPSG}"
    for unit in chosen:
        bbox = _lonlat_bbox(unit.geometry, unit.crs_epsg)
        items = search(
            dea.SENTINEL2_COLLECTIONS, bbox, window(year), max_cloud_cover=MAX_CLOUD_COVER
        )
        if len(items) == 0:
            pixel_count += _unit_pixel_count(unit.geometry, unit.crs_epsg)
            continue
        ds = load(items, list(BANDS), crs=f"EPSG:{GRID_EPSG}", resolution=RESOLUTION_M, bbox=bbox)
        count, valid = _inside_values(annual_median(ndvi(ds)), unit.geometry, unit.crs_epsg)
        pixel_count += count
        pooled.append(valid)
        times.update(np.asarray(ds["time"].values))
        ids = str(ds.attrs.get("geoframe:item_ids", ""))
        item_ids.update(dict.fromkeys(i for i in ids.split(",") if i))
        crs = str(ds.attrs.get("geoframe:crs", crs))
    values = np.concatenate(pooled) if pooled else np.empty(0)
    return _trend_row(
        project.project_id,
        year,
        summarise(values, pixel_count),
        load_units=len(chosen),
        observation_count=len(times),
        item_ids=",".join(item_ids),
        crs=crs,
        run_at=stamp,
        extent=project.extent,
    )


TREND_COLUMNS = tuple(field.name for field in fields(TrendRow))
_DTYPES = {
    "load_units": "int64",
    "ndvi_median": "float64",
    "ndvi_mean": "float64",
    "valid_fraction": "float64",
    "pixel_count": "int64",
    "valid_pixels": "int64",
    "observation_count": "int64",
    "resolution_m": "float64",
}


def with_trend_defaults(frame: pd.DataFrame) -> pd.DataFrame:
    """``frame`` in the current results schema, filling the columns older files lack.

    Results written before pooling have no ``extent``, ``load_units`` or ``valid_pixels``.
    Their rows came from ``project_year``, one load of the whole project area, so the
    defaults are ``project_area``, 1 and ``round(valid_fraction * pixel_count)``, which is
    exact because ``valid_fraction`` was computed as valid pixels over ``pixel_count``.
    Window dates become ``datetime.date`` and ``run_at`` a UTC timestamp (naive values are
    read as UTC), so old and new rows concatenate into one parquet schema.
    ``load.load_vegetation_trend`` fills the same defaults in SQL.
    """
    out = frame.copy()
    if "extent" not in out.columns:
        out["extent"] = EXTENT_PROJECT_AREA
    if "load_units" not in out.columns:
        out["load_units"] = 1
    if "valid_pixels" not in out.columns:
        out["valid_pixels"] = (out["valid_fraction"] * out["pixel_count"]).round()
    for column in ("window_start", "window_end"):
        out[column] = pd.to_datetime(out[column]).dt.date
    out["run_at"] = pd.to_datetime(out["run_at"], utc=True)
    return out[list(TREND_COLUMNS)].astype(_DTYPES)


def run(
    paths: Paths,
    projects: Sequence[Project],
    years: Iterable[int] = YEARS,
    *,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
    buffer_m: float = LOAD_UNIT_BUFFER_M,
) -> int:
    """Append one pooled row per (project, year) to ``curated/vegetation_trend.parquet``.

    Each project is split into load units (``project_load_units``) and every pending year
    goes through ``pooled_project_year``. Re-running skips pairs already present at the
    project's ``extent``, so an interrupted run resumes; a file written before pooling is
    read with ``with_trend_defaults`` (no ``extent`` column reads as ``project_area``).
    A project's rows at any other extent are dropped before it is processed, so all its
    years are recomputed at the new extent (for example once its CEA polygons are
    curated); other projects' rows are kept. The file is rewritten after each project so
    progress survives a dropped connection.
    """
    out = paths.vegetation_trend
    table = with_trend_defaults(pd.read_parquet(out)) if out.exists() else None
    year_list = list(years)
    written = 0
    for project in projects:
        if table is not None:
            mine = table["project_id"] == project.project_id
            table = table[~(mine & (table["extent"] != project.extent))]
            mine = table["project_id"] == project.project_id
            done = set(table.loc[mine, "year"].astype(int))
        else:
            done = set()
        pending = [y for y in year_list if y not in done]
        if not pending:
            continue
        units = project_load_units(project, buffer_m=buffer_m)
        rows = [
            asdict(pooled_project_year(project, y, units=units, search=search, load=load))
            for y in pending
        ]
        new = with_trend_defaults(pd.DataFrame(rows))
        table = new if table is None else pd.concat([table, new], ignore_index=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        table.to_parquet(out, index=False)
        written += len(rows)
    return written
