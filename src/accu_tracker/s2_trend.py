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

Memory: a load unit whose estimated unchunked peak (``budget.plan_unit``) fits the
``budget.MemoryBudget`` loads exactly as before, with ``--threads`` as the odc-stac read
pool. A unit over the budget is loaded with dask ``chunks`` instead (no ``pool``, which
``load_ard`` refuses together with ``chunks``): the annual median is built lazily and the
parcel pixels are read out one row strip of chunks at a time, under a dask scheduler of
``threads`` workers. A unit that cannot fit even one block-sized chunk at one worker raises
``MemoryBudgetExceeded`` before anything is loaded.

A unit-year that cannot be searched, loaded or summarised does not stop the run. The
project-year keeps its row with ``status`` ``failed``, null statistics and ``failure`` naming
the first failing unit and its error class (``unit_id=error_class``, entries joined by
``;``). A normal ``run`` skips ok and failed project-years alike; ``retry_failed`` reruns the
failed ones and replaces their rows. ``run`` ends by printing the failure counts by class.

Extent: a project's vegetation geometry is the union of its CEA polygons (``curated/cea.parquet``)
where one exists, and its project-area polygon otherwise; ``Project.extent`` and the ``extent``
column of every row record which (``cea`` or ``project_area``). The offsets subject
(``load_offset_subset``) masks to the curated offset polygon and records extent ``offset_site``.
The V4 context ring (``load_offset_subset(extent=EXTENT_OFFSET_RING)``) is the offset polygon
buffered by ``RING_WIDTH_M`` in EPSG:3577 minus every offset polygon; its rows record extent
``offset_ring`` and live in their own file, ``curated/offset_ring_vegetation_trend.parquet``,
never in the site file. The share of each ring that is land, against the ABS ASGS 2021 WA
boundary, is a separate small file, ``curated/offset_ring_land_fraction.parquet`` (V4 joins it
on ``offset_id``; ring rows stay extent ``offset_ring``).

``gdal_network_counter`` and ``read_cog_block_size`` are what ``s2 run`` uses to print measured
bytes beside the estimate and the first item's block size; the GDAL statistics are read through
the C API because the osgeo bindings are not in environment.yml. The same counter stops the run
at ``Metering.cap_bytes`` (``CapReached``).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import inspect
import json
import math
import os
import random
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import dask
import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import rasterio
import shapely
import xarray as xr
from geoframe import dea, expect_epsg
from odc.geo import geom as odc_geom
from odc.geo.geobox import GeoBox
from rasterio.features import geometry_mask
from shapely.geometry.base import BaseGeometry

from accu_tracker import budget
from accu_tracker.abs_states import latest_snapshot, read_wa_boundary
from accu_tracker.boundaries import AREA_EPSG, STORAGE_EPSG
from accu_tracker.budget import (
    ASSUMED_OBS_PER_WINDOW,
    DEFAULT_BLOCK_PX,
    LOAD_UNIT_BUFFER_M,
    YEARS,
    window,
)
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
EXTENT_OFFSET_SITE = "offset_site"
EXTENT_OFFSET_RING = "offset_ring"
# Ring width in EPSG:3577 metres, approved by the owner on 2026-11-20 (story st-b15f).
RING_WIDTH_M = 500.0
# Segments per quarter circle. At 500 m a chord sags at most 500 * (1 - cos(pi/64)) = 0.60 m
# inside the true arc, under the 1 m tolerance, where the default 8 sags 2.4 m.
RING_QUAD_SEGS = 16
OFFSET_FUNDS = "Offset funds"
STATUS_OK = "ok"
STATUS_FAILED = "failed"
ERROR_NO_ITEMS = "no_items"
ERROR_NO_VALID_PIXELS = "no_valid_pixels"
LEGACY_FAILURE = f"legacy={ERROR_NO_VALID_PIXELS}"

SearchFn = Callable[..., pystac.ItemCollection]
LoadFn = Callable[..., xr.Dataset]


class MemoryBudgetExceeded(RuntimeError):
    """A load unit cannot fit the memory budget even as one block-sized chunk at one worker."""


class PoolUnsupported(ValueError):
    """``--threads`` above 1 was asked for but the load function takes no ``pool``."""


def require_pool(load: LoadFn) -> None:
    """Raise ``PoolUnsupported`` unless ``load`` accepts a ``pool`` keyword.

    A function with a ``pool`` parameter or a ``**kwargs`` parameter accepts it. A function
    whose signature cannot be read counts as unsupported.
    """
    try:
        parameters = inspect.signature(load).parameters
    except (ValueError, TypeError):
        parameters = None
    if parameters is not None and (
        "pool" in parameters
        or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values())
    ):
        return
    raise PoolUnsupported(
        "--threads above 1 needs geoframe load_ard with a pool parameter "
        "(geospatial-framework branch feature/load-ard-pool, commit 75070d3); "
        "the installed load function has none"
    )


# Bytes downloaded over the network so far in this process: cumulative and non-decreasing.
ByteCounter = Callable[[], int]
# Block shape (rows, columns) of an item's COG.
BlockSizeReader = Callable[[pystac.Item], tuple[int, int]]

NETWORK_STATS_OPTION = "CPL_VSIL_NETWORK_STATS_ENABLED"


def network_bytes(stats_json: str) -> int:
    """Bytes downloaded in GDAL network statistics JSON, summed over the top-level methods.

    The per-handler tables repeat the same requests, so only ``methods`` is summed.
    """
    if not stats_json.strip():
        return 0
    data = json.loads(stats_json)
    return sum(int(m.get("downloaded_bytes", 0)) for m in data.get("methods", {}).values())


def _loaded_libgdal() -> str:
    """Path of the libgdal that rasterio has loaded into this process."""
    maps = Path("/proc/self/maps")
    if maps.is_file():
        for line in maps.read_text().splitlines():
            parts = line.split(maxsplit=5)
            if len(parts) == 6 and Path(parts[5]).name.startswith("libgdal."):
                return parts[5]
    for name in ("libgdal.so", "libgdal.dylib"):
        candidate = Path(sys.prefix) / "lib" / name
        if candidate.is_file():
            return str(candidate)
    found = ctypes.util.find_library("gdal")
    if found:
        return found
    raise FileNotFoundError(
        "libgdal not found; the byte counter reads GDAL network statistics "
        "from the libgdal rasterio loads"
    )


