from pathlib import Path

import pandas as pd
import pyogrio

from tests.fixture_root import FIXTURES, build_fixture_root, write_boundary_zip

FIXTURE_FILES = (
    "register_2026-10-20.csv",
    "register_2026-11-20.csv",
    "boundaries_2026-09-17.csv",
    "vegetation_trend.csv",
)


def test_fixture_files_exist() -> None:
    for name in FIXTURE_FILES:
        assert (FIXTURES / name).is_file(), name


def test_write_boundary_zip_round_trips_layer_and_crs(tmp_path: Path) -> None:
    zip_path = write_boundary_zip(tmp_path / "accu_projectareas.zip")
    gdf = pyogrio.read_dataframe(f"zip://{zip_path}", layer="ACCU_ProjectAreas")
    assert len(gdf) == 5
    assert gdf.crs.to_epsg(min_confidence=100) == 7844
    assert sorted(gdf["PROJ_ID"]) == [
        "EOP100754",
        "ERF101309",
        "ERF101339",
        "ERF101365",
        "ERF101373",
    ]


def test_build_fixture_root_lays_out_snapshots(tmp_path: Path) -> None:
    root = build_fixture_root(tmp_path / "data")
    first = pd.read_csv(
        root / "raw/register/2026-10-20/accu-scheme-project-register.csv",
        dtype=str,
        keep_default_na=False,
    )
    second = pd.read_csv(
        root / "raw/register/2026-11-20/accu-scheme-project-register.csv",
        dtype=str,
        keep_default_na=False,
    )
    assert len(first.columns) == 73
    assert (len(first), len(second)) == (20, 21)
    assert (root / "raw/boundaries/2026-09-17/accu_projectareas.zip").is_file()
    trend = pd.read_parquet(root / "curated/vegetation_trend.parquet")
    assert len(trend) == 54
    assert str(trend["window_start"].dtype).startswith("datetime64")
    for name in ("raw", "external", "interim", "curated", "reports"):
        assert (root / name).is_dir()
