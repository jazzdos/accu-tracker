"""Land fraction of the V4 context rings against the ABS ASGS 2021 WA boundary."""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
import shapely

from accu_tracker.config import ABS_STATES_FILENAME, Paths
from accu_tracker.s2_trend import (
    EXTENT_OFFSET_RING,
    LAND_FRACTION_THRESHOLD,
    RING_LAND_FRACTION_COLUMNS,
    land_fractions,
    load_offset_subset,
    read_ring_land_fractions,
    ring_land_fraction_table,
    run,
    write_ring_land_fractions,
)
from tests.fixture_root import clear_ring_results
from tests.s2_offsets_fakes import grid_load, one_item_search

SUBSET_IDS = [
    "900001",
    "900002",
    "900004",
    "900005",
    "900006",
    "900008",
    "900009",
    "900010",
    "900011",
]
AS_OF = "2026-11-21"
FIXTURE = Path(__file__).parent / "fixtures" / "abs-states" / "wa-response.json"


def _copy_root(source: Paths, tmp_path: Path) -> Paths:
    shutil.copytree(source.root, tmp_path / "root")
    return clear_ring_results(Paths(root=tmp_path / "root"))


def _with_boundary(paths: Paths) -> Paths:
    target = paths.abs_states_dir / AS_OF / ABS_STATES_FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURE, target)
    return paths


def _stamp(path: Path) -> tuple[bytes, int]:
    return path.read_bytes(), path.stat().st_mtime_ns


def _square(x0: float, y0: float, side: float) -> shapely.Polygon:
    return shapely.box(x0, y0, x0 + side, y0 + side)


def _boundary(polygon: shapely.Polygon) -> gpd.GeoDataFrame:
    """A one-row EPSG:7844 boundary built from an EPSG:3577 polygon."""
    projected = gpd.GeoDataFrame({"name": ["WA"]}, geometry=[polygon], crs="EPSG:3577")
    return projected.to_crs(epsg=7844)


def _areas(*polygons: shapely.Polygon) -> gpd.GeoSeries:
    return gpd.GeoSeries(list(polygons), crs="EPSG:3577")


def test_square_wholly_inside_is_all_land() -> None:
    boundary = _boundary(_square(-1_000_000, -3_500_000, 100_000))
    result = land_fractions(_areas(_square(-980_000, -3_480_000, 1_000)), boundary)
    assert result.name == "land_fraction"
    assert result.iloc[0] == pytest.approx(1.0, abs=1e-6)


def test_square_half_over_the_edge_is_half() -> None:
    boundary = _boundary(shapely.box(-1_000_000, -3_500_000, -900_000, -3_400_000))
    # Spans x -900_500..-899_500: half inside the boundary's east edge at -900_000.
    result = land_fractions(_areas(_square(-900_500, -3_450_000, 1_000)), boundary)
    assert result.iloc[0] == pytest.approx(0.5, abs=0.01)


def test_outside_is_zero_and_empty_is_nan() -> None:
    boundary = _boundary(_square(-1_000_000, -3_500_000, 100_000))
    areas = _areas(_square(-500_000, -3_000_000, 1_000), shapely.Polygon())
    areas.index = pd.Index(["a", "b"], name="offset_id")
    result = land_fractions(areas, boundary)
    assert list(result.index) == ["a", "b"]
    assert result["a"] == 0.0
    assert math.isnan(result["b"])


def test_crs_are_asserted() -> None:
    boundary = _boundary(_square(-1_000_000, -3_500_000, 100_000))
    areas = _areas(_square(-980_000, -3_480_000, 1_000))
    with pytest.raises(ValueError):
        land_fractions(areas.to_crs(epsg=7844), boundary)
    with pytest.raises(ValueError):
        land_fractions(areas, boundary.to_crs(epsg=3577))


def test_table_on_the_fixture_warehouse(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _with_boundary(_copy_root(offsets_warehouse, tmp_path))
    table = ring_land_fraction_table(paths)
    assert tuple(table.columns) == RING_LAND_FRACTION_COLUMNS
    assert list(table["offset_id"]) == SUBSET_IDS
    assert list(table.index) == list(range(9))
    assert set(table["source_crs"]) == {"EPSG:7844"}
    assert set(table["operation_crs"]) == {"EPSG:3577"}
    assert set(table["area_unit"]) == {"ha"}
    assert set(table["boundary_as_of"]) == {AS_OF}
    for column in ("land_fraction", "site_land_fraction"):
        assert table[column].between(0, 1).all()
        # The fixture outline encloses every fixture ring and site.
        assert (table[column] - 1).abs().max() < 1e-6
    assert (table["land_area_ha"] - table["land_fraction"] * table["ring_area_ha"]).abs().max() < (
        1e-9
    )
    assert LAND_FRACTION_THRESHOLD == 0.9


def test_write_then_read_round_trips(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _with_boundary(_copy_root(offsets_warehouse, tmp_path))
    table = ring_land_fraction_table(paths)
    write_ring_land_fractions(paths, table)
    back = read_ring_land_fractions(paths)
    assert tuple(back.columns) == RING_LAND_FRACTION_COLUMNS
    assert list(back["offset_id"]) == list(table["offset_id"])
    pd.testing.assert_series_equal(
        back.set_index("offset_id")["land_fraction"], table.set_index("offset_id")["land_fraction"]
    )


def test_writing_leaves_other_results_alone(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _with_boundary(_copy_root(offsets_warehouse, tmp_path))
    for target in (paths.offset_ring_vegetation_trend, paths.offset_vegetation_trend):
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame({"project_id": ["x"], "year": [2021], "extent": ["x"]}).to_parquet(target)
    watched = [paths.offset_ring_vegetation_trend, paths.offset_vegetation_trend, paths.duckdb]
    before = {p: _stamp(p) for p in watched}
    write_ring_land_fractions(paths, ring_land_fraction_table(paths))
    for target, stamp in before.items():
        assert _stamp(target) == stamp
    # The ring run is unchanged: nine rows, ring extent only, no land fraction column.
    out = paths.offset_ring_vegetation_trend
    out.unlink()
    written = run(
        paths,
        load_offset_subset(paths, extent=EXTENT_OFFSET_RING),
        [2021],
        search=one_item_search,
        load=grid_load,
        out=out,
    )
    assert written == 9
    ring = pd.read_parquet(out)
    assert len(ring) == 9
    assert set(ring["extent"]) == {"offset_ring"}
    assert not any("land_fraction" in c for c in ring.columns)


def test_missing_boundary_and_missing_file_raise(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    with pytest.raises(FileNotFoundError, match="ingest abs-states"):
        ring_land_fraction_table(paths)
    with pytest.raises(FileNotFoundError, match="ring-land-fraction"):
        read_ring_land_fractions(paths)


def test_paths_property(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    assert paths.offset_ring_land_fraction == (
        tmp_path / "curated" / "offset_ring_land_fraction.parquet"
    )