def gdal_network_counter() -> ByteCounter:
    """A counter of bytes downloaded over the network by GDAL, read through the C API.

    The statistics come from the libgdal rasterio (and so odc-stac and
    ``geoframe.dea.load_ard``) reads through; only GDAL virtual-file network reads count
    (raster bytes), not the STAC search. Every read folds the statistics into the running
    total and resets GDAL's, so GDAL's per-file table never grows past one read interval;
    read the counter between loads, not while one is in flight.
    """
    lib = ctypes.CDLL(_loaded_libgdal())
    lib.CPLSetConfigOption.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    lib.CPLSetConfigOption.restype = None
    lib.VSINetworkStatsReset.argtypes = []
    lib.VSINetworkStatsReset.restype = None
    lib.VSINetworkStatsGetAsSerializedJSON.argtypes = [ctypes.c_void_p]
    lib.VSINetworkStatsGetAsSerializedJSON.restype = ctypes.c_void_p
    lib.VSIFree.argtypes = [ctypes.c_void_p]
    lib.VSIFree.restype = None
    lib.CPLSetConfigOption(NETWORK_STATS_OPTION.encode(), b"YES")
    lib.VSINetworkStatsReset()
    total = 0

    def downloaded() -> int:
        nonlocal total
        pointer = lib.VSINetworkStatsGetAsSerializedJSON(None)
        if pointer:
            try:
                text = ctypes.string_at(pointer).decode()
            finally:
                lib.VSIFree(pointer)
            total += network_bytes(text)
            lib.VSINetworkStatsReset()
        return total

    return downloaded


def read_cog_block_size(item: pystac.Item, band: str = BANDS[0]) -> tuple[int, int]:
    """Block shape (rows, columns) of an item's band COG.

    Reads the header only, unsigned like ``geoframe.dea.load_ard``. A band the item does not
    have raises ``KeyError``.
    """
    with (
        rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"),
        rasterio.open(item.assets[band].href) as src,
    ):
        rows, cols = src.block_shapes[0]
    return (int(rows), int(cols))


@dataclass(frozen=True)
class Project:
    """A project and the geometry its pixels are masked to.

    ``geometry`` is the extent geometry (the CEA union or the project-area polygon, named by
    ``extent``) in ``geometry_crs``. ``area_ha`` stays the project-area hectares whichever
    extent is used. For an offset site the geometry is the curated offset polygon and
    ``area_ha`` is the computed area in EPSG:3577. For an offset ring the geometry is the ring
    in EPSG:3577 (``geometry_crs`` 3577) and ``area_ha`` is its area in hectares.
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
    acquisition times over the loads. Offset rows go to ``curated/offset_vegetation_trend.parquet``
    with extent ``offset_site``; ring rows go to ``curated/offset_ring_vegetation_trend.parquet``
    with extent ``offset_ring``, their geometry in EPSG:3577.

    ``status`` is ``ok`` or ``failed``. A failed row has null statistics, zero counts and
    ``failure`` set to ``unit_id=error_class`` entries joined by ``;`` (the unit id is its
    parcel ids joined by ``+``); an ok row has a non-null ``ndvi_median`` and no ``failure``.
    """

    project_id: str
    year: int
    extent: str
    load_units: int
    ndvi_median: float | None
    ndvi_mean: float | None
    valid_fraction: float | None
    pixel_count: int
    valid_pixels: int
    observation_count: int
    item_ids: str
    crs: str
    resolution_m: float
    window_start: date
    window_end: date
    run_at: datetime
    status: str = STATUS_OK
    failure: str | None = None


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
    if index.chunks is not None:
        index = index.chunk({"time": -1})  # median needs the whole time axis in one chunk
    clear = index.notnull().sum("time")
    median = index.median("time", skipna=True).where(clear >= min_clear_obs)
    median.attrs = dict(index.attrs)
    median.attrs["accu_tracker:min_clear_obs"] = str(min_clear_obs)
    return median


def _inside_values(
    da: xr.DataArray, geometry: BaseGeometry, geometry_crs: int | str
) -> tuple[int, np.ndarray]:
    """Pixels of ``da`` inside ``geometry`` (centre rule) and the finite values among them.

    A numpy-backed ``da`` gives float64 values. A dask-backed one is computed one row strip
    of chunks at a time and gives float32 values (the NDVI is float32, so a later cast to
    float64 is exact); no more than one strip of ``da`` is in memory at once.
    """
    gbox = da.odc.geobox
    if gbox is None:
        raise ValueError("array has no geobox; load it with geoframe.dea.load_ard")
    expect_epsg(gbox.crs.to_wkt(), GRID_EPSG)
    projected = gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(gbox.crs.to_wkt())
    inside = geometry_mask(
        [projected.iloc[0]], out_shape=gbox.shape.yx, transform=gbox.affine, invert=True
    )
    if da.chunks is None:
        values = np.asarray(da.values, dtype="float64")
        if values.shape != inside.shape:
            raise ValueError(f"expected a 2-D array of shape {inside.shape}, got {values.shape}")
        selected = values[inside]
        return int(inside.sum()), selected[np.isfinite(selected)]
    if da.shape != inside.shape:
        raise ValueError(f"expected a 2-D array of shape {inside.shape}, got {da.shape}")
    strips: list[np.ndarray] = []
    start = 0
    for rows in da.chunks[da.dims.index("y")]:
        stop = start + rows
        strip = np.asarray(da.isel(y=slice(start, stop)).values)
        chosen = strip[inside[start:stop]]
        strips.append(chosen[np.isfinite(chosen)].astype("float32", copy=False))
        start = stop
    valid = np.concatenate(strips) if strips else np.empty(0, dtype="float32")
    return int(inside.sum()), valid


def summarise(valid: np.ndarray, pixel_count: int) -> ZonalStats:
    """Median, mean and valid fraction of the finite values ``valid`` out of ``pixel_count``."""
    valid = np.asarray(valid, dtype="float64")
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


def is_fund_only_type(offset_type: str | None) -> bool:
    """True when the cleaned offset type is the single token ``Offset funds``.

    Mirrors ``is_fund_only`` in ``stg_offset_rows``: tokens split on commas and trimmed.
    """
    if offset_type is None:
        return False
    return [token.strip() for token in offset_type.split(",")] == [OFFSET_FUNDS]


