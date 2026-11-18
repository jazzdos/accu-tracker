"""Checks on the invented WA Offsets Register fixture (ArcGIS service pages, two snapshots)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from types import ModuleType
from typing import Any, Final, NamedTuple

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import pytest
import shapely
from geoframe.crs import expect_epsg
from shapely.geometry import LineString

from tests.fixture_root import boundary_frame

HERE: Final = Path(__file__).resolve().parent
OFFSETS_DIR: Final = HERE / "fixtures" / "offsets"
BUILDER: Final = OFFSETS_DIR / "make_offsets_fixture.py"
README: Final = OFFSETS_DIR / "README.md"

SNAPSHOT_1: Final = "2026-10-15"
SNAPSHOT_2: Final = "2026-11-15"
SNAPSHOTS: Final = (SNAPSHOT_1, SNAPSHOT_2)
EPSG: Final = 7844
BLANK: Final = " "
PART_IV: Final = "EP Act Environmental Impact Assessment (Part IV)"

FIELD_NAMES: Final = tuple(
    (
        "objectid id p_id p_number p_name p_status p_p_status p_version p_propnent p_location "
        "p_bioreg p_ass_crt p_rimpact p_off_con p_s_proc p_area d_id d_date d_mstmtno o_con_st "
        "o_id o_type o_rationle o_sec_arg o_loc_id o_loc_text o_area o_bioreg o_gov_argmt "
        "o_del_agent"
    ).split()
)
assert len(FIELD_NAMES) == 30

ROW_IDENTIFIERS: Final = ("objectid", "id")

type Page = dict[str, Any]
type Feature = dict[str, Any]


class PolygonRow(NamedTuple):
    attributes: dict[str, Any]
    rings: list[list[list[float]]]


def _load_builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_offsets_fixture", BUILDER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _page_paths(snapshot: str) -> list[Path]:
    return sorted((OFFSETS_DIR / snapshot).glob("page-*.json"))


def _pages(snapshot: str) -> list[Page]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in _page_paths(snapshot)]


def _features(snapshot: str) -> list[Feature]:
    return [feature for page in _pages(snapshot) for feature in page["features"]]


def _rows_by_offset(snapshot: str) -> dict[str, list[PolygonRow]]:
    """Group the polygon rows of a snapshot by o_id, in file order."""
    grouped: dict[str, list[PolygonRow]] = defaultdict(list)
    for feature in _features(snapshot):
        attributes = feature["attributes"]
        grouped[attributes["o_id"]].append(PolygonRow(attributes, feature["geometry"]["rings"]))
    return dict(grouped)


def _without_identifiers(attributes: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in attributes.items() if key not in ROW_IDENTIFIERS}


def _polygons(snapshot: str) -> gpd.GeoDataFrame:
    frames = [pyogrio.read_dataframe(path) for path in _page_paths(snapshot)]
    return gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=frames[0].crs)


@pytest.mark.parametrize("snapshot", SNAPSHOTS)
def test_layout_has_count_and_numbered_pages_matching_feature_total(snapshot: str) -> None:
    folder = OFFSETS_DIR / snapshot
    names = sorted(path.name for path in folder.iterdir())
    assert "count.json" in names
    pages = [name for name in names if name != "count.json"]
    assert pages == [f"page-{number:04d}.json" for number in range(1, len(pages) + 1)]
    count = json.loads((folder / "count.json").read_text(encoding="utf-8"))["count"]
    assert count == len(_features(snapshot))


def test_layout_snapshot_1_has_a_truncated_first_page() -> None:
    pages = _pages(SNAPSHOT_1)
    assert len(pages) >= 2
    assert pages[0]["exceededTransferLimit"] is True


@pytest.mark.parametrize("snapshot", SNAPSHOTS)
def test_pages_have_the_service_field_list_and_feature_shape(snapshot: str) -> None:
    for page in _pages(snapshot):
        assert page["spatialReference"]["wkid"] == EPSG
        assert page["geometryType"] == "esriGeometryPolygon"
        assert tuple(field["name"] for field in page["fields"]) == FIELD_NAMES
        for field in page["fields"]:
            if field["name"] == "objectid":
                assert field["type"] == "esriFieldTypeOID"
            elif field["name"] == "id":
                assert field["type"] == "esriFieldTypeInteger"
            else:
                assert field["type"] == "esriFieldTypeString"
                assert field["length"] == 255
        for feature in page["features"]:
            assert sorted(feature) == ["attributes", "geometry"]
            assert tuple(feature["attributes"]) == FIELD_NAMES
            assert list(feature["geometry"]) == ["rings"]


@pytest.mark.parametrize("snapshot", SNAPSHOTS)
def test_pyogrio_reads_each_page_as_esrijson_polygons_in_epsg_7844(snapshot: str) -> None:
    for path in _page_paths(snapshot):
        assert pyogrio.read_info(path)["driver"] == "ESRIJSON"
        frame = pyogrio.read_dataframe(path)
        features = json.loads(path.read_text(encoding="utf-8"))["features"]
        assert len(frame) == len(features)
        assert (frame.geom_type == "Polygon").all()
        assert frame.crs is not None
        expect_epsg(frame.crs, EPSG)


def test_snapshot_1_attribute_roles_are_set_by_offset_id() -> None:
    grouped = _rows_by_offset(SNAPSHOT_1)
    assert len(grouped) >= 8
    assert len({row.attributes["p_id"] for rows in grouped.values() for row in rows}) >= 5

    assert len(grouped["900001"]) == 3
    assert grouped["900002"][0].attributes["o_type"] == "'Restoration,Onground management'"
    assert grouped["900003"][0].attributes["o_type"] == "'Offset funds'"
    assert len(grouped["900003"]) == 2
    assert grouped["900004"][0].attributes["o_type"] == "'Offset funds,Onground management'"
    assert grouped["900006"][0].attributes["d_date"] == "2100-01-01"
    assert grouped["900007"][0].attributes["o_area"] == BLANK

    part_iv = {
        o_id
        for o_id, rows in grouped.items()
        for row in rows
        if row.attributes["p_s_proc"] == PART_IV
    }
    assert part_iv == {"900005"}
    assert all(row.attributes["d_mstmtno"] != BLANK for row in grouped["900005"])
    assert all(
        row.attributes["d_mstmtno"] == BLANK
        for rows in grouped.values()
        for row in rows
        if row.attributes["p_s_proc"] != PART_IV
    )

    impacts = {
        o_id: {row.attributes["p_rimpact"] for row in rows} for o_id, rows in grouped.items()
    }
    assert len(impacts["900009"]) == 2
    assert {o_id for o_id, values in impacts.items() if len(values) != 1} == {"900009"}


def test_snapshot_1_bioregion_and_criterion_values_are_quoted_as_the_service_sends_them() -> None:
    grouped = _rows_by_offset(SNAPSHOT_1)

    def values(offset_id: str, name: str) -> set[str]:
        return {row.attributes[name] for row in grouped[offset_id]}

    assert values("900002", "o_bioreg") == {"'Swan Coastal Plain'"}
    assert values("900002", "p_bioreg") == {"'Swan Coastal Plain'"}
    for offset_id in ("900003", "900004"):
        assert values(offset_id, "o_bioreg") == {"'Avon Wheatbelt,Mallee'"}
        assert values(offset_id, "p_bioreg") == {"'Avon Wheatbelt,Mallee'"}
    for name in ("o_bioreg", "p_bioreg", "p_ass_crt"):
        assert values("900010", name) == {"''"}
    for offset_id in ("900001", "900002", "900003", "900004", "900005"):
        assert values(offset_id, "p_ass_crt") == {"'Fixture assessment criterion'"}
    for offset_id in ("900006", "900007"):
        assert values(offset_id, "p_ass_crt") == {"'Fixture criterion, with a comma'"}
    for offset_id in ("900008", "900009"):
        assert values(offset_id, "p_ass_crt") == {"Fixture assessment criterion"}

    for feature in _features(SNAPSHOT_1):
        for name in ("o_bioreg", "p_bioreg"):
            value = feature["attributes"][name]
            assert value.startswith("'")
            assert value.endswith("'")


def test_snapshot_1_value_conventions_hold_on_every_row() -> None:
    for feature in _features(SNAPSHOT_1):
        attributes = feature["attributes"]
        o_type = attributes["o_type"]
        assert o_type.startswith("'")
        assert o_type.endswith("'")
        assert not o_type.startswith("''")
        assert not o_type.endswith("''")
        assert attributes["p_version"] == BLANK
        assert attributes["o_loc_id"] == BLANK


def test_snapshot_1_geometry_roles_one_invalid_one_project_hit() -> None:
    polygons = _polygons(SNAPSHOT_1)
    expect_epsg(polygons.crs, EPSG)
    assert polygons.loc[~polygons.geometry.is_valid, "o_id"].tolist() == ["900008"]
    bow_tie = polygons.loc[polygons["o_id"] == "900008", "geometry"].iloc[0]
    assert len(bow_tie.interiors) == 0
    assert not LineString(bow_tie.exterior.coords).is_simple

    boundaries = boundary_frame()
    expect_epsg(boundaries.crs, EPSG)
    # The invalid polygon cannot be dissolved safely, so it is checked on its own row.
    assert (
        not polygons.loc[polygons["o_id"] == "900008", "geometry"]
        .intersects(boundaries.geometry.union_all())
        .any()
    )
    dissolved = polygons.loc[polygons.geometry.is_valid].dissolve(by="o_id")[["geometry"]]
    hits = gpd.sjoin(dissolved, boundaries[["PROJ_ID", "geometry"]], predicate="intersects")
    assert hits.index.unique().tolist() == ["900001"]
    assert hits["PROJ_ID"].tolist() == ["ERF101365"]
    assert "900010" in dissolved.index
    assert "900010" not in hits.index


def test_readme_names_each_offset_id_and_the_intersected_project() -> None:
    text = README.read_text(encoding="utf-8")
    for offset_id in range(900001, 900012):
        assert str(offset_id) in text
    assert "ERF101365" in text


def test_snapshot_2_membership_and_attribute_changes_match_the_scenario() -> None:
    first, second = _rows_by_offset(SNAPSHOT_1), _rows_by_offset(SNAPSHOT_2)
    assert set(second) - set(first) == {"900011"}
    assert set(first) - set(second) == {"900007"}

    changes: set[tuple[str, str, Any, Any]] = set()
    for o_id in set(first) & set(second):
        assert len(first[o_id]) == len(second[o_id])
        for old_row, new_row in zip(first[o_id], second[o_id], strict=True):
            old = _without_identifiers(old_row.attributes)
            new = _without_identifiers(new_row.attributes)
            assert list(old) == list(new)
            changes |= {(o_id, key, old[key], new[key]) for key in old if old[key] != new[key]}
    assert changes == {("900002", "o_con_st", "Current", "Complete")}


def test_snapshot_2_rings_are_identical_except_for_two_offsets() -> None:
    first, second = _rows_by_offset(SNAPSHOT_1), _rows_by_offset(SNAPSHOT_2)
    for o_id in sorted((set(first) & set(second)) - {"900003", "900005"}):
        assert [row.rings for row in first[o_id]] == [row.rings for row in second[o_id]], o_id


def test_snapshot_2_moves_exactly_one_vertex_of_offset_900003() -> None:
    first, second = _rows_by_offset(SNAPSHOT_1), _rows_by_offset(SNAPSHOT_2)
    shifts: list[float] = []
    for old_row, new_row in zip(first["900003"], second["900003"], strict=True):
        old_vertices, new_vertices = np.array(old_row.rings[0]), np.array(new_row.rings[0])
        assert old_vertices.shape == new_vertices.shape
        shift = np.abs(old_vertices - new_vertices).max(axis=1)
        shifts.extend(shift[shift > 0].tolist())
    assert len(shifts) == 1
    assert 0.00001 < shifts[0] < 0.001


def test_snapshot_2_offset_900005_differs_only_by_rotation_and_sub_grid_noise() -> None:
    first, second = _rows_by_offset(SNAPSHOT_1), _rows_by_offset(SNAPSHOT_2)
    old_ring, new_ring = (
        np.array(first["900005"][0].rings[0]),
        np.array(second["900005"][0].rings[0]),
    )
    assert old_ring.shape == new_ring.shape
    assert not np.array_equal(old_ring[0], new_ring[0])

    old_open, new_open = old_ring[:-1], new_ring[:-1]
    start = int(np.abs(old_open - new_open[0]).max(axis=1).argmin())
    assert start != 0
    difference = np.abs(np.roll(new_open, start, axis=0) - old_open)
    assert difference.max() > 0
    assert difference.max() <= 0.000000000002

    old_shape, new_shape = shapely.Polygon(old_ring), shapely.Polygon(new_ring)
    assert not shapely.equals_exact(old_shape, new_shape, 0)
    old_fingerprint, new_fingerprint = (
        shapely.normalize(shapely.set_precision(shape, 1e-7)) for shape in (old_shape, new_shape)
    )
    assert shapely.equals_exact(old_fingerprint, new_fingerprint, 0)


@pytest.mark.parametrize("column", ROW_IDENTIFIERS)
def test_row_identifiers_are_disjoint_between_snapshots(column: str) -> None:
    first = {feature["attributes"][column] for feature in _features(SNAPSHOT_1)}
    second = {feature["attributes"][column] for feature in _features(SNAPSHOT_2)}
    assert first.isdisjoint(second)


@pytest.mark.parametrize("snapshot", SNAPSHOTS)
def test_values_are_invented_names_ids_and_wa_coordinates(snapshot: str) -> None:
    for feature in _features(snapshot):
        attributes = feature["attributes"]
        assert attributes["p_name"].startswith("Fixture ")
        assert int(attributes["o_id"]) >= 900001
        for ring in feature["geometry"]["rings"]:
            for longitude, latitude in ring:
                assert 112 <= longitude <= 129
                assert -36 <= latitude <= -13


def test_rebuild_reproduces_both_snapshot_folders_byte_for_byte(tmp_path: Path) -> None:
    rebuilt = _load_builder().build(tmp_path)
    for snapshot in SNAPSHOTS:
        original = OFFSETS_DIR / snapshot
        again = rebuilt / snapshot
        original_files = sorted(path.relative_to(original) for path in original.rglob("*"))
        assert sorted(path.relative_to(again) for path in again.rglob("*")) == original_files
        for relative in original_files:
            assert (again / relative).read_bytes() == (original / relative).read_bytes(), relative


def test_only_synthetic_files_in_fixture_dir() -> None:
    expected_top = sorted(
        [
            SNAPSHOT_1,
            SNAPSHOT_2,
            "README.md",
            "make_offsets_fixture.py",
            "offset_vegetation_trend.csv",
        ]
    )
    present = sorted(path.name for path in OFFSETS_DIR.iterdir() if path.name != "__pycache__")
    assert present == expected_top

    expected_files = sorted(
        ["README.md", "make_offsets_fixture.py", "offset_vegetation_trend.csv"]
        + [
            f"{snapshot}/{name}"
            for snapshot in SNAPSHOTS
            for name in ("count.json", "page-0001.json", "page-0002.json")
        ]
    )
    git_dir = subprocess.run(
        ["git", "rev-parse", "--git-dir"],
        cwd=OFFSETS_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    if git_dir.returncode != 0:
        pytest.skip("not inside a git checkout")
    # Tracked, or added but not yet committed, and never ignored: an ignored file would not reach
    # a commit.
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", "."],
        cwd=OFFSETS_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    files = [line for line in listed.stdout.splitlines() if "__pycache__" not in line]
    assert sorted(files) == expected_files


def test_readme_states_the_fixture_is_invented_and_holds_no_real_record() -> None:
    text = README.read_text(encoding="utf-8")
    assert "This fixture is invented." in text
    assert "holds no real WA Offsets Register record" in text
