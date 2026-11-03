"""Tests for load_units: parcel explosion and Sentinel-2 load-unit grouping.

Rectangles are defined in EPSG:3577 metres and stored as EPSG:7844 input, the
way the curated boundaries are, so each test also exercises the round trip.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
import shapely
from shapely.geometry import MultiPolygon, Polygon, box

from accu_tracker.boundaries import read_boundaries, repair_geometries
from accu_tracker.load_units import LoadUnit, explode_parcels, group_load_units
from tests.fixture_root import write_boundary_zip

X0 = -1_500_000.0
Y0 = -3_500_000.0

Row = tuple[str, str, float, float, float, float]


def _rect(minx: float, miny: float, maxx: float, maxy: float) -> Polygon:
    return box(X0 + minx, Y0 + miny, X0 + maxx, Y0 + maxy)


def parcels(rows: list[Row]) -> gpd.GeoDataFrame:
    """Rows are (project_id, parcel_id, minx, miny, maxx, maxy) offsets in EPSG:3577 metres."""
    geoms = [_rect(*row[2:]) for row in rows]
    series = gpd.GeoSeries(geoms, crs=3577).to_crs(epsg=7844)
    return gpd.GeoDataFrame(
        {"project_id": [r[0] for r in rows], "parcel_id": [r[1] for r in rows]},
        geometry=series.values,
        crs="EPSG:7844",
    )


def ids(units: list[LoadUnit]) -> list[tuple[str, tuple[str, ...]]]:
    return [(u.project_id, u.parcel_ids) for u in units]


def test_two_parcels_100m_apart_merge_with_buffer_60() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 200, 0, 300, 100),
        ]
    )
    units = group_load_units(gdf, 60)
    assert ids(units) == [("P1", ("P1:0000", "P1:0001"))]


def test_far_parcel_is_alone() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 200, 0, 300, 100),
            ("P1", "P1:0002", 10_000, 0, 10_100, 100),
        ]
    )
    units = group_load_units(gdf, 60)
    assert ids(units) == [("P1", ("P1:0000", "P1:0001")), ("P1", ("P1:0002",))]


def test_chain_merges_transitively() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 150, 0, 250, 100),
            ("P1", "P1:0002", 300, 0, 400, 100),
        ]
    )
    # A-B gap 50, B-C gap 50, A-C gap 200; buffer 30 expands gaps to meet at 60.
    units = group_load_units(gdf, 30)
    assert ids(units) == [("P1", ("P1:0000", "P1:0001", "P1:0002"))]


def test_chain_ends_do_not_overlap_directly() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 150, 0, 250, 100),
            ("P1", "P1:0002", 300, 0, 400, 100),
        ]
    )
    assert len(group_load_units(gdf, 10)) == 3


def test_identical_extents_in_two_projects_stay_separate() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P2", "P2:0000", 0, 0, 100, 100),
        ]
    )
    units = group_load_units(gdf, 100)
    assert ids(units) == [("P1", ("P1:0000",)), ("P2", ("P2:0000",))]


def test_buffer_threshold_with_100m_gap() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 200, 0, 300, 100),
        ]
    )
    # Expanded boxes touch at buffer 50. The margin of 0.5 m keeps the cases clear of
    # float noise from the 3577 -> 7844 -> 3577 round trip.
    assert len(group_load_units(gdf, 0)) == 2
    assert len(group_load_units(gdf, 49.5)) == 2
    assert len(group_load_units(gdf, 50.5)) == 1


def test_overlapping_parcels_merge_at_zero_buffer() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 50, 50, 150, 150),
        ]
    )
    assert len(group_load_units(gdf, 0)) == 1


@pytest.mark.parametrize("bad", [-1.0, math.nan, math.inf])
def test_invalid_buffer_raises(bad: float) -> None:
    gdf = parcels([("P1", "P1:0000", 0, 0, 100, 100)])
    with pytest.raises(ValueError, match="buffer_m"):
        group_load_units(gdf, bad)


def test_duplicate_parcel_ids_raise() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0000", 500, 0, 600, 100),
        ]
    )
    with pytest.raises(ValueError, match="unique"):
        group_load_units(gdf, 0)


def test_missing_column_raises() -> None:
    gdf = parcels([("P1", "P1:0000", 0, 0, 100, 100)]).drop(columns=["parcel_id"])
    with pytest.raises(ValueError, match="parcel_id"):
        group_load_units(gdf, 0)


def test_null_and_empty_geometry_raise() -> None:
    gdf = parcels([("P1", "P1:0000", 0, 0, 100, 100), ("P1", "P1:0001", 500, 0, 600, 100)])
    with_null = gdf.copy()
    with_null.loc[1, "geometry"] = None
    with pytest.raises(ValueError, match="geometry"):
        group_load_units(with_null, 0)
    with_empty = gdf.copy()
    with_empty.loc[1, "geometry"] = Polygon()
    with pytest.raises(ValueError, match="geometry"):
        group_load_units(with_empty, 0)


def _brute_force(
    rects: list[tuple[str, str, float, float, float, float]], buffer_m: float
) -> list[tuple[str, tuple[str, ...]]]:
    """Quadratic expanded-box overlap and connected components, from the 3577 rectangles."""
    n = len(rects)
    adjacent: list[set[int]] = [set() for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            a, b = rects[i], rects[j]
            if a[0] != b[0]:
                continue
            gap_x = max(b[2] - a[4], a[2] - b[4])  # positive when apart, negative when overlapping
            gap_y = max(b[3] - a[5], a[3] - b[5])
            if gap_x <= 2 * buffer_m and gap_y <= 2 * buffer_m:
                adjacent[i].add(j)
                adjacent[j].add(i)
    seen: set[int] = set()
    out: list[tuple[str, tuple[str, ...]]] = []
    for start in range(n):
        if start in seen:
            continue
        stack = [start]
        component: list[int] = []
        seen.add(start)
        while stack:
            k = stack.pop()
            component.append(k)
            for m in adjacent[k]:
                if m not in seen:
                    seen.add(m)
                    stack.append(m)
        out.append((rects[start][0], tuple(sorted(rects[k][1] for k in component))))
    return sorted(out, key=lambda item: (item[0], item[1][0]))


def _near_threshold(a: Row, b: Row, buffer_m: float) -> bool:
    gap_x = max(b[2] - a[4], a[2] - b[4])
    gap_y = max(b[3] - a[5], a[3] - b[5])
    limit = 2 * buffer_m
    return abs(gap_x - limit) < 0.01 or abs(gap_y - limit) < 0.01


@pytest.mark.parametrize("seed", range(20))
def test_grouping_matches_brute_force(seed: int) -> None:
    rng = np.random.default_rng(seed)
    n = int(rng.integers(12, 41))
    buffer_m = float(rng.choice([0, 25, 100]))
    rows: list[Row] = []
    counts = {"A": 0, "B": 0, "C": 0}
    while len(rows) < n:
        project = str(rng.choice(["A", "B", "C"]))
        w, h = rng.uniform(50, 800, size=2)
        x = rng.uniform(0, 5000 - w)
        y = rng.uniform(0, 5000 - h)
        candidate: Row = (project, "", x, y, x + w, y + h)
        same = [r for r in rows if r[0] == project]
        if any(_near_threshold(candidate, other, buffer_m) for other in same):
            continue
        pid = f"{project}:{counts[project]:04d}"
        counts[project] += 1
        rows.append((project, pid, x, y, x + w, y + h))

    units = group_load_units(parcels(rows), buffer_m)

    all_ids = [pid for u in units for pid in u.parcel_ids]
    assert sorted(all_ids) == sorted(r[1] for r in rows)
    assert len(all_ids) == len(set(all_ids))
    for unit in units:
        assert all(pid.startswith(f"{unit.project_id}:") for pid in unit.parcel_ids)
    assert ids(units) == _brute_force(rows, buffer_m)


def test_bbox_is_unbuffered_union_in_3577() -> None:
    gdf = parcels([("P1", "P1:0000", 0, 0, 1000, 600)])
    (unit,) = group_load_units(gdf, 250)
    expected = (X0, Y0, X0 + 1000.0, Y0 + 600.0)
    assert unit.bbox == pytest.approx(expected, abs=0.01)
    assert unit.crs_epsg == 3577
    assert unit.units == "metre"


def test_bbox_of_two_parcel_union() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 100, 100),
            ("P1", "P1:0001", 150, -40, 400, 60),
        ]
    )
    (unit,) = group_load_units(gdf, 30)
    expected = (X0 + 0.0, Y0 - 40.0, X0 + 400.0, Y0 + 100.0)
    assert unit.bbox == pytest.approx(expected, abs=0.01)


def test_union_geometry_is_in_3577() -> None:
    gdf = parcels(
        [
            ("P1", "P1:0000", 0, 0, 1000, 1000),
            ("P1", "P1:0001", 5000, 0, 6000, 1000),
        ]
    )
    units = group_load_units(gdf, 0)
    assert [u.geometry.area for u in units] == pytest.approx([1_000_000.0, 1_000_000.0], abs=0.01)
    overlapping = parcels(
        [
            ("P1", "P1:0000", 0, 0, 1000, 1000),
            ("P1", "P1:0001", 500, 0, 1500, 1000),
        ]
    )
    (merged,) = group_load_units(overlapping, 0)
    assert merged.geometry.area == pytest.approx(1_500_000.0, abs=0.01)


def test_wrong_or_missing_crs_raises() -> None:
    base = parcels([("P1", "P1:0000", 0, 0, 100, 100)])
    with pytest.raises(ValueError, match="expected EPSG:7844"):
        group_load_units(base.to_crs(epsg=3577), 0)
    with pytest.raises(ValueError, match="expected EPSG:7844"):
        group_load_units(base.to_crs(epsg=4326), 0)
    with pytest.raises(ValueError, match="CRS is missing"):
        group_load_units(base.set_crs(None, allow_override=True), 0)


def test_input_row_order_does_not_matter() -> None:
    rows: list[Row] = [
        ("P2", "P2:0000", 0, 0, 100, 100),
        ("P1", "P1:0002", 600, 0, 700, 100),
        ("P1", "P1:0000", 0, 0, 100, 100),
        ("P1", "P1:0001", 150, 0, 250, 100),
        ("P2", "P2:0001", 120, 0, 220, 100),
    ]
    expected = ids(group_load_units(parcels(rows), 40))
    for perm in itertools.permutations(range(len(rows))):
        shuffled = [rows[i] for i in perm]
        got = group_load_units(parcels(shuffled), 40)
        assert ids(got) == expected
        for unit in got:
            assert list(unit.parcel_ids) == sorted(unit.parcel_ids)
    assert expected == [
        ("P1", ("P1:0000", "P1:0001")),
        ("P1", ("P1:0002",)),
        ("P2", ("P2:0000", "P2:0001")),
    ]


def _geographic(geoms: list[Polygon | MultiPolygon], projects: list[str]) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"project_id": projects}, geometry=geoms, crs="EPSG:7844")


def test_explode_parcels_ids_and_crs() -> None:
    part_a = Polygon([(130, -30), (130.01, -30), (130.01, -30.01)])
    part_b = Polygon([(131, -30), (131.01, -30), (131.01, -30.01)])
    single = Polygon([(132, -30), (132.01, -30), (132.01, -30.01)])
    gdf = _geographic([MultiPolygon([part_a, part_b]), single], ["P1", "P2"])
    out = explode_parcels(gdf)
    assert list(out.columns) == ["project_id", "parcel_id", "geometry"]
    assert out["parcel_id"].tolist() == ["P1:0000", "P1:0001", "P2:0000"]
    assert out.crs is not None and out.crs.to_epsg() == 7844
    assert out.geometry.iloc[0].equals(part_a)
    assert out.geometry.iloc[1].equals(part_b)


def test_explode_parcels_rejects_other_crs_and_bad_geometry() -> None:
    part = Polygon([(130, -30), (130.01, -30), (130.01, -30.01)])
    gdf = _geographic([part], ["P1"])
    with pytest.raises(ValueError, match="expected EPSG:7844"):
        explode_parcels(gdf.to_crs(epsg=3577))
    with pytest.raises(ValueError, match="geometry"):
        explode_parcels(_geographic([Polygon()], ["P1"]))
    with pytest.raises(ValueError, match="geometry"):
        explode_parcels(_geographic([None], ["P1"]))  # type: ignore[list-item]


def test_explode_parcels_drops_line_parts_from_repaired_spike() -> None:
    spiked = Polygon([(130, -30), (130.01, -30), (130.01, -30.01), (130.01, -29.9), (130, -30.01)])
    gdf = _geographic([spiked], ["P1"])
    assert not gdf.geometry.is_valid.iloc[0]
    repaired = repair_geometries(gdf)
    assert any(g.geom_type != "Polygon" for g in shapely.get_parts(repaired.geometry.iloc[0]))
    out = explode_parcels(repaired)
    assert set(out.geometry.geom_type) == {"Polygon"}
    assert out["parcel_id"].tolist() == [f"P1:{i:04d}" for i in range(len(out))]
    assert group_load_units(out, 0)[0].geometry.geom_type in {"Polygon", "MultiPolygon"}


def test_explode_parcels_raises_when_project_has_no_polygon_part() -> None:
    line = shapely.LineString([(130, -30), (130.01, -30.01)])
    with pytest.raises(ValueError, match="no polygon part"):
        explode_parcels(_geographic([line], ["P1"]))  # type: ignore[list-item]


def test_null_project_id_raises_in_both_functions() -> None:
    gdf = parcels([("P1", "a", 0, 0, 100, 100), ("P1", "b", 500, 0, 600, 100)])
    gdf["project_id"] = ["P1", None]
    with pytest.raises(ValueError, match="project_id"):
        group_load_units(gdf, 0)
    with pytest.raises(ValueError, match="project_id"):
        explode_parcels(gdf)


def test_fixture_boundaries_group_into_units(tmp_path: Path) -> None:
    zip_path = write_boundary_zip(tmp_path / "a.zip")
    gdf = read_boundaries(zip_path)
    exploded = explode_parcels(gdf)
    units = group_load_units(exploded, 100)
    all_ids = [pid for u in units for pid in u.parcel_ids]
    assert sorted(all_ids) == sorted(exploded["parcel_id"])
    assert len(all_ids) == len(set(all_ids))
    project_of = dict(zip(exploded["parcel_id"], exploded["project_id"], strict=True))
    for unit in units:
        assert {project_of[pid] for pid in unit.parcel_ids} == {unit.project_id}
    assert gdf["project_id"].nunique() <= len(units) <= len(exploded)
    assert shapely.is_valid(units[0].geometry)
