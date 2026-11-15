"""The offset and ACCU project overlap table: geometry only, rebuilt on every ``curate offsets``."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from shapely.geometry import Polygon, box

from accu_tracker.boundaries import curate
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.offsets import (
    OVERLAP_COLUMNS,
    SLIVER_HA,
    curate_offsets,
    offset_accu_overlap,
)
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    OFFSETS_AS_OFS,
    boundary_frame,
    build_fixture_root,
    lay_offsets_snapshots,
)

LATEST = OFFSETS_AS_OFS[-1]
X0, Y0 = -1_500_000.0, -3_600_000.0


def frame(ids: dict[str, Polygon], id_column: str, crs: int = 7844) -> gpd.GeoDataFrame:
    gdf = gpd.GeoDataFrame({id_column: list(ids)}, geometry=list(ids.values()), crs="EPSG:3577")
    return gdf.to_crs(crs)


def offsets_frame() -> gpd.GeoDataFrame:
    return frame({"1": box(X0, Y0, X0 + 1000, Y0 + 1000)}, "offset_id")


def run(projects: dict[str, Polygon], cea: gpd.GeoDataFrame | None = None) -> pd.DataFrame:
    return offset_accu_overlap(
        offsets_frame(),
        frame(projects, "project_id"),
        cea,
        offsets_as_of="2026-11-15",
        boundaries_as_of="2026-09-17",
    )


def cea_frame(rows: list[tuple[str, Polygon]]) -> gpd.GeoDataFrame:
    gdf = gpd.GeoDataFrame(
        {"project_id": [project_id for project_id, _ in rows]},
        geometry=[polygon for _, polygon in rows],
        crs="EPSG:3577",
    )
    return gdf.to_crs(7844)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    built = build_fixture_root(tmp_path / "data")
    lay_offsets_snapshots(built, OFFSETS_AS_OFS)
    return built


def curate_boundaries(paths: Paths) -> None:
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))


def curate_via_cli(root: Path) -> int:
    for as_of in OFFSETS_AS_OFS[:-1]:
        curate_offsets(Paths(root=root), as_of)
    return main(["--data-root", str(root), "curate", "offsets"])


@pytest.fixture
def curated_root(root: Path) -> Path:
    curate_boundaries(Paths(root=root))
    assert curate_via_cli(root) == 0
    return root


def test_fixture_pair_matches_an_independent_overlap_calculation(curated_root: Path) -> None:
    paths = Paths(root=curated_root)
    table = pq.read_table(paths.offset_accu_overlap_parquet)  # type: ignore[no-untyped-call]
    assert table.column_names == list(OVERLAP_COLUMNS)
    df = table.to_pandas()
    assert len(df) == 1
    row = df.iloc[0]
    assert row["offset_id"] == "900001"
    assert row["project_id"] == "ERF101365"
    offset = gpd.read_parquet(paths.offsets_geometry_parquet(LATEST))
    offset_geom = offset[offset["offset_id"] == "900001"].to_crs(3577).geometry.iloc[0]
    boundaries = boundary_frame()
    project_geom = boundaries[boundaries["PROJ_ID"] == "ERF101365"].to_crs(3577).geometry.iloc[0]
    expected = offset_geom.intersection(project_geom).area / 10_000
    assert row["overlap_ha"] == pytest.approx(expected, rel=1e-6)
    assert row["share_of_offset"] == pytest.approx(row["overlap_ha"] / (offset_geom.area / 10_000))
    assert row["share_of_project"] == pytest.approx(
        row["overlap_ha"] / (project_geom.area / 10_000)
    )
    assert 0 < row["share_of_offset"] <= 1
    assert 0 < row["share_of_project"] <= 1
    assert not row["is_sliver"]
    assert pd.isna(row["touches_cea"])
    assert pd.isna(row["cea_overlap_ha"])
    assert (df["area_crs"] == "EPSG:3577").all()
    assert (df["offsets_as_of"] == LATEST).all()
    assert (df["boundaries_as_of"] == BOUNDARIES_AS_OF).all()
    assert "900010" not in set(df["offset_id"])


def test_overlap_edge_only_contact_gives_no_row() -> None:
    result = run({"P": box(X0 + 1000, Y0, X0 + 2000, Y0 + 1000)})
    assert result.empty
    assert list(result.columns) == list(OVERLAP_COLUMNS)


def test_overlap_corner_touch_gives_no_row() -> None:
    assert run({"P": box(X0 + 1000, Y0 + 1000, X0 + 2000, Y0 + 2000)}).empty


def test_overlap_sliver_is_kept_and_flagged() -> None:
    result = run({"P": box(X0 - 995, Y0 - 990, X0 + 5, Y0 + 10)})
    assert len(result) == 1
    row = result.iloc[0]
    assert row["overlap_ha"] == pytest.approx(0.005, rel=1e-4)
    assert row["overlap_ha"] < SLIVER_HA
    assert row["is_sliver"]


def test_overlap_of_one_hectare_is_not_a_sliver() -> None:
    result = run({"P": box(X0 - 900, Y0 - 900, X0 + 100, Y0 + 100)})
    row = result.iloc[0]
    assert row["overlap_ha"] == pytest.approx(1.0, rel=1e-4)
    assert not row["is_sliver"]
    assert row["share_of_offset"] == pytest.approx(0.01, rel=1e-4)
    assert row["share_of_project"] == pytest.approx(0.01, rel=1e-4)
    assert row["area_crs"] == "EPSG:3577"


def test_overlap_rows_sort_by_numeric_offset_then_project() -> None:
    offsets = frame(
        {
            "10": box(X0, Y0, X0 + 1000, Y0 + 1000),
            "9": box(X0 + 5000, Y0, X0 + 6000, Y0 + 1000),
        },
        "offset_id",
    )
    projects = frame(
        {
            "B": box(X0 + 5500, Y0, X0 + 6500, Y0 + 1000),
            "A": box(X0 + 5200, Y0, X0 + 5600, Y0 + 1000),
            "C": box(X0 + 500, Y0, X0 + 1500, Y0 + 1000),
        },
        "project_id",
    )
    result = offset_accu_overlap(offsets, projects, None, offsets_as_of="a", boundaries_as_of="b")
    assert list(zip(result["offset_id"], result["project_id"], strict=True)) == [
        ("9", "A"),
        ("9", "B"),
        ("10", "C"),
    ]


def test_overlap_rejects_input_in_the_wrong_crs() -> None:
    wrong = frame({"P": box(X0, Y0, X0 + 10, Y0 + 10)}, "project_id", crs=4326)
    with pytest.raises(ValueError):
        offset_accu_overlap(offsets_frame(), wrong, None, offsets_as_of="a", boundaries_as_of="b")


def test_overlap_rejects_non_unique_project_id() -> None:
    projects = gpd.GeoDataFrame(
        {"project_id": ["P", "P"]},
        geometry=[box(X0, Y0, X0 + 10, Y0 + 10), box(X0, Y0, X0 + 20, Y0 + 20)],
        crs="EPSG:3577",
    ).to_crs(7844)
    with pytest.raises(ValueError, match="project_id"):
        offset_accu_overlap(
            offsets_frame(), projects, None, offsets_as_of="a", boundaries_as_of="b"
        )


def test_overlap_rejects_non_unique_offset_id() -> None:
    offsets = gpd.GeoDataFrame(
        {"offset_id": ["1", "1"]},
        geometry=[box(X0, Y0, X0 + 10, Y0 + 10), box(X0, Y0, X0 + 20, Y0 + 20)],
        crs="EPSG:3577",
    ).to_crs(7844)
    projects = frame({"P": box(X0, Y0, X0 + 10, Y0 + 10)}, "project_id")
    with pytest.raises(ValueError, match="offset_id"):
        offset_accu_overlap(offsets, projects, None, offsets_as_of="a", boundaries_as_of="b")


PROJECT = box(X0 - 900, Y0 - 900, X0 + 100, Y0 + 100)
"""Overlaps the offset by one hectare: x and y from X0 to X0 + 100."""


def test_cea_covering_part_of_the_overlap_is_counted() -> None:
    cea = cea_frame([("P", box(X0, Y0, X0 + 50, Y0 + 100))])
    row = run({"P": PROJECT}, cea).iloc[0]
    assert bool(row["touches_cea"])
    assert row["cea_overlap_ha"] == pytest.approx(0.5, rel=1e-4)


def test_cea_missing_the_overlap_gives_false_and_zero() -> None:
    cea = cea_frame([("P", box(X0 - 800, Y0 - 800, X0 - 700, Y0 - 700))])
    row = run({"P": PROJECT}, cea).iloc[0]
    assert not pd.isna(row["touches_cea"])
    assert not bool(row["touches_cea"])
    assert row["cea_overlap_ha"] == 0


def test_cea_polygons_of_one_project_are_unioned() -> None:
    cea = cea_frame(
        [
            ("P", box(X0, Y0, X0 + 50, Y0 + 100)),
            ("P", box(X0 + 25, Y0, X0 + 75, Y0 + 100)),
        ]
    )
    row = run({"P": PROJECT}, cea).iloc[0]
    assert row["cea_overlap_ha"] == pytest.approx(0.75, rel=1e-4)


def test_project_without_cea_polygons_gives_null() -> None:
    cea = cea_frame([("OTHER", box(X0, Y0, X0 + 50, Y0 + 100))])
    row = run({"P": PROJECT}, cea).iloc[0]
    assert pd.isna(row["touches_cea"])
    assert pd.isna(row["cea_overlap_ha"])


def test_no_cea_frame_gives_null_for_all_rows() -> None:
    result = run({"P": PROJECT, "Q": box(X0 + 500, Y0 + 500, X0 + 800, Y0 + 800)}, None)
    assert len(result) == 2
    assert result["touches_cea"].isna().all()
    assert result["cea_overlap_ha"].isna().all()


def test_cli_with_a_cea_file_rewrites_the_table(
    curated_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=curated_root)
    boundaries = boundary_frame()
    project = boundaries[boundaries["PROJ_ID"] == "ERF101365"].to_crs(3577).geometry.iloc[0]
    offset = gpd.read_parquet(paths.offsets_geometry_parquet(LATEST))
    offset_geom = offset[offset["offset_id"] == "900001"].to_crs(3577).geometry.iloc[0]
    overlap = offset_geom.intersection(project)
    centre = overlap.representative_point()
    piece = box(centre.x - 5, centre.y - 5, centre.x + 5, centre.y + 5).intersection(overlap)
    cea = gpd.GeoDataFrame(
        {"project_id": ["ERF101365"], "feature_index": [0]},
        geometry=[piece],
        crs="EPSG:3577",
    ).to_crs(7844)
    cea.to_parquet(paths.cea_parquet, index=False)
    capsys.readouterr()
    assert main(["--data-root", str(curated_root), "curate", "offsets"]) == 0
    assert "CEA used" in capsys.readouterr().out
    df = pd.read_parquet(paths.offset_accu_overlap_parquet)
    assert len(df) == 1
    row = df.iloc[0]
    assert bool(row["touches_cea"])
    assert row["cea_overlap_ha"] > 0


def test_cli_without_curated_boundaries_writes_an_empty_table(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert curate_via_cli(root) == 0
    assert "no curated boundaries" in capsys.readouterr().out
    table = pq.read_table(Paths(root=root).offset_accu_overlap_parquet)  # type: ignore[no-untyped-call]
    assert table.num_rows == 0
    assert table.column_names == list(OVERLAP_COLUMNS)
    assert table.schema == pa.schema(
        [
            ("offset_id", pa.string()),
            ("project_id", pa.string()),
            ("overlap_ha", pa.float64()),
            ("share_of_offset", pa.float64()),
            ("share_of_project", pa.float64()),
            ("touches_cea", pa.bool_()),
            ("cea_overlap_ha", pa.float64()),
            ("is_sliver", pa.bool_()),
            ("offsets_as_of", pa.string()),
            ("boundaries_as_of", pa.string()),
            ("area_crs", pa.string()),
        ]
    )
