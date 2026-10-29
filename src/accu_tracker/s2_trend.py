"""Annual NDVI medians inside project areas from DEA Sentinel-2 ARD, via ``geoframe.dea``.

Grid: EPSG:3577 at 10 m, the project-fixed area CRS (AGENTS.md; P-091, P-240).
Window: August to October each year. NDVI uses the NBART reflectance that
``geoframe.dea.load_ard`` has already masked and scaled exactly once (P-012);
an annual median needs ``MIN_CLEAR_OBS`` clear observations per pixel.
Polygons are reprojected onto the raster grid, never the other way round.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import xarray as xr
from geoframe import dea, expect_epsg
from rasterio.features import geometry_mask
from shapely.geometry.base import BaseGeometry

from accu_tracker.boundaries import AREA_EPSG, STORAGE_EPSG
from accu_tracker.budget import YEARS, window
from accu_tracker.config import Paths

MIN_CLEAR_OBS = 3
GRID_EPSG = AREA_EPSG
RESOLUTION_M = 10
BANDS = ("nbart_red", "nbart_nir_1")
MAX_CLOUD_COVER = 60
STATES = ("Western Australia",)
FAMILIES = ("environmental plantings", "plantation forestry", "other vegetation")

SearchFn = Callable[..., pystac.ItemCollection]
LoadFn = Callable[..., xr.Dataset]


@dataclass(frozen=True)
class Project:
    project_id: str
    method_family: str | None
    registration_year: int | None
    area_ha: float
    geometry: BaseGeometry
    geometry_crs: int = STORAGE_EPSG


@dataclass(frozen=True)
class ZonalStats:
    ndvi_median: float | None
    ndvi_mean: float | None
    valid_fraction: float
    pixel_count: int


@dataclass(frozen=True)
class TrendRow:
    """One row of ``curated/vegetation_trend.parquet`` (matches ``load.VEGETATION_TREND_DDL``)."""

    project_id: str
    year: int
    ndvi_median: float | None
    ndvi_mean: float | None
    valid_fraction: float
    pixel_count: int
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


def zonal_stats(da: xr.DataArray, geometry: BaseGeometry, geometry_crs: int | str) -> ZonalStats:
    """Statistics of ``da`` inside ``geometry``, computed on the raster's own 3577 grid."""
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
    pixel_count = int(inside.sum())
    if pixel_count == 0:
        return ZonalStats(None, None, 0.0, 0)
    selected = values[inside]
    valid = selected[np.isfinite(selected)]
    if valid.size == 0:
        return ZonalStats(None, None, 0.0, pixel_count)
    return ZonalStats(
        ndvi_median=float(np.median(valid)),
        ndvi_mean=float(valid.mean()),
        valid_fraction=float(valid.size / pixel_count),
        pixel_count=pixel_count,
    )


def load_subset(
    paths: Paths, *, states: Sequence[str] = STATES, families: Sequence[str] = FAMILIES
) -> list[Project]:
    """Projects in ``marts.fct_project_area`` for ``states`` and ``families``, with polygons."""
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
    return [
        Project(
            project_id=project_id,
            method_family=family,
            registration_year=None if year is None else int(year),
            area_ha=float(area),
            geometry=geometries.loc[project_id],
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


def _lonlat_bbox(project: Project) -> tuple[float, float, float, float]:
    bounds = gpd.GeoSeries([project.geometry], crs=project.geometry_crs).to_crs(epsg=4326)
    minx, miny, maxx, maxy = (float(v) for v in bounds.total_bounds)
    return (minx, miny, maxx, maxy)


def project_year(
    project: Project,
    year: int,
    *,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
    run_at: datetime | None = None,
) -> TrendRow:
    """Search, load, mask, NDVI, annual median and zonal statistics for one project-year."""
    start, end = window(year).split("/")
    stamp = run_at or datetime.now(UTC)
    bbox = _lonlat_bbox(project)
    items = search(dea.SENTINEL2_COLLECTIONS, bbox, window(year), max_cloud_cover=MAX_CLOUD_COVER)
    base: dict[str, Any] = {
        "project_id": project.project_id,
        "year": year,
        "item_ids": "",
        "crs": f"EPSG:{GRID_EPSG}",
        "resolution_m": float(RESOLUTION_M),
        "window_start": date.fromisoformat(start),
        "window_end": date.fromisoformat(end),
        "run_at": stamp,
    }
    if len(items) == 0:
        return TrendRow(
            ndvi_median=None,
            ndvi_mean=None,
            valid_fraction=0.0,
            pixel_count=0,
            observation_count=0,
            **base,
        )
    ds = load(items, list(BANDS), crs=f"EPSG:{GRID_EPSG}", resolution=RESOLUTION_M, bbox=bbox)
    stats = zonal_stats(annual_median(ndvi(ds)), project.geometry, project.geometry_crs)
    base["item_ids"] = str(ds.attrs.get("geoframe:item_ids", ""))
    base["crs"] = str(ds.attrs.get("geoframe:crs", base["crs"]))
    return TrendRow(
        ndvi_median=stats.ndvi_median,
        ndvi_mean=stats.ndvi_mean,
        valid_fraction=stats.valid_fraction,
        pixel_count=stats.pixel_count,
        observation_count=int(ds.sizes["time"]),
        **base,
    )


_DTYPES = {
    "ndvi_median": "float64",
    "ndvi_mean": "float64",
    "valid_fraction": "float64",
    "pixel_count": "int64",
    "observation_count": "int64",
    "resolution_m": "float64",
}


def run(
    paths: Paths,
    projects: Sequence[Project],
    years: Iterable[int] = YEARS,
    *,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
) -> int:
    """Append one row per (project, year) to ``curated/vegetation_trend.parquet``.

    Re-running skips pairs already present, so an interrupted run resumes. The
    file is rewritten after each project so progress survives a dropped connection.
    """
    out = paths.vegetation_trend
    frames: list[pd.DataFrame] = []
    done: set[tuple[str, int]] = set()
    if out.exists():
        existing = pd.read_parquet(out)
        frames.append(existing)
        done = set(zip(existing["project_id"], existing["year"].astype(int), strict=True))
    year_list = list(years)
    written = 0
    for project in projects:
        pending = [y for y in year_list if (project.project_id, y) not in done]
        if not pending:
            continue
        rows = [asdict(project_year(project, y, search=search, load=load)) for y in pending]
        frames.append(pd.DataFrame(rows).astype(_DTYPES))
        out.parent.mkdir(parents=True, exist_ok=True)
        pd.concat(frames, ignore_index=True).to_parquet(out, index=False)
        written += len(rows)
    return written
