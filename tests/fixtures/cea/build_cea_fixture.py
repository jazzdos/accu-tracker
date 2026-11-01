"""Build the synthetic CEA fixture zip, byte for byte reproducibly.

Usage: ``python -I tests/fixtures/cea/build_cea_fixture.py [--out <zip path>]``
(default output ``tests/fixtures/cea/EOP100754_CEA.zip``).

The zip copies the container and schema of a real CER Carbon Estimation Area zip as
recorded in ``docs/research/2026-10-30-cea-zip-format.md``: an ESRI Shapefile bundle of
``.shp``, ``.shx``, ``.dbf`` and ``.prj`` members, one layer named ``EOP100754_CEA``, a
GDA2020 geographic CRS written as an ESRI ``.prj`` without an EPSG authority, one string
field ``PROJ_ID`` (dBase ``C``, width 80) and Polygon geometry. The two geometries are
invented squares of about 4 ha: one inside the EOP100754 project area of
``tests/fixtures/boundaries_2026-09-17.csv`` and one about 1.6 degrees away from it, as a
CEA that was mapped in the wrong place. No real CEA file or coordinate is used.

Reproducibility: the DBF header date is fixed, the ``.prj`` text is a constant, and the
zip members are sorted with a fixed timestamp, mode and compression level.
"""

from __future__ import annotations

import argparse
import tempfile
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Final

import geopandas as gpd
from shapely.geometry import Polygon, box

DEFAULT_OUT: Final = Path(__file__).resolve().parent / "EOP100754_CEA.zip"

PROJECT_ID: Final = "EOP100754"
LAYER: Final = f"{PROJECT_ID}_CEA"
SOURCE_EPSG: Final = 7844

# Invented squares in EPSG:7844 degrees (lon_min, lat_min, lon_max, lat_max), about 0.002 on a
# side. The first lies within the largest parcel of the EOP100754 fixture project area; the
# second is in Western Australia, more than 1.6 degrees from every parcel.
INSIDE_SQUARE: Final = (119.003976, -31.05755, 119.005976, -31.05555)
OUTSIDE_SQUARE: Final = (117.5, -28.5, 117.502, -28.498)

# The .prj text of the real zip: ESRI WKT, no AUTHORITY node, no trailing newline.
PRJ_TEXT: Final = (
    'GEOGCS["GCS_GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,298.257222101]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)

# DBF header bytes 1-3 are the last-update date as year-1900, month, day: 2026-01-01.
DBF_UPDATE_DATE: Final = bytes((126, 1, 1))
ZIP_DATE_TIME: Final = (2026, 1, 1, 0, 0, 0)
ZIP_COMPRESS_LEVEL: Final = 6
MEMBER_EXTENSIONS: Final = ("dbf", "prj", "shp", "shx")


def _squares() -> gpd.GeoDataFrame:
    geometries: list[Polygon] = [box(*INSIDE_SQUARE), box(*OUTSIDE_SQUARE)]
    return gpd.GeoDataFrame(
        {"PROJ_ID": [PROJECT_ID, PROJECT_ID]}, geometry=geometries, crs=f"EPSG:{SOURCE_EPSG}"
    )


def _write_shapefile(folder: Path) -> dict[str, bytes]:
    """Write the layer with GDAL, then return member bytes with the stamped parts replaced."""
    _squares().to_file(
        folder / f"{LAYER}.shp", driver="ESRI Shapefile", layer=LAYER, engine="pyogrio"
    )
    members = {ext: (folder / f"{LAYER}.{ext}").read_bytes() for ext in MEMBER_EXTENSIONS}
    members["dbf"] = members["dbf"][:1] + DBF_UPDATE_DATE + members["dbf"][4:]
    members["prj"] = PRJ_TEXT.encode("ascii")
    return members


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=ZIP_DATE_TIME)
    info.external_attr = 0o644 << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    return info


def build(dest: Path) -> Path:
    """Write the fixture zip to ``dest`` and return ``dest``."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        members = _write_shapefile(Path(tmp))
    with zipfile.ZipFile(dest, "w") as archive:
        for name in sorted(f"{LAYER}.{ext}" for ext in MEMBER_EXTENSIONS):
            data = members[name.rsplit(".", 1)[1]]
            archive.writestr(
                _zip_info(name), data, zipfile.ZIP_DEFLATED, compresslevel=ZIP_COMPRESS_LEVEL
            )
    return dest


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the synthetic CEA fixture zip.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output zip path")
    args = parser.parse_args(argv)
    print(build(args.out))


if __name__ == "__main__":
    main()
