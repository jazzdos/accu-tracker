"""Materialise the committed fixture as an accu-tracker data root.

Used by conftest.py and by CI (``python tests/fixture_root.py <dest>``) to
build ``raw/register/<as_of>/``, the zipped boundaries shapefile and the
vegetation trend parquet without any network access. ``lay_offsets_snapshots`` writes the
committed offsets fixture as ``raw/offsets/<as_of>/`` snapshots through the real storage code.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import zipfile
from collections.abc import Sequence
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely import wkt

from accu_tracker import s2_trend
from accu_tracker.config import Paths

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REGISTER_SNAPSHOTS = {
    "2026-10-20": FIXTURES / "register_2026-10-20.csv",
    "2026-11-20": FIXTURES / "register_2026-11-20.csv",
}
BOUNDARIES_AS_OF = "2026-09-17"
BOUNDARIES_CSV = FIXTURES / "boundaries_2026-09-17.csv"
VEGETATION_CSV = FIXTURES / "vegetation_trend.csv"
OFFSET_VEGETATION_CSV = FIXTURES / "offsets" / "offset_vegetation_trend.csv"
OFFSET_RING_VEGETATION_CSV = FIXTURES / "offset_ring_vegetation_trend.csv"
OFFSET_RING_LAND_FRACTION_CSV = FIXTURES / "offset_ring_land_fraction.csv"
LAYER = "ACCU_ProjectAreas"
REGISTER_FILENAME = "accu-scheme-project-register.csv"
BOUNDARIES_FILENAME = "accu_projectareas.zip"
OFFSETS_FIXTURES = FIXTURES / "offsets"
OFFSETS_AS_OFS = ("2026-10-15", "2026-11-15")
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
    table = pd.read_csv(csv_path, dtype={"project_id": str, "item_ids": str, "failure": str})
    for column in ("window_start", "window_end", "run_at"):
        table[column] = pd.to_datetime(table[column])
    table.to_parquet(dest, index=False)
    return dest


def write_ring_land_fraction_parquet(
    paths: Paths, csv_path: Path = OFFSET_RING_LAND_FRACTION_CSV
) -> Path:
    """Write the fixture ring land fractions through ``s2_trend.write_ring_land_fractions``."""
    table = pd.read_csv(csv_path, dtype={"offset_id": str})
    table["boundary_as_of"] = pd.to_datetime(table["boundary_as_of"]).dt.date
    s2_trend.write_ring_land_fractions(paths, table)
    return paths.offset_ring_land_fraction


def clear_ring_results(paths: Paths) -> Paths:
    """Remove the V4 ring files the offsets fixture holds, for tests that start without them."""
    paths.offset_ring_vegetation_trend.unlink(missing_ok=True)
    paths.offset_ring_land_fraction.unlink(missing_ok=True)
    return paths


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


def lay_offsets_snapshots(dest: Path, as_ofs: Sequence[str] = OFFSETS_AS_OFS) -> list[Path]:
    """Write the offsets fixture for each ``as_of`` under ``dest/raw/offsets/``; return the folders.

    The layout comes from ``accu_tracker.offsets.store_offsets_snapshot``, so it matches what
    the real ingest writes. No manifest line is added.
    """
    from accu_tracker.offsets import store_offsets_snapshot

    paths = Paths(root=dest)
    folders: list[Path] = []
    for as_of in as_ofs:
        source = OFFSETS_FIXTURES / as_of
        if not source.is_dir():
            raise ValueError(f"no offsets fixture for as_of {as_of!r} under {OFFSETS_FIXTURES}")
        pages = [path.read_bytes() for path in sorted(source.glob("page-*.json"))]
        count = int(json.loads((source / "count.json").read_text())["count"])
        page_size = len(json.loads(pages[0])["features"])
        snapshot = store_offsets_snapshot(
            paths, as_of, pages, count=count, page_size=page_size, fetched_on=as_of
        )
        folders.append(snapshot.path)
    return folders


if __name__ == "__main__":
    print(build_fixture_root(Path(sys.argv[1]).resolve()))
