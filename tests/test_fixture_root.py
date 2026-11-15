import hashlib
import json
from pathlib import Path

import pandas as pd
import pyogrio
import pytest

from accu_tracker.config import Paths
from accu_tracker.offsets import ingest_offsets
from tests.fixture_root import (
    FIXTURES,
    OFFSETS_AS_OFS,
    OFFSETS_FIXTURES,
    build_fixture_root,
    lay_offsets_snapshots,
    write_boundary_zip,
)
from tests.offsets_service import FakeService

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


def tree_bytes(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }


def test_lay_offsets_snapshots_writes_both_fixture_snapshots(tmp_path: Path) -> None:
    root = tmp_path / "data"
    folders = lay_offsets_snapshots(root)
    assert folders == [root / "raw/offsets" / as_of for as_of in OFFSETS_AS_OFS]
    for as_of, folder in zip(OFFSETS_AS_OFS, folders, strict=True):
        for name in ("page-0001.json", "page-0002.json"):
            assert (folder / name).read_bytes() == (OFFSETS_FIXTURES / as_of / name).read_bytes()
        record = json.loads((folder / "snapshot.json").read_text())
        assert (record["count"], record["page_size"]) == (14, 8)
        assert record["pages"] == [
            {
                "file": name,
                "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest(),
            }
            for name in ("page-0001.json", "page-0002.json")
        ]
    assert [as_of for as_of, _ in Paths(root=root).offsets_snapshots()] == list(OFFSETS_AS_OFS)


def test_lay_offsets_snapshots_matches_the_real_ingest(tmp_path: Path) -> None:
    laid = lay_offsets_snapshots(tmp_path / "laid", ("2026-10-15",))[0]
    ingested_root = Paths(root=tmp_path / "ingested")
    ingest_offsets(
        ingested_root,
        sources_md=tmp_path / "SOURCES.md",
        fetch=FakeService.from_fixture("2026-10-15"),
        page_size=8,
        as_of="2026-10-15",
        today="2026-10-15",
    )
    assert tree_bytes(laid) == tree_bytes(ingested_root.offsets_dir / "2026-10-15")


def test_lay_offsets_snapshots_single_unknown_and_repeat(tmp_path: Path) -> None:
    root = tmp_path / "data"
    assert lay_offsets_snapshots(root, ("2026-11-15",)) == [root / "raw/offsets/2026-11-15"]
    assert [p.name for p in (root / "raw/offsets").iterdir()] == ["2026-11-15"]
    with pytest.raises(ValueError, match="2026-01-01"):
        lay_offsets_snapshots(root, ("2026-01-01",))
    before = tree_bytes(root)
    lay_offsets_snapshots(root, ("2026-11-15",))
    assert tree_bytes(root) == before


def test_build_fixture_root_adds_no_offsets(tmp_path: Path) -> None:
    root = build_fixture_root(tmp_path / "data")
    assert not (root / "raw" / "offsets").exists()
