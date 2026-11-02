from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Polygon

from accu_tracker.boundaries import (
    AREA_EPSG,
    FIELDS,
    STORAGE_EPSG,
    area_ha_3577,
    curate,
    read_boundaries,
    repair_geometries,
)
from tests.fixture_root import BOUNDARIES_CSV, write_boundary_zip


@pytest.fixture
def zip_path(tmp_path: Path) -> Path:
    return write_boundary_zip(tmp_path / "accu_projectareas.zip")


def test_fixed_crs_pair() -> None:
    assert (STORAGE_EPSG, AREA_EPSG) == (7844, 3577)


def test_read_boundaries_renames_fields_and_keeps_the_storage_crs(zip_path: Path) -> None:
    gdf = read_boundaries(zip_path)
    assert gdf.crs.to_epsg(min_confidence=100) == 7844
    assert set(FIELDS.values()) <= set(gdf.columns)
    assert len(gdf) == 5
    assert gdf["project_id"].is_unique
    assert str(gdf["date_registered"].dtype).startswith("datetime64")


def test_schema_drift_is_an_error(tmp_path: Path) -> None:
    table = pd.read_csv(BOUNDARIES_CSV, dtype=str)
    table["EXTRA"] = "x"
    drifted = tmp_path / "drifted.csv"
    table.to_csv(drifted, index=False)
    zip_path = write_boundary_zip(tmp_path / "drifted.zip", drifted)
    with pytest.raises(ValueError, match="EXTRA"):
        read_boundaries(zip_path)


def test_area_is_measured_in_3577_and_matches_the_published_hectares(zip_path: Path) -> None:
    gdf = read_boundaries(zip_path)
    area = area_ha_3577(gdf)
    relative = ((area - gdf["area_ha"]).abs() / gdf["area_ha"]).max()
    assert relative < 0.01


def test_repair_flags_only_invalid_geometries() -> None:
    bow_tie = Polygon([(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)])
    square = Polygon([(2, 2), (3, 2), (3, 3), (2, 3), (2, 2)])
    gdf = gpd.GeoDataFrame({"project_id": ["a", "b"]}, geometry=[bow_tie, square], crs="EPSG:7844")
    repaired = repair_geometries(gdf)
    assert repaired["geometry_repaired"].tolist() == [True, False]
    assert repaired.geometry.is_valid.all()


def test_curate_writes_geoparquet_with_as_of_and_area_crs(zip_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "curated" / "boundaries" / "2026-09-17.parquet"
    curate(zip_path, "2026-09-17", out)
    gdf = gpd.read_parquet(out)
    assert gdf.crs.to_epsg(min_confidence=100) == 7844
    assert gdf["as_of"].unique().tolist() == ["2026-09-17"]
    assert gdf["area_crs"].unique().tolist() == ["EPSG:3577"]
    assert {"area_ha_3577", "geometry_repaired", "source_file"} <= set(gdf.columns)


SOURCE_FIELDS = {
    "PROJ_ID",
    "PROPONENT",
    "PROJ_NAME",
    "METHODOLOG",
    "METHODOL_1",
    "Project_De",
    "Date_Proje",
    "Project_lo",
    "postcode",
    "Permanence",
    "STATUS",
    "AREA_HA",
    "GlobalID",
    "Shape_Leng",
    "Shape_Area",
}


def test_source_fields_carry_no_parcel_identifier() -> None:
    from accu_tracker.boundaries import PARCEL_ID_FINDING

    assert set(FIELDS) == SOURCE_FIELDS
    for name in FIELDS:
        assert not any(word in name.lower() for word in ("parcel", "lot", "cadastr"))
    assert isinstance(PARCEL_ID_FINDING, str)
    for name in SOURCE_FIELDS:
        assert name in PARCEL_ID_FINDING


def test_curate_keeps_one_row_per_project_without_a_parcel_column(
    zip_path: Path, tmp_path: Path
) -> None:
    out = tmp_path / "curated" / "boundaries" / "2026-09-17.parquet"
    curate(zip_path, "2026-09-17", out)
    gdf = gpd.read_parquet(out)
    assert len(gdf) == 5
    assert gdf["project_id"].is_unique
    assert not any("parcel" in column.lower() for column in gdf.columns)
