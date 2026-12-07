"""The offset-points and wa-boundary export files and their source gate."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import geopandas
import pyproj
import pytest
import shapely
from geoframe.crs import expect_epsg
from shapely.geometry import shape

from accu_tracker import preflip
from accu_tracker.abs_states import ABS_STATES_SOURCE, read_wa_boundary
from accu_tracker.config import Paths
from accu_tracker.export import (
    ABS_ATTRIBUTION,
    ABS_LICENCE,
    OPTIONAL_TABLES,
    REQUIRED_TABLE_SOURCES,
    SIMPLIFY_TOLERANCE,
    TABLE_SOURCES,
    ExportRefused,
    _offset_order,
    abs_states_redistributable,
    check_redistributable,
    run_export,
    wa_boundary_skip_reason,
)
from accu_tracker.offsets import OFFSETS_SOURCE
from tests.test_export import (
    ABS_AS_OF,
    OFFSET_LOGICALS,
    OFFSETS_AS_OF,
    export_offsets,
    exported_json,
    mart_rows,
    offsets_paths,  # noqa: F401  (fixture)
    offsets_sources,
)

SKIP_PREFIX = "wa-boundary skipped: "


def stored_polygons(paths: Paths) -> dict[str, Any]:
    gdf = geopandas.read_parquet(
        paths.offsets_geometry_parquet(OFFSETS_AS_OF), columns=["offset_id", "geometry"]
    )
    expect_epsg(gdf.crs, 7844)
    return {
        offset_id: geometry.union_all() if hasattr(geometry, "union_all") else geometry
        for offset_id, geometry in zip(gdf["offset_id"], gdf.geometry, strict=True)
    }


def test_manifest_entries_match_files(offsets_paths: Paths, tmp_path: Path) -> None:  # noqa: F811
    manifest = export_offsets(offsets_paths, tmp_path)
    assert manifest["skipped"] == {}
    for logical in ("offset-points", "wa-boundary"):
        entry = manifest["files"][logical]
        written = offsets_paths.export_dir / entry["file"]
        digest = hashlib.sha256(written.read_bytes()).hexdigest()
        assert entry["sha256"] == digest
        assert entry["file"] == f"{logical}-{digest[:8]}.geojson"
        collection = exported_json(offsets_paths, manifest, logical)
        assert collection["type"] == "FeatureCollection"
        assert entry["rows"] == len(collection["features"]) > 0
        assert entry["source_crs"] == "EPSG:7844"
        assert entry["target_crs"] == "EPSG:4326"
        assert entry["transformation"]
    points = manifest["files"]["offset-points"]
    assert points["offsets_as_of"] == OFFSETS_AS_OF
    assert "point_on_surface" in points["point_method"]
    assert points["licence"] == "CC BY-NC 4.0"


def test_offset_points_match_the_offsets_file(offsets_paths: Paths, tmp_path: Path) -> None:  # noqa: F811
    manifest = export_offsets(offsets_paths, tmp_path)
    offsets = exported_json(offsets_paths, manifest, "offsets")["features"]
    points = exported_json(offsets_paths, manifest, "offset-points")["features"]
    ids = [f["properties"]["offset_id"] for f in points]
    assert ids == [f["properties"]["offset_id"] for f in offsets]
    assert len(ids) == len(set(ids))
    assert ids == sorted(ids, key=_offset_order)
    # The fixture's fund-only offset 900003 has a stored polygon, so it gets a point like the
    # offsets file; an offset with no stored polygon gets none.
    summary_ids = {
        row[0]
        for row in mart_rows(
            offsets_paths, "select offset_id from marts.fct_offset_vegetation_summary"
        )
    }
    assert set(ids) == summary_ids & set(stored_polygons(offsets_paths))
    trend_class = {f["properties"]["offset_id"]: f["properties"]["trend_class"] for f in offsets}
    for feature in points:
        assert feature["geometry"]["type"] == "Point"
        assert set(feature["properties"]) == {"offset_id", "trend_class"}
        offset_id = feature["properties"]["offset_id"]
        assert feature["properties"]["trend_class"] == trend_class[offset_id]


def test_each_offset_point_lies_inside_its_stored_polygon(
    offsets_paths: Paths,  # noqa: F811
    tmp_path: Path,
) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    points = exported_json(offsets_paths, manifest, "offset-points")["features"]
    polygons = stored_polygons(offsets_paths)
    back = pyproj.Transformer.from_crs(4326, 7844, always_xy=True)
    assert points
    for feature in points:
        lon, lat = feature["geometry"]["coordinates"]
        x, y = back.transform(lon, lat)
        polygon = polygons[feature["properties"]["offset_id"]]
        assert polygon.covers(shapely.Point(x, y))


def test_offset_emptied_by_rounding_is_missing_from_both_files(
    offsets_paths: Paths,  # noqa: F811
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    baseline = export_offsets(offsets_paths, tmp_path)
    before = exported_json(offsets_paths, baseline, "offsets")["features"]
    parquet = offsets_paths.offsets_geometry_parquet(OFFSETS_AS_OF)
    stored = geopandas.read_parquet(parquet)
    expect_epsg(stored.crs, 7844)
    stored_ids = set(stored["offset_id"])
    chosen = next(
        f["properties"]["offset_id"] for f in before if f["properties"]["offset_id"] in stored_ids
    )
    sliver = shapely.geometry.Polygon([(120, -30), (120.0000001, -30), (120.0000001, -29.9999999)])
    stored.loc[stored["offset_id"] == chosen, "geometry"] = sliver
    stored.to_parquet(parquet)
    with caplog.at_level("WARNING", logger="accu_tracker.export"):
        manifest = export_offsets(offsets_paths, tmp_path)
    offsets = exported_json(offsets_paths, manifest, "offsets")["features"]
    points = exported_json(offsets_paths, manifest, "offset-points")["features"]
    offsets_ids = [f["properties"]["offset_id"] for f in offsets]
    point_ids = [f["properties"]["offset_id"] for f in points]
    assert chosen not in offsets_ids
    assert chosen not in point_ids
    assert point_ids == offsets_ids
    assert point_ids == sorted(point_ids, key=_offset_order)
    assert len(offsets_ids) == len(before) - 1
    assert len(point_ids) == len(before) - 1
    assert any(
        "dropped from offsets" in r.getMessage() and chosen in r.getMessage()
        for r in caplog.records
    )
    trend_class = {f["properties"]["offset_id"]: f["properties"]["trend_class"] for f in offsets}
    for feature in points:
        offset_id = feature["properties"]["offset_id"]
        assert feature["properties"]["trend_class"] == trend_class[offset_id]


def test_wa_boundary_feature(offsets_paths: Paths, tmp_path: Path) -> None:  # noqa: F811
    manifest = export_offsets(offsets_paths, tmp_path)
    features = exported_json(offsets_paths, manifest, "wa-boundary")["features"]
    assert len(features) == 1
    geometry = shape(features[0]["geometry"])
    assert geometry.geom_type in ("Polygon", "MultiPolygon")
    assert geometry.is_valid
    west, south, east, north = geometry.bounds
    assert 112.9 <= west and east <= 129.0
    assert -35.2 <= south and north <= -13.7
    assert features[0]["properties"] == {"state_code": "5", "state_name": "Western Australia"}
    snapshot = offsets_paths.abs_states_snapshots()[-1][1]
    stored = read_wa_boundary(snapshot).geometry.iloc[0]
    stored = stored.simplify(SIMPLIFY_TOLERANCE, preserve_topology=True)
    difference = geometry.symmetric_difference(stored).area
    assert difference / stored.area < 1e-6
    entry = manifest["files"]["wa-boundary"]
    assert entry["licence"] == ABS_LICENCE == "CC BY 4.0"
    assert entry["attribution"] == ABS_ATTRIBUTION
    assert entry["boundary_as_of"] == ABS_AS_OF
    assert entry["simplify_tolerance"] == SIMPLIFY_TOLERANCE
    assert entry["simplify_unit"] == "degree"
    assert entry["simplify_crs"] == "EPSG:7844"


def test_abs_attribution_text() -> None:
    for phrase in (
        "Based on Australian Bureau of Statistics data (CC BY 4.0)",
        "Australian Statistical Geography Standard (ASGS) Edition 3, 2021",
        "https://creativecommons.org/licenses/by/4.0/",
        "Western Australia was selected, simplified and reprojected",
    ):
        assert phrase in ABS_ATTRIBUTION


@pytest.mark.parametrize("row", ["false", None], ids=["false", "missing"])
def test_wa_boundary_skipped_when_abs_row_not_true(
    offsets_paths: Paths,  # noqa: F811
    tmp_path: Path,
    row: str | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = run_export(offsets_paths, offsets_sources(tmp_path, abs_states=row))
    assert "wa-boundary" not in manifest["files"]
    assert "offset-points" in manifest["files"]
    assert set(manifest["files"]) >= set(OFFSET_LOGICALS)
    reason = manifest["skipped"]["wa-boundary"]
    assert reason.startswith(SKIP_PREFIX)
    assert ABS_STATES_SOURCE in reason
    if row is not None:
        assert "redistribute_public" in reason
    assert "/" not in reason.replace("redistribute_public", "")
    assert str(tmp_path) not in reason
    assert "offsets" not in manifest["skipped"]
    assert not [f for f in offsets_paths.export_dir.iterdir() if "wa-boundary" in f.name]
    out = capsys.readouterr().out
    assert SKIP_PREFIX in out


def test_wa_boundary_skipped_without_a_raw_snapshot(
    offsets_paths: Paths,  # noqa: F811
    tmp_path: Path,
) -> None:
    shutil.rmtree(offsets_paths.abs_states_dir)
    manifest = run_export(offsets_paths, offsets_sources(tmp_path))
    assert "wa-boundary" not in manifest["files"]
    assert "offset-points" in manifest["files"]
    reason = manifest["skipped"]["wa-boundary"]
    assert reason.startswith(SKIP_PREFIX)
    assert "ingest abs-states" in reason
    assert str(tmp_path) not in reason


def test_skip_reason_function(offsets_paths: Paths, tmp_path: Path) -> None:  # noqa: F811
    good = offsets_sources(tmp_path)
    assert abs_states_redistributable(good) is True
    assert wa_boundary_skip_reason(good, offsets_paths) is None
    (tmp_path / "bad").mkdir()
    bad_md = offsets_sources(tmp_path / "bad", abs_states="false")
    assert abs_states_redistributable(bad_md) is False
    full = wa_boundary_skip_reason(bad_md, offsets_paths)
    public = wa_boundary_skip_reason(bad_md, offsets_paths, public=True)
    assert full is not None
    assert public is not None
    assert str(bad_md) in full
    assert str(bad_md) not in public
    assert public.endswith("set redistribute_public to true in SOURCES.md")


def test_gate_names_the_abs_source(tmp_path: Path) -> None:
    tables = {"wa-boundary": TABLE_SOURCES["wa-boundary"]}
    with pytest.raises(ExportRefused, match="ABS ASGS 2021 states"):
        check_redistributable(offsets_sources(tmp_path, abs_states="false"), tables)
    (tmp_path / "missing").mkdir()
    with pytest.raises(ExportRefused, match="has no row"):
        check_redistributable(offsets_sources(tmp_path / "missing", abs_states=None), tables)
    (tmp_path / "ok").mkdir()
    check_redistributable(offsets_sources(tmp_path / "ok"), tables)


def test_table_sources_registration() -> None:
    assert TABLE_SOURCES["offset-points"] == (OFFSETS_SOURCE, TABLE_SOURCES["offsets"][1])
    assert TABLE_SOURCES["wa-boundary"] == (ABS_STATES_SOURCE,)
    for logical in ("offset-points", "wa-boundary"):
        assert logical in OPTIONAL_TABLES
        assert logical not in REQUIRED_TABLE_SOURCES


def test_export_is_deterministic(offsets_paths: Paths, tmp_path: Path) -> None:  # noqa: F811
    first = export_offsets(offsets_paths, tmp_path)
    second = export_offsets(offsets_paths, tmp_path)
    for logical in ("offset-points", "wa-boundary"):
        assert first["files"][logical]["file"] == second["files"][logical]["file"]


def test_preflip_accepts_the_new_entries(offsets_paths: Paths, tmp_path: Path) -> None:  # noqa: F811
    export_offsets(offsets_paths, tmp_path)
    assert preflip.check_sources(offsets_paths.export_dir, tmp_path / "SOURCES.md") == []
    assert preflip.check_leaks(tmp_path / "no-site", offsets_paths.export_dir, []) == []
