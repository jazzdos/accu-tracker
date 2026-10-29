"""Materialise the committed fixture as an accu-tracker data root.

Used by conftest.py and by CI (``python tests/fixture_root.py <dest>``) to
build ``raw/register/<as_of>/``, the zipped boundaries shapefile and the
vegetation trend parquet without any network access.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely import wkt

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REGISTER_SNAPSHOTS = {
    "2026-10-20": FIXTURES / "register_2026-10-20.csv",
    "2026-11-20": FIXTURES / "register_2026-11-20.csv",
}
BOUNDARIES_AS_OF = "2026-09-17"
BOUNDARIES_CSV = FIXTURES / "boundaries_2026-09-17.csv"
VEGETATION_CSV = FIXTURES / "vegetation_trend.csv"
LAYER = "ACCU_ProjectAreas"
REGISTER_FILENAME = "accu-scheme-project-register.csv"
BOUNDARIES_FILENAME = "accu_projectareas.zip"
SUBDIRS = ("raw", "external", "interim", "curated", "reports")


def boundary_frame(csv_path: Path = BOUNDARIES_CSV) -> gpd.GeoDataFrame:
    table = pd.read_csv(csv_path, dtype={"postcode": str, "Date_Proje": str, "GlobalID": str})
    geometry = table.pop("wkt").map(wkt.loads)
    gdf = gpd.GeoDataFrame(table, geometry=geometry, crs="EPSG:7844")
    gdf["Date_Proje"] = pd.to_datetime(gdf["Date_Proje"]).dt.date
    return gdf


def write_boundary_zip(dest: Path, csv_path: Path = BOUNDARIES_CSV) -> Path:
    """Write the fixture boundaries as a zipped ESRI shapefile with the real layer name.

    GDAL cannot create a shapefile directly inside a zip through pyogrio, so the
    parts are written to a temporary folder and zipped with the standard library.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        shp = Path(tmp) / f"{LAYER}.shp"
        boundary_frame(csv_path).to_file(shp, driver="ESRI Shapefile")
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
            for part in sorted(Path(tmp).iterdir()):
                archive.write(part, part.name)
    return dest


def write_vegetation_parquet(dest: Path, csv_path: Path = VEGETATION_CSV) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    table = pd.read_csv(csv_path)
    for column in ("window_start", "window_end", "run_at"):
        table[column] = pd.to_datetime(table[column])
    table.to_parquet(dest, index=False)
    return dest


def build_fixture_root(dest: Path) -> Path:
    """Lay out ``dest`` as an accu-tracker data root holding the fixture snapshots."""
    for name in SUBDIRS:
        (dest / name).mkdir(parents=True, exist_ok=True)
    for as_of, csv_path in REGISTER_SNAPSHOTS.items():
        folder = dest / "raw" / "register" / as_of
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(csv_path, folder / REGISTER_FILENAME)
    write_boundary_zip(dest / "raw" / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME)
    write_vegetation_parquet(dest / "curated" / "vegetation_trend.parquet")
    return dest


if __name__ == "__main__":
    print(build_fixture_root(Path(sys.argv[1]).resolve()))
