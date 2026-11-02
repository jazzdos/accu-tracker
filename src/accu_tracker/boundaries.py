"""Curate the project-areas shapefile into GeoParquet with an EPSG:3577 area.

Storage CRS is the source CRS, EPSG:7844 (GDA2020 geographic; P-001, P-008).
Areas are measured in EPSG:3577 (GDA94 / Australian Albers), the equal-area
CRS DEA's grids use, so vector areas and the raster stage share one CRS
(P-091, P-240). Both are asserted with ``geoframe.crs.expect_epsg``, the
project-fixed CRS pair the practices file asks for.

Parcel identifier finding: the layer carries no per-part parcel or lot identifier.
PROJ_ID is unique (one feature per project) and GlobalID is one GUID per feature, so
neither identifies a polygon part. Downstream code therefore synthesises a part id; see
``PARCEL_ID_FINDING``.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
from geoframe.crs import GDA2020_GEOGRAPHIC, check_measurement_crs, expect_epsg

STORAGE_EPSG = GDA2020_GEOGRAPHIC
AREA_EPSG = 3577
LAYER = "ACCU_ProjectAreas"
FIELDS = {
    "PROJ_ID": "project_id",
    "PROPONENT": "proponent",
    "PROJ_NAME": "project_name",
    "METHODOLOG": "method",
    "METHODOL_1": "method_type",
    "Project_De": "project_description",
    "Date_Proje": "date_registered",
    "Project_lo": "project_location",
    "postcode": "postcode",
    "Permanence": "permanence_period",
    "STATUS": "status",
    "AREA_HA": "area_ha",
    "GlobalID": "global_id",
    "Shape_Leng": "shape_length_deg",
    "Shape_Area": "shape_area_deg2",
}
PARCEL_ID_FINDING = (
    "Layer ACCU_ProjectAreas has 15 fields: PROJ_ID, PROPONENT, PROJ_NAME, METHODOLOG, "
    "METHODOL_1, Project_De, Date_Proje, Project_lo, postcode, Permanence, STATUS, "
    "AREA_HA, GlobalID, Shape_Leng and Shape_Area (shapefile names, as in FIELDS). "
    "None is a per-part parcel or lot identifier. PROJ_ID is unique (one feature per "
    "project) and GlobalID is one GUID per feature, so neither identifies a part. "
    "Established 2026-11-02 from FIELDS, the read_boundaries schema check and the "
    "fixtures, without downloading the source. Downstream code therefore synthesises "
    "'<project_id>:<part_index:04d>', where part_index is the zero-based position of the "
    "polygon part within the project's geometry in source part order. That id is stable "
    "only within one boundaries snapshot, so it cannot key per-parcel history or caching "
    "across months."
)


def read_boundaries(zip_path: Path) -> gpd.GeoDataFrame:
    """Read the shapefile inside ``zip_path``; fail loudly on schema or CRS drift."""
    gdf = pyogrio.read_dataframe(f"zip://{zip_path}", layer=LAYER)
    columns = [column for column in gdf.columns if column != "geometry"]
    if set(columns) != set(FIELDS):
        missing = sorted(set(FIELDS) - set(columns))
        extra = sorted(set(columns) - set(FIELDS))
        raise ValueError(f"project areas schema drifted: missing {missing}, extra {extra}")
    expect_epsg(gdf.crs, STORAGE_EPSG)
    gdf = gdf.rename(columns=FIELDS)
    gdf["date_registered"] = pd.to_datetime(gdf["date_registered"], errors="coerce")
    gdf["postcode"] = gdf["postcode"].astype("string")
    if not gdf["project_id"].is_unique:
        raise ValueError("PROJ_ID is not unique in the project areas layer")
    return gdf


def repair_geometries(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Make invalid polygons valid and flag the rows touched; never repair silently."""
    out = gdf.copy()
    invalid = ~out.geometry.is_valid
    out["geometry_repaired"] = invalid.to_numpy()
    if invalid.any():
        out.loc[invalid, "geometry"] = out.geometry[invalid].make_valid()
    return out


def area_ha_3577(gdf: gpd.GeoDataFrame) -> pd.Series:
    """Area in hectares measured in EPSG:3577 (project before measuring, P-091)."""
    projected = gdf.to_crs(epsg=AREA_EPSG)
    check_measurement_crs(projected.crs)
    expect_epsg(projected.crs, AREA_EPSG)
    return projected.area / 10_000


def curate(zip_path: Path, as_of: str, out_path: Path) -> gpd.GeoDataFrame:
    """Read, repair, measure and write ``curated/boundaries/<as_of>.parquet``."""
    gdf = repair_geometries(read_boundaries(zip_path))
    gdf["area_ha_3577"] = area_ha_3577(gdf)
    gdf["area_crs"] = f"EPSG:{AREA_EPSG}"
    gdf["as_of"] = as_of
    gdf["source_file"] = zip_path.name
    expect_epsg(gdf.crs, STORAGE_EPSG)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(out_path, index=False)
    return gdf
