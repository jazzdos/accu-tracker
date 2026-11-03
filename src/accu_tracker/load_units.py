"""Group boundary parcels into Sentinel-2 load units.

Source CRS is EPSG:7844 (GDA2020 geographic, degrees). Operation CRS is EPSG:3577
(GDA94 / Australian Albers). All bounding boxes and areas computed here are in
EPSG:3577 and the units are metres.

The curated boundaries keep one row per project (``project_id`` is unique), with a
Polygon or MultiPolygon geometry, and the source has no parcel identifier. A parcel
here is one polygon part of a project row. ``explode_parcels`` synthesises
``parcel_id = f"{project_id}:{part_index:04d}"``, where ``part_index`` is the
zero-based position of the part within the project geometry in explode order. The id
is stable only while the source part order is stable within a snapshot and may differ
across snapshots. A stable cadastral parcel id would need a new source column.

A load unit is a set of parcels of one project whose buffered extents overlap
(transitively), so one raster load can serve every parcel in the unit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import shapely
from geoframe.crs import expect_epsg
from shapely.geometry.base import BaseGeometry

from accu_tracker.boundaries import AREA_EPSG, STORAGE_EPSG


@dataclass(frozen=True)
class LoadUnit:
    """A group of overlapping parcels of one project.

    ``geometry`` is the union of the unit's parcels in EPSG:3577. ``bbox`` is
    (minx, miny, maxx, maxy) of that unbuffered union in EPSG:3577 metres.
    """

    project_id: str
    parcel_ids: tuple[str, ...]
    geometry: BaseGeometry
    bbox: tuple[float, float, float, float]
    crs_epsg: int = AREA_EPSG
    units: str = "metre"


def _check_geometry(gdf: gpd.GeoDataFrame) -> None:
    geom = gdf.geometry
    if bool(geom.isna().any()) or bool(geom.is_empty.any()):
        raise ValueError("null or empty geometry in input")


_MULTI_TYPES = ("MultiPolygon", "MultiLineString", "MultiPoint", "GeometryCollection")


def _check_project_ids(gdf: gpd.GeoDataFrame, project_col: str) -> None:
    if bool(gdf[project_col].isna().any()):
        raise ValueError(f"null values in {project_col!r}")


def explode_parcels(
    boundaries: gpd.GeoDataFrame, *, project_col: str = "project_id"
) -> gpd.GeoDataFrame:
    """Explode project rows into one row per polygon part.

    Input must be in EPSG:7844 with no null or empty geometry. Returns columns
    ``project_id``, ``parcel_id`` and ``geometry`` in EPSG:7844, sorted by
    ``parcel_id``. Part order within a project follows the explode order of its
    geometry, and ``parcel_id`` is ``<project_id>:<part_index:04d>``.

    Only Polygon parts are parcels. Geometry repair (``make_valid``) can return a
    GeometryCollection that holds zero-area LineString or Point parts next to the
    polygons. Those parts are dropped silently, and ``part_index`` is numbered after
    the drop so ids stay dense. A project row with no Polygon part at all raises
    ``ValueError``, as does a null ``project_col`` value.
    """
    if project_col not in boundaries.columns:
        raise ValueError(f"missing column {project_col!r}")
    _check_project_ids(boundaries, project_col)
    expect_epsg(boundaries.crs, STORAGE_EPSG)
    _check_geometry(boundaries)
    parts = boundaries[[project_col, boundaries.geometry.name]].explode(
        index_parts=False, ignore_index=True
    )
    while parts.geometry.geom_type.isin(_MULTI_TYPES).any():
        parts = parts.explode(index_parts=False, ignore_index=True)
    parts = parts[parts.geometry.geom_type == "Polygon"].reset_index(drop=True)
    lost = set(boundaries[project_col].astype(str)) - set(parts[project_col].astype(str))
    if lost:
        raise ValueError(f"projects with no polygon part: {sorted(lost)}")
    parts = parts.rename(columns={project_col: "project_id"})
    parts["part_index"] = parts.groupby("project_id", sort=False).cumcount()
    parts["parcel_id"] = (
        parts["project_id"].astype(str) + ":" + parts["part_index"].map("{:04d}".format)
    )
    out = gpd.GeoDataFrame(
        {
            "project_id": parts["project_id"].astype(str).to_numpy(),
            "parcel_id": parts["parcel_id"].to_numpy(),
        },
        geometry=parts.geometry.to_numpy(),
        crs=boundaries.crs,
    )
    return out.sort_values("parcel_id", ignore_index=True)


def _find(parent: list[int], i: int) -> int:
    root = i
    while parent[root] != root:
        root = parent[root]
    while parent[i] != root:
        parent[i], i = root, parent[i]
    return root


def _components(geoms: np.ndarray, buffer_m: float) -> list[list[int]]:
    bounds = shapely.bounds(geoms)
    boxes = shapely.box(
        bounds[:, 0] - buffer_m,
        bounds[:, 1] - buffer_m,
        bounds[:, 2] + buffer_m,
        bounds[:, 3] + buffer_m,
    )
    tree = shapely.STRtree(boxes)
    left, right = tree.query(boxes, predicate="intersects")
    parent = list(range(len(geoms)))
    for a, b in zip(left.tolist(), right.tolist(), strict=True):
        ra, rb = _find(parent, a), _find(parent, b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[int, list[int]] = {}
    for i in range(len(geoms)):
        groups.setdefault(_find(parent, i), []).append(i)
    return list(groups.values())


def group_load_units(
    parcels: gpd.GeoDataFrame,
    buffer_m: float,
    *,
    project_col: str = "project_id",
    parcel_col: str = "parcel_id",
) -> list[LoadUnit]:
    """Group parcels into load units per project.

    Overlap semantics: each parcel's EPSG:3577 bounding box is expanded by
    ``buffer_m`` metres on every side. Two parcels of the same project overlap when
    their expanded boxes share any point as closed rectangles, so boxes that only
    touch along an edge or at a corner do count as overlapping. Merging is transitive
    within a project only, and units never span projects. The buffer is used only for
    grouping and is not added to ``bbox``.

    Input must be in EPSG:7844 (checked) and is projected to EPSG:3577 (checked).
    Parcel ids must be unique, and geometries must not be null or empty. Parcel ids
    are sorted inside a unit and units are sorted by (project_id, first parcel id),
    so the output does not depend on input row order.
    """
    for col in (project_col, parcel_col):
        if col not in parcels.columns:
            raise ValueError(f"missing column {col!r}")
    _check_project_ids(parcels, project_col)
    if not math.isfinite(buffer_m) or buffer_m < 0:
        raise ValueError(f"buffer_m must be finite and >= 0, got {buffer_m!r}")
    if not parcels[parcel_col].is_unique:
        raise ValueError(f"{parcel_col} values must be unique")
    _check_geometry(parcels)
    expect_epsg(parcels.crs, STORAGE_EPSG)
    projected = parcels.to_crs(epsg=AREA_EPSG)
    expect_epsg(projected.crs, AREA_EPSG)

    units: list[LoadUnit] = []
    for project_id, group in projected.groupby(project_col, sort=True):
        geoms = group.geometry.to_numpy()
        pids = group[parcel_col].astype(str).to_numpy()
        for members in _components(geoms, buffer_m):
            union = shapely.union_all(geoms[members])
            minx, miny, maxx, maxy = (float(v) for v in shapely.bounds(union))
            units.append(
                LoadUnit(
                    project_id=str(project_id),
                    parcel_ids=tuple(sorted(str(pids[i]) for i in members)),
                    geometry=union,
                    bbox=(minx, miny, maxx, maxy),
                )
            )
    units.sort(key=lambda u: (u.project_id, u.parcel_ids[0]))
    return units
