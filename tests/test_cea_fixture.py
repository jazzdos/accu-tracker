"""Checks on the synthetic CEA fixture zip against the spike note's recorded schema."""

from __future__ import annotations

import hashlib
import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Final

import geopandas as gpd
import pyogrio
import pytest
from geoframe.crs import expect_epsg
from pyproj import CRS

from tests.fixture_root import boundary_frame

HERE: Final = Path(__file__).resolve().parent
CEA_DIR: Final = HERE / "fixtures" / "cea"
ZIP: Final = CEA_DIR / "EOP100754_CEA.zip"
BUILDER: Final = CEA_DIR / "build_cea_fixture.py"
NOTE: Final = HERE.parent / "docs" / "research" / "2026-10-30-cea-zip-format.md"

PROJECT_ID: Final = "EOP100754"
LAYER: Final = "EOP100754_CEA"
FIELDS: Final = ("PROJ_ID",)
GEOMETRY_TYPE: Final = "Polygon"
EPSG: Final = 7844


def _load_builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_cea_fixture", BUILDER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_cea() -> gpd.GeoDataFrame:
    return pyogrio.read_dataframe(f"zip://{ZIP}", layer=LAYER)


def test_read_info_matches_note() -> None:
    layers = pyogrio.list_layers(f"zip://{ZIP}")
    assert layers.tolist() == [[LAYER, GEOMETRY_TYPE]]
    info = pyogrio.read_info(f"zip://{ZIP}", layer=LAYER)
    assert list(info["fields"]) == list(FIELDS)
    assert info["geometry_type"] == GEOMETRY_TYPE
    assert info["features"] == 2

    gdf = _read_cea()
    # As in the real zip, the .prj has no EPSG authority, so the code is not read from the file.
    assert gdf.crs is not None
    assert gdf.crs.to_epsg(min_confidence=100) is None
    assert gdf.crs.equals(CRS.from_epsg(EPSG), ignore_axis_order=True)
    expect_epsg(gdf.set_crs(EPSG, allow_override=True).crs, EPSG)

    note = NOTE.read_text(encoding="utf-8")
    for value in (LAYER, *FIELDS, GEOMETRY_TYPE, f"EPSG:{EPSG}"):
        assert value in note, f"{value!r} is not in the spike note"


def test_rebuild_reproduces_sha256(tmp_path: Path) -> None:
    rebuilt = _load_builder().build(tmp_path / "rebuilt.zip")
    rebuilt_digest = hashlib.sha256(rebuilt.read_bytes()).hexdigest()
    assert rebuilt_digest == hashlib.sha256(ZIP.read_bytes()).hexdigest()


def test_one_inside_one_outside() -> None:
    cea = _read_cea().set_crs(EPSG, allow_override=True)
    boundaries = boundary_frame()
    assert cea.crs == boundaries.crs
    project = boundaries.loc[boundaries["PROJ_ID"] == PROJECT_ID, "geometry"].union_all()
    assert cea.geometry.is_valid.all()
    assert project.is_valid
    inside = cea.geometry.within(project)
    disjoint = cea.geometry.disjoint(project)
    assert inside.sum() == 1
    assert disjoint.sum() == 1
    assert (inside ^ disjoint).all()


def test_only_synthetic_files_in_fixture_dir() -> None:
    expected = ["EOP100754_CEA.zip", "build_cea_fixture.py"]
    present = sorted(path.name for path in CEA_DIR.iterdir() if path.name != "__pycache__")
    assert present == expected

    git_dir = subprocess.run(
        ["git", "rev-parse", "--git-dir"], cwd=CEA_DIR, capture_output=True, text=True, check=False
    )
    if git_dir.returncode != 0:
        pytest.skip("not inside a git checkout")
    tracked = subprocess.run(
        ["git", "ls-files", "--", "."], cwd=CEA_DIR, capture_output=True, text=True, check=True
    )
    assert sorted(tracked.stdout.splitlines()) == expected