def _latest_offsets_geometry(paths: Paths) -> Path:
    folder = paths.offsets_curated / "geometry"
    files = sorted(folder.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(
            f"no curated offsets geometry under {folder}; run `accu-tracker curate offsets` first"
        )
    return files[-1]


def offset_ring_geometries(
    offsets: gpd.GeoSeries,
    offset_ids: Sequence[str],
    *,
    width_m: float = RING_WIDTH_M,
) -> gpd.GeoSeries:
    """The context ring of each id in ``offset_ids``, in EPSG:3577 (metres).

    ``offsets`` holds every offset polygon in the source CRS, EPSG:7844 (asserted), and is
    projected to the operation CRS EPSG:3577 (asserted), where ``width_m`` is in metres.
    EPSG:3577 is equal-area, not equidistant, so the width is nominal (``RING_QUAD_SEGS``
    keeps buffer arcs within 1 m of the true circle). The ring of an offset is its polygon
    buffered by ``width_m`` minus every offset polygon that touches that buffer: its own
    site and every other offset in ``offsets``, fund-only ones included, so a ring never
    covers any offset. A ring with no area left is an empty polygon. The result is indexed
    by ``offset_id`` in the order of ``offset_ids``.
    """
    if not math.isfinite(width_m) or width_m <= 0:
        raise ValueError(f"width_m must be finite and above 0, got {width_m}")
    expect_epsg(offsets.crs, STORAGE_EPSG)
    projected = offsets.to_crs(epsg=AREA_EPSG)
    expect_epsg(projected.crs, AREA_EPSG)
    polygons = projected.values
    tree = shapely.STRtree(polygons)
    rings: list[BaseGeometry] = []
    for offset_id in offset_ids:
        site = projected.loc[offset_id]
        outer = shapely.buffer(site, width_m, quad_segs=RING_QUAD_SEGS)
        hits = tree.query(outer, predicate="intersects")
        cover = shapely.union_all(polygons[hits])
        parts = [
            part
            for part in shapely.get_parts(shapely.difference(outer, cover))
            if part.geom_type == "Polygon" and not part.is_empty
        ]
        if not parts:
            rings.append(shapely.Polygon())
        elif len(parts) == 1:
            rings.append(parts[0])
        else:
            rings.append(shapely.MultiPolygon(parts))
    result = gpd.GeoSeries(
        rings, index=pd.Index(list(offset_ids), name="offset_id"), crs=f"EPSG:{AREA_EPSG}"
    )
    expect_epsg(result.crs, AREA_EPSG)
    return result


LAND_FRACTION_THRESHOLD = 0.9
RING_LAND_FRACTION_COLUMNS = (
    "offset_id",
    "ring_area_ha",
    "land_area_ha",
    "land_fraction",
    "site_land_fraction",
    "boundary_as_of",
    "source_crs",
    "operation_crs",
    "area_unit",
)


def land_fractions(areas: gpd.GeoSeries, boundary: gpd.GeoDataFrame) -> pd.Series:
    """Share of each polygon in ``areas`` that lies inside ``boundary``, as 0..1.

    ``areas`` must be in the operation CRS EPSG:3577 and ``boundary`` in the source CRS
    EPSG:7844 (both asserted); the boundary is projected to EPSG:3577 (asserted) and areas are
    planar square metres there. The boundary's polygon parts go into an STRtree and each area
    is intersected only with the parts the tree returns; the fraction is the area of the union
    of those intersections over the area's own area, clipped to 0..1. An empty polygon gives
    NaN. The result is a float Series named ``land_fraction`` indexed like ``areas``.
    """
    expect_epsg(areas.crs, AREA_EPSG)
    expect_epsg(boundary.crs, STORAGE_EPSG)
    projected = boundary.to_crs(epsg=AREA_EPSG)
    expect_epsg(projected.crs, AREA_EPSG)
    parts = shapely.get_parts(shapely.get_parts(projected.geometry.values))
    tree = shapely.STRtree(parts)
    fractions: list[float] = []
    for geometry in areas.values:
        if geometry is None or geometry.is_empty or geometry.area == 0:
            fractions.append(math.nan)
            continue
        hits = tree.query(geometry, predicate="intersects")
        if len(hits) == 0:
            fractions.append(0.0)
            continue
        land = shapely.union_all(shapely.intersection(parts[hits], geometry))
        fractions.append(min(1.0, max(0.0, float(land.area / geometry.area))))
    return pd.Series(fractions, index=areas.index, name="land_fraction", dtype="float64")


def ring_land_fraction_table(paths: Paths, *, ring_width_m: float = RING_WIDTH_M) -> pd.DataFrame:
    """Land fraction of each V4 context ring, one row per ring offset sorted by ``offset_id``.

    Source CRS EPSG:7844 (offset polygons and the boundary), operation CRS EPSG:3577, areas in
    ha, fractions 0..1. The boundary is the newest ``raw/abs-states`` snapshot (ABS ASGS 2021
    generalised states layer), cut to the WA state polygon only, so a ring that crosses into NT
    or SA counts the other state as not land. ``land_fraction`` is the ring's share inside the
    boundary; ``site_land_fraction`` is the same for the offset polygon itself, which is land,
    so a value well under 1 means the generalised boundary sits inland of the true coast.
    Columns are ``RING_LAND_FRACTION_COLUMNS``. Raises ``FileNotFoundError`` when no boundary
    snapshot exists.
    """
    latest = latest_snapshot(paths)
    if latest is None:
        raise FileNotFoundError(
            f"no ABS states boundary snapshot under {paths.abs_states_dir}; "
            "run `accu-tracker ingest abs-states --yes` first"
        )
    as_of, snapshot_file = latest
    boundary = read_wa_boundary(snapshot_file)
    ring_projects = sorted(
        load_offset_subset(paths, extent=EXTENT_OFFSET_RING, ring_width_m=ring_width_m),
        key=lambda p: p.project_id,
    )
    ids = [p.project_id for p in ring_projects]
    index = pd.Index(ids, name="offset_id")
    rings = gpd.GeoSeries([p.geometry for p in ring_projects], index=index, crs=f"EPSG:{AREA_EPSG}")
    wanted = set(ids)
    site_projects = [p for p in load_offset_subset(paths) if p.project_id in wanted]
    site_by_id = {p.project_id: p.geometry for p in site_projects}
    sites = gpd.GeoSeries(
        [site_by_id[offset_id] for offset_id in ids], index=index, crs=f"EPSG:{STORAGE_EPSG}"
    ).to_crs(epsg=AREA_EPSG)
    expect_epsg(sites.crs, AREA_EPSG)
    ring_area_ha = rings.area / 10_000
    ring_fraction = land_fractions(rings, boundary)
    table = pd.DataFrame(
        {
            "offset_id": [str(i) for i in ids],
            "ring_area_ha": ring_area_ha.to_numpy(),
            "land_area_ha": (ring_fraction * ring_area_ha).to_numpy(),
            "land_fraction": ring_fraction.to_numpy(),
            "site_land_fraction": land_fractions(sites, boundary).to_numpy(),
            "boundary_as_of": as_of,
            "source_crs": f"EPSG:{STORAGE_EPSG}",
            "operation_crs": f"EPSG:{AREA_EPSG}",
            "area_unit": "ha",
        },
        columns=list(RING_LAND_FRACTION_COLUMNS),
    )
    return table.sort_values("offset_id").reset_index(drop=True)


def write_ring_land_fractions(paths: Paths, table: pd.DataFrame) -> None:
    """Write ``table`` to ``curated/offset_ring_land_fraction.parquet`` (atomic replace)."""
    _write_results(table, paths.offset_ring_land_fraction)


def read_ring_land_fractions(paths: Paths) -> pd.DataFrame:
    """Read ``curated/offset_ring_land_fraction.parquet``; ``FileNotFoundError`` if absent."""
    path = paths.offset_ring_land_fraction
    if not path.exists():
        raise FileNotFoundError(
            f"no ring land fractions at {path}; run `accu-tracker s2 ring-land-fraction`"
        )
    return pd.read_parquet(path)


WATER_NDVI_CUTOFF = 0.0
WATER_YEAR_SHARE = 0.5
WATER_FLAG_COLUMNS = (
    "offset_id",
    "land_fraction",
    "fitted_years",
    "low_years",
    "low_share",
    "median_ndvi",
)


def water_dominated_rings(
    paths: Paths,
    *,
    threshold: float = LAND_FRACTION_THRESHOLD,
    cutoff: float = WATER_NDVI_CUTOFF,
    share: float = WATER_YEAR_SHARE,
) -> pd.DataFrame:
    """Offset context rings at or above the land-fraction threshold that read as water by NDVI.

    Reads two local files only: ``curated/offset_ring_vegetation_trend.parquet`` and
    ``curated/offset_ring_land_fraction.parquet``. It writes no file and does not open DuckDB.
    A missing ring results file raises ``FileNotFoundError`` naming the file and
    ``accu-tracker s2 run --subject offsets --ring``; a missing land-fraction file raises it
    through ``read_ring_land_fractions``.

    A ring's fitted years are its ring-extent rows with status ``ok`` (all rows when the file
    has no ``status`` column) and a non-null ``ndvi_median``. Per ring, ``fitted_years`` counts
    them, ``low_years`` counts those with ``ndvi_median`` strictly below ``cutoff``,
    ``low_share`` is ``low_years / fitted_years`` and ``median_ndvi`` is the median of the
    yearly ``ndvi_median`` values. The result joins to the land-fraction table on ``offset_id``
    (inner, so a ring missing from either file is never listed) and keeps rings with
    ``land_fraction >= threshold`` (rings under it are already in the land-fraction list) and
    ``low_share >= share``.

    Columns are ``WATER_FLAG_COLUMNS``, sorted by ``offset_id`` as a string with a fresh index;
    ``offset_id`` is ``str``, the two year counts are ``int64`` and the rest ``float64``. NDVI is
    unitless and ``land_fraction`` is 0..1. The source CRS (EPSG:7844) and operation CRS
    (EPSG:3577) are fixed by the project and stated by the CLI, not stored per row.
    """
    ring_path = paths.offset_ring_vegetation_trend
    if not ring_path.exists():
        raise FileNotFoundError(
            f"no ring results at {ring_path}; run `accu-tracker s2 run --subject offsets --ring`"
        )
    land = read_ring_land_fractions(paths)
    results = pd.read_parquet(ring_path)
    keep = (results["extent"] == EXTENT_OFFSET_RING) & results["ndvi_median"].notna()
    if "status" in results.columns:
        keep &= results["status"] == STATUS_OK
    fitted = results.loc[keep, ["project_id", "ndvi_median"]].copy()
    fitted["offset_id"] = fitted["project_id"].astype(str)
    fitted["low"] = fitted["ndvi_median"] < cutoff
    per_ring = fitted.groupby("offset_id").agg(
        fitted_years=("ndvi_median", "size"),
        low_years=("low", "sum"),
        median_ndvi=("ndvi_median", "median"),
    )
    per_ring["low_share"] = per_ring["low_years"] / per_ring["fitted_years"]
    land_table = land[["offset_id", "land_fraction"]].copy()
    land_table["offset_id"] = land_table["offset_id"].astype(str)
    joined = per_ring.reset_index().merge(land_table, on="offset_id", how="inner")
    flagged = joined[(joined["land_fraction"] >= threshold) & (joined["low_share"] >= share)]
    out = flagged.loc[:, list(WATER_FLAG_COLUMNS)].sort_values("offset_id").reset_index(drop=True)
    return out.astype(
        {
            "offset_id": str,
            "land_fraction": "float64",
            "fitted_years": "int64",
            "low_years": "int64",
            "low_share": "float64",
            "median_ndvi": "float64",
        }
    )


def load_offset_subset(
    paths: Paths,
    *,
    extent: str = EXTENT_OFFSET_SITE,
    ring_width_m: float = RING_WIDTH_M,
) -> list[Project]:
    """Current offsets in ``marts.dim_offset`` that are not fund-only and have a polygon.

    ``extent`` is ``offset_site`` (default) or ``offset_ring``; any other value raises
    ``ValueError`` before a file is read. The latest curated offsets geometry file is found
    first, before any DuckDB access, so a warehouse without curated offsets raises
    ``FileNotFoundError``. The file is read in EPSG:7844 (asserted) and must hold one row per
    ``offset_id``, otherwise ``ValueError`` names it. The current rows of ``marts.dim_offset``
    (``is_current``) are read in ``offset_id`` order and a fund-only type
    (``is_fund_only_type``) or an offset with no geometry row is left out. Each record has
    ``project_id`` the offset id, ``method_family`` the cleaned offset type and
    ``registration_year`` the year of ``decision_date`` (None for the 2100-01-01
    placeholder).

    For ``offset_site`` the record has ``area_ha`` the computed area in EPSG:3577, the offset
    polygon as ``geometry`` in EPSG:7844 and extent ``offset_site``. For ``offset_ring`` the
    selection and order are the same, but ``geometry`` is the ring from
    ``offset_ring_geometries`` (``ring_width_m`` metres, built against every polygon in the
    geometry file) in EPSG:3577, ``area_ha`` is the ring area in hectares and the extent is
    ``offset_ring``; an offset whose ring is empty is left out.
    """
    if extent not in (EXTENT_OFFSET_SITE, EXTENT_OFFSET_RING):
        raise ValueError(
            f"extent must be {EXTENT_OFFSET_SITE!r} or {EXTENT_OFFSET_RING!r}, got {extent!r}"
        )
    path = _latest_offsets_geometry(paths)
    frame = gpd.read_parquet(path, columns=["offset_id", "computed_area_ha", "geometry"])
    expect_epsg(frame.crs, STORAGE_EPSG)
    if frame["offset_id"].duplicated().any():
        raise ValueError(f"offset_id is not unique in {path}")
    frame = frame.set_index("offset_id")
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.execute(
            "select offset_id, offset_type, year(decision_date) "
            "from marts.dim_offset where is_current order by offset_id"
        ).fetchall()
    finally:
        con.close()
    selected = [
        (offset_id, offset_type, year)
        for offset_id, offset_type, year in rows
        if not is_fund_only_type(offset_type) and offset_id in frame.index
    ]
    if extent == EXTENT_OFFSET_SITE:
        return [
            Project(
                project_id=offset_id,
                method_family=offset_type,
                registration_year=None if year is None else int(year),
                area_ha=float(frame.at[offset_id, "computed_area_ha"]),
                geometry=frame.at[offset_id, "geometry"],
                geometry_crs=STORAGE_EPSG,
                extent=EXTENT_OFFSET_SITE,
            )
            for offset_id, offset_type, year in selected
        ]
    rings = offset_ring_geometries(
        frame.geometry, [offset_id for offset_id, _, _ in selected], width_m=ring_width_m
    )
    return [
        Project(
            project_id=offset_id,
            method_family=offset_type,
            registration_year=None if year is None else int(year),
            area_ha=float(rings.at[offset_id].area / 10_000),
            geometry=rings.at[offset_id],
            geometry_crs=AREA_EPSG,
            extent=EXTENT_OFFSET_RING,
        )
        for offset_id, offset_type, year in selected
        if not rings.at[offset_id].is_empty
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


def grid_bounds(geometry: BaseGeometry, crs: int | str) -> tuple[float, float, float, float]:
    """EPSG:3577 bounds (minx, miny, maxx, maxy, metres) of the grid ``load_ard`` builds.

    ``load_ard`` takes the geometry's lon/lat bbox and odc-stac reprojects that box to the
    grid CRS, so in WA the grid is larger than the bounds of the geometry reprojected
    directly (1.07 to 1.42 times the pixels on the fixture projects). Memory plans and
    estimates size the grid that is loaded, so they use this and not ``LoadUnit.bbox``.
    """
    lonlat = _lonlat_bbox(geometry, crs)
    box = odc_geom.box(*lonlat, "epsg:4326")
    gbox = GeoBox.from_geopolygon(box, resolution=RESOLUTION_M, crs=f"EPSG:{GRID_EPSG}")
    minx, miny, maxx, maxy = gbox.boundingbox
    return (float(minx), float(miny), float(maxx), float(maxy))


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


@contextmanager
def _dask_scope(workers: int) -> Iterator[None]:
    """Run dask computations on ``workers`` threads: synchronous at 1, else a bounded pool.

    The pool is shut down and the dask configuration restored on exit.
    """
    if workers == 1:
        with dask.config.set(scheduler="synchronous"):
            yield
        return
    with (
        ThreadPoolExecutor(workers) as executor,
        dask.config.set(scheduler="threads", pool=executor),
    ):
        yield


def _plan_load(
    items: pystac.ItemCollection,
    bbox: tuple[float, float, float, float],
    threads: int,
    memory: budget.MemoryBudget,
) -> budget.UnitMemoryPlan:
    """The memory plan for loading ``items`` on ``bbox`` (EPSG:3577 metres, ``grid_bounds``).

    The observation count is the number of distinct days among the searched items, at
    least one. Raises ``MemoryBudgetExceeded`` (message: the plan) for a refused unit, so
    callers raise before any load.
    """
    observations = max(1, budget.count_observations(item.datetime for item in items))
    plan = budget.plan_unit(bbox, observations=observations, threads=threads, memory=memory)
    if plan.refused:
        raise MemoryBudgetExceeded(plan.describe())
    return plan


def _load_masked(
    items: pystac.ItemCollection,
    plan: budget.UnitMemoryPlan,
    load: LoadFn,
    *,
    bbox: tuple[float, float, float, float],
    geometry: BaseGeometry,
    geometry_crs: int | str,
    pool: int,
) -> tuple[xr.Dataset, int, np.ndarray]:
    """Load, take the annual median and read the pixel values inside ``geometry``.

    A chunked plan passes ``chunks`` (and no ``pool``) and computes under
    ``_dask_scope(plan.workers)``. Otherwise the load is the plain one: ``pool`` only when
    it is above 1.
    """
    options: dict[str, Any] = {}
    if plan.chunked:
        options["chunks"] = {"x": plan.chunk_edge_px, "y": plan.chunk_edge_px}
    elif pool > 1:
        options["pool"] = pool
    scope = _dask_scope(plan.workers or 1) if plan.chunked else nullcontext()
    with scope:
        ds = load(
            items,
            list(BANDS),
            crs=f"EPSG:{GRID_EPSG}",
            resolution=RESOLUTION_M,
            bbox=bbox,
            **options,
        )
        count, valid = _inside_values(annual_median(ndvi(ds)), geometry, geometry_crs)
    return ds, count, valid


def project_year(
    project: Project,
    year: int,
    *,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
    run_at: datetime | None = None,
    threads: int = 1,
    memory: budget.MemoryBudget = budget.DEFAULT_MEMORY,
) -> TrendRow:
    """Search, load, mask, NDVI, annual median and zonal statistics for one project-year.

    The stage-1 reference: one load of the whole project bounding box (``load_units`` 1).
    The memory rule is the one ``pooled_project_year`` applies to a unit, with the project's
    EPSG:3577 bounding box as the unit: it loads unchunked (and without ``pool``, as before)
    when the estimated peak fits ``memory``, with ``chunks`` and ``threads`` dask workers
    when it does not, and raises ``MemoryBudgetExceeded`` before loading when not even one
    block-sized chunk fits.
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
    plan = _plan_load(items, grid_bounds(project.geometry, project.geometry_crs), threads, memory)
    ds, pixel_count, valid = _load_masked(
        items,
        plan,
        load,
        bbox=bbox,
        geometry=project.geometry,
        geometry_crs=project.geometry_crs,
        pool=1,
    )
    return _trend_row(
        project.project_id,
        year,
        summarise(valid, pixel_count),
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


@dataclass(frozen=True)
class _UnitResult:
    pixel_count: int
    valid: np.ndarray
    times: set[np.datetime64]
    item_ids: list[str]
    crs: str


def _load_unit(
    unit: LoadUnit,
    year: int,
    search: SearchFn,
    load: LoadFn,
    threads: int = 1,
    memory: budget.MemoryBudget = budget.DEFAULT_MEMORY,
) -> _UnitResult | None:
    """Search, load and mask one load unit; ``None`` when the search finds no items.

    A unit whose estimated unchunked peak fits ``memory`` loads as before: ``threads``
    above 1 is passed to ``load`` as ``pool``, at 1 ``load`` gets no ``pool`` and no
    ``chunks``. A larger unit loads with ``chunks`` and no ``pool``, and ``threads`` is the
    dask worker count. ``MemoryBudgetExceeded`` is raised, before ``load`` is called, for a
    unit that cannot fit one block-sized chunk at one worker.
    """
    bbox = _lonlat_bbox(unit.geometry, unit.crs_epsg)
    items = search(dea.SENTINEL2_COLLECTIONS, bbox, window(year), max_cloud_cover=MAX_CLOUD_COVER)
    if len(items) == 0:
        return None
    plan = _plan_load(items, grid_bounds(unit.geometry, unit.crs_epsg), threads, memory)
    ds, count, valid = _load_masked(
        items,
        plan,
        load,
        bbox=bbox,
        geometry=unit.geometry,
        geometry_crs=unit.crs_epsg,
        pool=threads,
    )
    ids = str(ds.attrs.get("geoframe:item_ids", ""))
    return _UnitResult(
        pixel_count=count,
        valid=valid,
        times=set(np.asarray(ds["time"].values)),
        item_ids=[i for i in ids.split(",") if i],
        crs=str(ds.attrs.get("geoframe:crs", "")),
    )


def _unit_id(unit: LoadUnit) -> str:
    return "+".join(unit.parcel_ids)


def failure_classes(failure: str | None) -> list[str]:
    """The error classes in a ``failure`` string (``unit_id=error_class`` entries, ``;`` apart)."""
    if not failure:
        return []
    return [entry.rsplit("=", 1)[1] for entry in failure.split(";") if entry]


def _failed_row(
    project: Project, year: int, units: Sequence[LoadUnit], failure: str, run_at: datetime
) -> TrendRow:
    row = _trend_row(
        project.project_id,
        year,
        ZonalStats(None, None, 0.0, 0, 0),
        load_units=len(units),
        observation_count=0,
        item_ids="",
        crs=f"EPSG:{GRID_EPSG}",
        run_at=run_at,
        extent=project.extent,
    )
    return replace(row, valid_fraction=None, status=STATUS_FAILED, failure=failure)


def pooled_project_year(
    project: Project,
    year: int,
    *,
    units: Sequence[LoadUnit] | None = None,
    search: SearchFn = dea.search,
    load: LoadFn = dea.load_ard,
    run_at: datetime | None = None,
    threads: int = 1,
    memory: budget.MemoryBudget = budget.DEFAULT_MEMORY,
) -> TrendRow:
    """The stage-1 chain once per load unit, with valid pixels pooled over the project.

    Each unit is searched and loaded on its own bounding box (lon/lat for STAC, the
    EPSG:3577 10 m grid for the load), and its annual median is masked to the unit's
    polygons (parts of the project's extent geometry, CEA or project area). The masked
    values of every unit are concatenated before the median and mean, so the median is
    over pixels, not over unit medians. ``units`` defaults to ``project_load_units(project)``.

    A project-year with a failing unit comes back as a row with ``status`` ``failed`` instead
    of raising. A unit fails with class ``no_items`` when its search returns nothing (it is
    then not loaded), and otherwise with the class name of the exception its search, load,
    NDVI or masking raised. The first failing unit ends the project-year, so later units are
    not loaded; ``failure`` names that unit. If every unit
    succeeds but no pixel is valid (all masked, or no pixel centre inside the extent) the row
    fails with class ``no_valid_pixels`` for every unit, because an ok row must have a
    non-null ``ndvi_median``; ``run(retry_failed=True)`` reruns these too. Invalid arguments
    (no units, a unit of another project, a CRS other than EPSG:3577) still raise
    ``ValueError``, as does ``threads`` below 1.

    Memory: each unit is planned with ``budget.plan_unit`` from its EPSG:3577 bounding box,
    the number of distinct days among its searched items and ``memory``. A unit whose
    unchunked peak fits is loaded as before: ``threads`` above 1 is passed to ``load`` as
    ``pool`` (read threads per load) and at 1 ``load`` is called without ``pool``. A unit
    over the budget is loaded with ``chunks`` (a square edge from the plan), never with
    ``pool``, and ``threads`` is then the dask worker count (the plan may use fewer to stay
    inside the budget). A unit that cannot fit one ``memory.block_px`` chunk at one worker
    fails with class ``MemoryBudgetExceeded`` before ``load`` is called, like any other
    failing unit, so its project-year is a failed row.
    """
    if threads < 1:
        raise ValueError(f"threads must be at least 1, got {threads}")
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
        try:
            result = _load_unit(unit, year, search, load, threads, memory)
        except Exception as exc:
            return _failed_row(
                project, year, chosen, f"{_unit_id(unit)}={type(exc).__name__}", stamp
            )
        if result is None:
            failure = f"{_unit_id(unit)}={ERROR_NO_ITEMS}"
            return _failed_row(project, year, chosen, failure, stamp)
        pixel_count += result.pixel_count
        pooled.append(result.valid)
        times.update(result.times)
        item_ids.update(dict.fromkeys(result.item_ids))
        crs = result.crs or crs
    values = np.concatenate(pooled)
    if values.size == 0:
        failure = ";".join(f"{_unit_id(unit)}={ERROR_NO_VALID_PIXELS}" for unit in chosen)
        return _failed_row(project, year, chosen, failure, stamp)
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
    Results written before failures were recorded have no ``status`` or ``failure``. A row
    with a median is a finished one (``ok``, null failure); a row with a null median was an
    old no-items or no-valid-pixel year, so it reads as ``failed`` with failure
    ``legacy=no_valid_pixels``, which keeps it out of the mart and lets ``--retry-failed``
    rerun it. A failed row's null
    ``valid_fraction`` is NaN in the float column.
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
        out["valid_pixels"] = (out["valid_fraction"] * out["pixel_count"]).round().fillna(0)
    legacy_failed = out["ndvi_median"].isna()
    if "status" not in out.columns:
        out["status"] = pd.Series(
            np.where(legacy_failed, STATUS_FAILED, STATUS_OK), index=out.index, dtype=object
        )
        if "failure" not in out.columns:
            out["failure"] = pd.Series(
                [LEGACY_FAILURE if failed else None for failed in legacy_failed],
                index=out.index,
                dtype=object,
            )
    if "failure" not in out.columns:
        out["failure"] = pd.Series([None] * len(out), index=out.index, dtype=object)
    for column in ("window_start", "window_end"):
        out[column] = pd.to_datetime(out[column]).dt.date
    out["run_at"] = pd.to_datetime(out["run_at"], utc=True)
    return out[list(TREND_COLUMNS)].astype(_DTYPES)


@dataclass(frozen=True)
class Metering:
    """What ``run`` needs to print measured bytes beside the estimate.

    ``counter`` reads cumulative downloaded bytes and ``block_size`` reads an item's COG
    block shape. ``block_px`` and ``observations`` are the values the estimate used
    (``--block-size`` and ``--observations``), so estimated and measured compare like with
    like. ``report`` is the CSV written under ``<data root>/reports/``. ``cap_bytes`` stops
    ``run`` once it has measured that many bytes (see ``CapReached``); ``None`` means no cap.
    """

    counter: ByteCounter
    block_size: BlockSizeReader
    report: Path
    block_px: int = DEFAULT_BLOCK_PX
    observations: int = ASSUMED_OBS_PER_WINDOW
    cap_bytes: int | None = None


class CapReached(Exception):
    """``run`` stopped because the bytes it measured reached ``Metering.cap_bytes``.

    Raised after the finished rows are on disk and the byte report is closed. ``measured_bytes``
    counts from the start of that ``run``, ``not_started`` the project-years it left pending and
    ``written`` the rows it wrote, failed ones included.
    """

    def __init__(self, measured_bytes: int, cap_bytes: int, not_started: int, written: int) -> None:
        super().__init__(
            f"measured {measured_bytes} bytes reached the cap of {cap_bytes} bytes; "
            f"{not_started} project-years not started"
        )
        self.measured_bytes = measured_bytes
        self.cap_bytes = cap_bytes
        self.not_started = not_started
        self.written = written


class _ByteReport:
    """Per-project measured bytes, the one-off block-size probe and the CSV for one ``run``."""

    def __init__(self, metering: Metering, search: SearchFn) -> None:
        self.metering = metering
        self._search = search
        self._block_size_reported = False
        self._run_start = metering.counter()
        self.rows: list[budget.MeasuredBytes] = []

    def search(self, *args: Any, **kwargs: Any) -> pystac.ItemCollection:
        """The wrapped search; the first non-empty result also gets its block size probed."""
        items = self._search(*args, **kwargs)
        if not self._block_size_reported and items.items:
            self._block_size_reported = True
            try:
                shape = self.metering.block_size(items.items[0])
                line = budget.block_size_line(self.metering.block_px, shape)
            except Exception as exc:  # the probe never fails a unit-year
                reason = f"{type(exc).__name__}: {exc}"
                line = budget.block_size_line(self.metering.block_px, None, reason)
            print(line, flush=True)
        return items

    def start(self) -> int:
        return self.metering.counter()

    def measured(self) -> int:
        """Bytes downloaded since this run started."""
        return self.metering.counter() - self._run_start

    def finish(self, project: Project, units: Sequence[LoadUnit], years: int, start: int) -> None:
        estimated = budget.project_bytes(
            units,
            block_px=self.metering.block_px,
            years=years,
            observations=self.metering.observations,
        ).get(project.project_id, 0)
        row = budget.MeasuredBytes(
            project.project_id, years, estimated, self.metering.counter() - start
        )
        self.rows.append(row)
        print(row.line(), flush=True)
        budget.write_measured_csv(self.rows, self.metering.report)

    def close(self) -> None:
        if not self._block_size_reported:
            line = budget.block_size_line(self.metering.block_px, None, "no search returned items")
            print(line, flush=True)
        print(budget.measured_total_line(self.rows), flush=True)
        budget.write_measured_csv(self.rows, self.metering.report)
        print(f"measured bytes report: {self.metering.report}", flush=True)


def _failure_summary(rows: Sequence[TrendRow]) -> str:
    """``failed project-years: N (cls=count, ...)`` over ``rows``, classes sorted by name."""
    counts: dict[str, int] = defaultdict(int)
    failed = 0
    for row in rows:
        if row.status != STATUS_FAILED:
            continue
        failed += 1
        for error_class in set(failure_classes(row.failure)):
            counts[error_class] += 1
    if not failed:
        return "failed project-years: 0"
    detail = ", ".join(f"{name}={counts[name]}" for name in sorted(counts))
    return f"failed project-years: {failed} ({detail})"


def _temp_path(out: Path) -> Path:
    """Fixed sibling of the results file, so the rename stays on one filesystem and a temp
    left by a kill is overwritten by the next write."""
    return out.with_name(out.name + ".tmp")


def _write_results(table: pd.DataFrame, out: Path) -> None:
    """Write the results file through a temp sibling and ``os.replace``, so a kill mid-write
    leaves the previous file whole."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = _temp_path(out)
    try:
        table.to_parquet(tmp, index=False)
        os.replace(tmp, out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _pending_years(
    table: pd.DataFrame | None, project: Project, years: Sequence[int], *, retry_failed: bool
) -> list[int]:
    """The years of ``years`` that ``run`` would load for ``project`` given the rows in ``table``.

    Rows at another extent do not count as done. With ``retry_failed`` only failed rows are
    pending, and a project with rows at another extent has nothing pending.
    """
    if table is None:
        return [] if retry_failed else list(years)
    mine = table[table["project_id"] == project.project_id]
    current = mine[mine["extent"] == project.extent]
    if retry_failed:
        if len(current) < len(mine):
            return []
        failed_years = set(current.loc[current["status"] == STATUS_FAILED, "year"])
        return [y for y in years if y in failed_years]
    done = set(current["year"].astype(int))
    return [y for y in years if y not in done]


def _check_ring_file(paths: Paths, projects: Sequence[Project], out: Path) -> None:
    """Refuse a run that would mix ring and other rows, before anything is read or searched.

    Ring projects go only to ``paths.offset_ring_vegetation_trend`` and that file takes only
    ring projects, because ``run`` drops a project's rows at any other extent.
    """
    ring_file = paths.offset_ring_vegetation_trend
    if any(p.extent == EXTENT_OFFSET_RING for p in projects) and out != ring_file:
        raise ValueError(f"offset_ring projects must be written to {ring_file}, not {out}")
    if out == ring_file and any(p.extent != EXTENT_OFFSET_RING for p in projects):
        raise ValueError(f"{ring_file} takes only offset_ring projects")


def run(
    paths: Paths,
    projects: Sequence[Project],
    years: Iterable[int] = YEARS,
    *,
    search: SearchFn = dea.search,
    load: LoadFn | None = None,
    buffer_m: float = LOAD_UNIT_BUFFER_M,
    retry_failed: bool = False,
    metering: Metering | None = None,
    threads: int = 1,
    memory: budget.MemoryBudget = budget.DEFAULT_MEMORY,
    out: Path | None = None,
) -> int:
    """Write one pooled row per (project, year) to ``out``, default ``paths.vegetation_trend``.

    Each project is split into load units (``project_load_units``) and every pending year
    goes through ``pooled_project_year``. A failed unit does not stop the run: its
    project-year is written with ``status`` ``failed`` and the next one starts.
    A normal run skips every requested pair that already has a row, ok or failed, so an
    interrupted run resumes and a failure is not retried (and not re-downloaded) by
    accident. With ``retry_failed=True`` the pending pairs are instead the requested years
    whose existing row is failed (including ``no_valid_pixels`` rows); their rows are
    replaced by the rerun, and years with no row or an ok row are left alone.
    A file written before pooling or before failures were recorded is read with
    ``with_trend_defaults`` (no ``extent`` column reads as ``project_area``, no ``status``
    as ``ok``). A project's rows at any other extent are dropped before it is processed,
    whatever their status, so all its years are recomputed at the new extent (for example
    once its CEA polygons are curated); other projects' rows are kept. With
    ``retry_failed=True`` a project that has rows at another extent is skipped and its rows
    are left untouched: a retry never drops or recomputes rows, so run without
    ``retry_failed`` first to move the project to the new extent. ``out`` is the results
    file; the offsets subject passes ``paths.offset_vegetation_trend``, so an offsets run
    never reads or writes the ACCU file. Projects with extent ``offset_ring`` must go to
    ``paths.offset_ring_vegetation_trend`` and that file takes only them, otherwise
    ``ValueError`` is raised before any read or search. The file is
    rewritten after each project so progress survives a dropped connection. The rewrite goes
    through a temp sibling file and an atomic rename, so a kill mid-write leaves the
    previous file whole.

    Returns the number of rows written, failed ones included, and prints one line,
    ``failed project-years: N (cls=count, ...)``, counting the rows written in this call by
    error class (``failed project-years: 0`` when none failed).

    With ``metering``, each project that had pending years also gets one line, ``<id>: N
    years, estimated X, measured Y, ratio R``, then a ``total`` line, the block size of the
    first item found compared with ``metering.block_px`` (a failed read is reported, never
    raised), and the CSV path; the CSV is rewritten after each project, and a run with
    nothing pending leaves a header-only one. The estimate covers only the project's
    pending years, so a resumed or retried project compares like with like; projects with
    nothing pending get no row. The block-size probe's header read counts toward the first
    project on purpose: the load that follows reuses GDAL's cached header, so those are
    bytes the load would read anyway. Without ``metering`` nothing extra is printed.

    With ``metering.cap_bytes``, the counter is read before each project-year, and once the
    bytes measured since this call started reach the cap no further project-year starts. The
    rows already finished are written, those of a partly finished project included, that
    project gets its byte report row for the years it finished (a project with no finished
    year gets none and its rows are left alone), the report is closed, and ``CapReached`` is
    raised. A rerun skips the finished rows and counts from zero again. The check runs
    between project-years, so one in flight finishes and a run can overshoot by up to one
    project-year; it counts GDAL raster bytes only, not STAC searches. A cap first reached by
    the last pending project-year stops nothing, so ``run`` returns as usual. Without
    ``metering`` or ``cap_bytes`` there is no cap.

    ``load`` defaults to ``geoframe.dea.load_ard``, looked up at call time. ``threads`` sets
    the read threads per load and is passed to ``load`` as ``pool``; it leaves the cap, the
    bytes report and the results unchanged. ``memory`` is the memory budget
    (``budget.MemoryBudget``): load units over it are loaded with dask ``chunks`` and no
    ``pool``, where ``threads`` is the dask worker count, and a unit that cannot fit one
    block-sized chunk becomes a failed project-year with class ``MemoryBudgetExceeded``
    (see ``pooled_project_year``). The default 1 calls ``load`` without ``pool``.
    With ``threads`` above 1, ``run`` raises ``PoolUnsupported`` before any search when
    ``load`` has no ``pool`` parameter (``ValueError`` for ``threads`` below 1).
    """
    if threads < 1:
        raise ValueError(f"threads must be at least 1, got {threads}")
    load_fn = load if load is not None else dea.load_ard
    if threads > 1:
        require_pool(load_fn)
    if out is None:
        out = paths.vegetation_trend
    _check_ring_file(paths, projects, out)
    table = with_trend_defaults(pd.read_parquet(out)) if out.exists() else None
    year_list = list(years)
    written: list[TrendRow] = []
    report = _ByteReport(metering, search) if metering is not None else None
    pooled_search = report.search if report is not None else search
    cap = metering.cap_bytes if metering is not None else None
    not_started = 0
    for index, project in enumerate(projects):
        if table is not None:
            mine = table["project_id"] == project.project_id
            stale = mine & (table["extent"] != project.extent)
            if retry_failed and stale.any():
                # Retrying only reruns failed rows; recomputing at a new extent is a
                # normal run's job, so leave this project's rows exactly as they are.
                continue
            table = table[~stale]
        pending = _pending_years(table, project, year_list, retry_failed=retry_failed)
        if not pending:
            continue
        units = project_load_units(project, buffer_m=buffer_m)
        start = report.start() if report is not None else 0
        rows: list[TrendRow] = []
        for y in pending:
            if report is not None and cap is not None and report.measured() >= cap:
                not_started = len(pending) - len(rows)
                break
            rows.append(
                pooled_project_year(
                    project,
                    y,
                    units=units,
                    search=pooled_search,
                    load=load_fn,
                    threads=threads,
                    memory=memory,
                )
            )
        if rows:
            new = with_trend_defaults(pd.DataFrame([asdict(row) for row in rows]))
            if table is not None:
                finished = [row.year for row in rows]
                replaced = (table["project_id"] == project.project_id) & table["year"].isin(
                    finished
                )
                table = table[~replaced]
            table = new if table is None else pd.concat([table, new], ignore_index=True)
            _write_results(table, out)
            written.extend(rows)
            if report is not None:
                report.finish(project, units, len(rows), start)
        if not_started:
            not_started += sum(
                len(_pending_years(table, later, year_list, retry_failed=retry_failed))
                for later in projects[index + 1 :]
            )
            break
    print(_failure_summary(written))
    if report is not None:
        report.close()
        if cap is not None and not_started:
            raise CapReached(report.measured(), cap, not_started, len(written))
    return len(written)
