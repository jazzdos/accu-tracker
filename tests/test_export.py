"""``accu-tracker export``: versioned names, manifest last, redistribution gate."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import geopandas
import pytest
import shapely
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, LineString, Polygon, shape

from accu_tracker import preflip, sources
from accu_tracker.abs_states import ABS_STATES_SOURCE
from accu_tracker.cea import CEA_SOURCE, curate_cea
from accu_tracker.cli import main
from accu_tracker.config import ABS_STATES_FILENAME, Paths
from accu_tracker.export import (
    AREAS_SOURCE,
    DEA_S2_SOURCE,
    FORMAT_VERSION,
    NO_TRANSFORMATION,
    OFFSET_FEATURE_FIELDS,
    OFFSET_OVERLAP_FIELDS,
    OFFSET_SENSITIVITY_FIELDS,
    OFFSET_TREND_FIELDS,
    OFFSET_WITHHELD_FIELDS,
    OFFSETS_ATTRIBUTION,
    REGISTER_SOURCE,
    REQUIRED_TABLE_SOURCES,
    SIMPLIFY_TOLERANCE,
    TABLE_SOURCES,
    _cea_collection,
    _project_area_collection,
    cea_redistributable,
    cea_skip_reason,
    offsets_redistributable,
    offsets_skip_reason,
    run_export,
)
from accu_tracker.offsets import OFFSETS_SOURCE
from tests.test_offset_surroundings_mart import (
    GREENER,
    NO_RING,
    RING_EXPECTED,
    TOO_FEW_YEARS,
    WATER_BY_LAND_FRACTION,
    WATER_BY_NDVI,
)

LOGICAL_NAMES = {
    "trend.parquet",
    "issuance.parquet",
    "projects.parquet",
    "changes.parquet",
    "summary.json",
    "trend-by-project.json",
    "changes.json",
    "issuance.json",
    "project-areas.geojson",
}

WA_PROJECTS = {"EOP100754", "ERF101309", "ERF101339", "ERF101365", "ERF101373"}
TRANSFORM_PLACEHOLDER = "unavailable until proj_trans is called"
CEA_FIXTURE = Path(__file__).parent / "fixtures" / "cea" / "EOP100754_CEA.zip"
ABS_FIXTURE = Path(__file__).parent / "fixtures" / "abs-states" / "wa-response.json"


def write_sources(
    path: Path,
    *,
    register: str | None = "true",
    areas: str | None = "true",
    dea: str | None = "true",
    cea: str | None = None,
) -> Path:
    for name, value in (
        (REGISTER_SOURCE, register),
        (AREAS_SOURCE, areas),
        (DEA_S2_SOURCE, dea),
        (CEA_SOURCE, cea),
    ):
        if value is None:
            continue
        row = sources.SourceRow(
            name, "https://example.invalid", "CC BY 4.0", "2026-11-01", "0" * 64, "n/a", value, ""
        )
        sources.upsert(path, row)
    return path


@pytest.mark.parametrize(
    ("cea", "expected"), [("true", True), ("false", False), (None, False)], ids=str
)
def test_cea_redistributable_and_skip_reason_agree(
    tmp_path: Path, cea: str | None, expected: bool
) -> None:
    sources_md = write_sources(tmp_path / "SOURCES.md", cea=cea)
    result = cea_redistributable(sources_md)
    assert isinstance(result, bool)
    assert result is expected
    reason = cea_skip_reason(sources_md)
    if expected:
        assert reason is None
    else:
        assert isinstance(reason, str)
        assert reason.startswith("cea.geojson skipped: ")


def test_cea_trend_files_constant() -> None:
    from accu_tracker.export import CEA_TREND_FILES

    assert CEA_TREND_FILES == ("trend.parquet", "trend-by-project.json")


@pytest.fixture
def paths(tmp_path: Path, warehouse: Paths) -> Paths:
    """A private data root per test; the session warehouse DuckDB is only read."""
    shutil.copytree(warehouse.boundaries_curated, tmp_path / "curated" / "boundaries")
    return Paths(root=tmp_path, duckdb_override=warehouse.duckdb)


def cli(paths: Paths, sources_md: Path) -> int:
    argv = [
        "--data-root",
        str(paths.root),
        "--duckdb",
        str(paths.duckdb),
        "export",
        "--sources",
        str(sources_md),
    ]
    return main(argv)


def manifest_of(paths: Paths) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((paths.export_dir / "manifest.json").read_text("utf-8"))
    return loaded


def parquet_rows(path: Path) -> list[dict[str, Any]]:
    con = duckdb.connect()
    try:
        relation = con.execute("select * from read_parquet(?)", [str(path)])
        names = [d[0] for d in relation.description]
        return [dict(zip(names, row, strict=True)) for row in relation.fetchall()]
    finally:
        con.close()


def test_export_writes_every_output(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    files = {p.name for p in paths.export_dir.iterdir()}
    assert "manifest.json" in files
    assert len([f for f in files if f.endswith(".parquet")]) == 4
    assert len([f for f in files if f.endswith(".json")]) == 5
    assert len([f for f in files if f.endswith(".geojson")]) == 1
    manifest = manifest_of(paths)
    assert set(manifest["files"]) == LOGICAL_NAMES
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        expected = {
            "trend.parquet": "select count(*) from marts.fct_vegetation_trend",
            "issuance.parquet": "select count(*) from marts.fct_issuance",
            "projects.parquet": "select count(*) from marts.dim_project where is_current",
        }
        for name, sql in expected.items():
            entry = manifest["files"][name]
            count = len(parquet_rows(paths.export_dir / entry["file"]))
            assert count == entry["rows"] == con.execute(sql).fetchone()[0], name  # type: ignore[index]
    finally:
        con.close()
    assert manifest["files"]["projects.parquet"]["rows"] == 21
    changes = manifest["files"]["changes.parquet"]
    assert len(parquet_rows(paths.export_dir / changes["file"])) == changes["rows"]


def test_manifest_hashes_match_files(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    for entry in manifest_of(paths)["files"].values():
        target = paths.export_dir / entry["file"]
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        assert digest == entry["sha256"]
        assert digest[:8] in entry["file"]


def test_manifest_is_written_last(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    manifest_mtime = (paths.export_dir / "manifest.json").stat().st_mtime_ns
    for child in paths.export_dir.iterdir():
        assert child.stat().st_mtime_ns <= manifest_mtime, child.name


def test_refuses_areas_not_redistributable(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", areas="false")) != 0
    err = capsys.readouterr().err
    assert "trend" in err
    assert "table 'project-areas'" in err
    assert AREAS_SOURCE in err
    assert not (tmp_path / "reports").exists()


def test_refuses_register_not_redistributable(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", register="false")) != 0
    err = capsys.readouterr().err
    for table in ("projects", "issuance", "changes", "summary", "project-areas"):
        assert f"table '{table}'" in err
    assert REGISTER_SOURCE in err
    assert not (tmp_path / "reports").exists()


def test_refuses_missing_dea_row(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", dea=None)) != 0
    err = capsys.readouterr().err
    assert "trend" in err
    assert DEA_S2_SOURCE in err
    assert "no row" in err
    assert not (tmp_path / "reports").exists()


def test_refuses_dea_not_redistributable(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", dea="false")) != 0
    err = capsys.readouterr().err
    assert "trend" in err
    assert DEA_S2_SOURCE in err
    assert not (tmp_path / "reports").exists()


def test_refuses_missing_sources_file(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(paths, tmp_path / "absent.md") != 0
    assert "no row" in capsys.readouterr().err
    assert not (tmp_path / "reports").exists()


def test_changes_lists_this_months_register_changes(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    entry = manifest_of(paths)["files"]["changes.parquet"]
    rows = {r["project_id"]: r for r in parquet_rows(paths.export_dir / entry["file"])}
    assert set(rows) == {"EOP100702", "ERF101339", "EOP100974", "ERF101385"}
    assert rows["ERF101385"]["change_type"] == "new"
    for project in ("EOP100702", "ERF101339", "EOP100974"):
        assert rows[project]["change_type"] == "changed"
    assert "proponent" in rows["EOP100702"]["changed_columns"]
    assert "is_revoked" in rows["ERF101339"]["changed_columns"]
    assert "method" in rows["EOP100974"]["changed_columns"]
    assert rows["ERF101385"]["changed_columns"] == ""
    assert "EOP100636" not in rows
    assert "EOP100754" not in rows
    as_of_json = manifest_of(paths)["files"]["changes.json"]
    listed = json.loads((paths.export_dir / as_of_json["file"]).read_text("utf-8"))
    assert listed == json.loads(json.dumps(list(rows.values()), default=str))


def test_rerun_on_unchanged_data_keeps_names_and_hashes(paths: Paths, tmp_path: Path) -> None:
    sources_md = write_sources(tmp_path / "SOURCES.md")
    first = run_export(paths, sources_md, now=datetime(2026, 11, 21, 1, tzinfo=UTC))
    names = {p.name for p in paths.export_dir.iterdir()}
    second = run_export(paths, sources_md, now=datetime(2026, 11, 22, 2, tzinfo=UTC))
    assert {p.name for p in paths.export_dir.iterdir()} == names
    for logical, entry in first["files"].items():
        assert second["files"][logical]["file"] == entry["file"]
        assert second["files"][logical]["sha256"] == entry["sha256"]
    assert first["generated_at"] != second["generated_at"]


def test_summary_and_trend_by_project(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    files = manifest_of(paths)["files"]
    summary = json.loads((paths.export_dir / files["summary.json"]["file"]).read_text("utf-8"))
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        wa = con.execute(
            "select count(distinct project_id) from staging.stg_project_state "
            "where state = 'Western Australia' and project_id in "
            "(select project_id from marts.dim_project where is_current)"
        ).fetchone()
        total = con.execute("select sum(units_issued) from marts.fct_issuance").fetchone()
        trend_ids = {
            r[0]
            for r in con.execute("select project_id from marts.fct_vegetation_trend").fetchall()
        }
    finally:
        con.close()
    assert summary["as_of"] == "2026-11-20"
    assert summary["projects"] == 21
    assert wa is not None
    assert summary["wa_projects"] == wa[0]
    assert total is not None
    assert summary["issuance"]["total_units"] == pytest.approx(float(total[0]))
    assert set(summary["issuance"]["by_unit_type"]) <= {"KACCU", "NKACCU"}
    by_project = json.loads(
        (paths.export_dir / files["trend-by-project.json"]["file"]).read_text("utf-8")
    )
    assert set(by_project) == trend_ids
    for series in by_project.values():
        years = [point["year"] for point in series]
        assert years == sorted(years)
    for series in by_project.values():
        for point in series:
            assert point["crs"] == "EPSG:3577"
            assert point["resolution_m"] == 10.0
            assert point["window_start"] < point["window_end"]
    for logical in ("trend.parquet", "trend-by-project.json"):
        assert files[logical]["crs"] == ["EPSG:3577"]
        assert files[logical]["resolution_m"] == [10.0]
        assert files[logical]["resolution_unit"] == "metre"
    assert files["summary.json"]["rows"] == 1
    assert files["trend-by-project.json"]["rows"] == len(by_project)


def load_areas(paths: Paths) -> dict[str, Any]:
    entry = manifest_of(paths)["files"]["project-areas.geojson"]
    loaded: dict[str, Any] = json.loads((paths.export_dir / entry["file"]).read_text("utf-8"))
    return loaded


def area_ids(collection: dict[str, Any]) -> list[str]:
    return [f["properties"]["project_id"] for f in collection["features"]]


def coordinates(node: Any) -> list[tuple[float, float]]:
    if node and isinstance(node[0], int | float):
        return [(node[0], node[1])]
    return [pair for child in node for pair in coordinates(child)]


def vertex_count(geometries: list[Any]) -> int:
    return int(sum(shapely.get_num_coordinates(g) for g in geometries))


def copy_warehouse(paths: Paths, tmp_path: Path) -> Path:
    copy = tmp_path / "copy.duckdb"
    shutil.copyfile(paths.duckdb, copy)
    return copy


def test_project_areas_one_feature_per_wa_project(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    collection = load_areas(paths)
    assert collection["type"] == "FeatureCollection"
    ids = area_ids(collection)
    assert len(ids) == len(set(ids))
    assert set(ids) == WA_PROJECTS
    assert manifest_of(paths)["files"]["project-areas.geojson"]["rows"] == len(ids)


def test_project_areas_exclude_non_wa(paths: Paths, tmp_path: Path) -> None:
    copy = copy_warehouse(paths, tmp_path)
    con = duckdb.connect(str(copy))
    try:
        con.execute(
            "update staging.stg_project_state set state = 'Victoria' where project_id = 'ERF101309'"
        )
    finally:
        con.close()
    moved = Paths(root=tmp_path, duckdb_override=copy)
    assert cli(moved, write_sources(tmp_path / "SOURCES.md")) == 0
    assert set(area_ids(load_areas(moved))) == WA_PROJECTS - {"ERF101309"}


def test_project_areas_dissolve_to_one_multipolygon_per_project(
    paths: Paths, tmp_path: Path
) -> None:
    source = paths.boundaries_parquet("2026-09-17")
    gdf = geopandas.read_parquet(source)
    row = gdf[gdf["project_id"] == "ERF101373"].iloc[0].copy()
    row["geometry"] = translate(row["geometry"], xoff=0.5)
    extra = geopandas.GeoDataFrame([row], geometry="geometry", crs=gdf.crs)
    both = geopandas.GeoDataFrame(
        geopandas.pd.concat([gdf, extra], ignore_index=True), geometry="geometry", crs=gdf.crs
    )
    both.to_parquet(source)
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    features = [
        f for f in load_areas(paths)["features"] if f["properties"]["project_id"] == "ERF101373"
    ]
    assert len(features) == 1
    assert features[0]["geometry"]["type"] == "MultiPolygon"


def test_project_areas_coordinates_are_in_western_australia(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    points = [
        pair
        for feature in load_areas(paths)["features"]
        for pair in coordinates(feature["geometry"]["coordinates"])
    ]
    assert points
    for lon, lat in points:
        assert 112 <= lon <= 130
        assert -36 <= lat <= -13


def test_project_areas_manifest_records_crs_and_simplification(
    paths: Paths, tmp_path: Path
) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    entry = manifest_of(paths)["files"]["project-areas.geojson"]
    assert entry["source_crs"] == "EPSG:7844"
    assert entry["target_crs"] == "EPSG:4326"
    assert isinstance(entry["transformation"], str)
    assert entry["transformation"].strip()
    assert entry["transformation"] != TRANSFORM_PLACEHOLDER
    assert entry["simplify_tolerance"] > 0
    assert entry["simplify_unit"] == "degree"
    assert entry["simplify_crs"] == "EPSG:7844"
    assert entry["boundaries_as_of"] == "2026-09-17"


def test_project_areas_properties(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    files = manifest_of(paths)["files"]
    changed_ids = {
        r["project_id"] for r in parquet_rows(paths.export_dir / files["changes.parquet"]["file"])
    }
    for feature in load_areas(paths)["features"]:
        props = feature["properties"]
        assert set(props) == {"project_id", "name", "method_family", "changed", *TREND_FIELDS}
        assert isinstance(props["name"], str) and props["name"]
        assert isinstance(props["method_family"], str) and props["method_family"]
        assert isinstance(props["changed"], bool)
        assert props["changed"] is (props["project_id"] == "ERF101339")
        assert props["changed"] is (props["project_id"] in changed_ids)
        assert props["trend_class"] in TREND_CLASSES


TREND_FIELDS = ("trend_class", "slope_per_year", "mk_p_value", "fitted_years")
TREND_CLASSES = {"rising", "falling", "no_clear_trend", "not_tested"}


def summary_by_project(duckdb_path: Path) -> dict[str, dict[str, Any]]:
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        cursor = con.execute(
            "select project_id, trend_class, ndvi_slope_per_year as slope_per_year, "
            "mk_p_value, fitted_years from marts.fct_vegetation_summary"
        )
        names = [d[0] for d in cursor.description]
        rows = [dict(zip(names, r, strict=True)) for r in cursor.fetchall()]
    finally:
        con.close()
    return {r["project_id"]: r for r in rows}


def area_properties(paths: Paths) -> dict[str, dict[str, Any]]:
    return {f["properties"]["project_id"]: f["properties"] for f in load_areas(paths)["features"]}


def assert_matches_summary(props: dict[str, Any], row: dict[str, Any] | None) -> None:
    if row is None:
        assert props["trend_class"] == "not_tested"
        assert props["fitted_years"] == 0
        assert props["slope_per_year"] is None
        assert props["mk_p_value"] is None
        return
    assert props["trend_class"] == row["trend_class"]
    assert props["fitted_years"] == row["fitted_years"]
    for key in ("slope_per_year", "mk_p_value"):
        if row[key] is None or row[key] != row[key]:
            assert props[key] is None
        else:
            assert props[key] == pytest.approx(row[key])


def test_project_areas_trend_fields_match_the_summary_mart(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    summary = summary_by_project(paths.duckdb)
    features = load_areas(paths)["features"]
    assert features
    for feature in features:
        props = feature["properties"]
        assert_matches_summary(props, summary.get(props["project_id"]))
        assert type(props["fitted_years"]) is int
        p_value = props["mk_p_value"]
        assert p_value is None or 0 <= p_value <= 1
    assert any(f["properties"]["trend_class"] != "not_tested" for f in features)


def test_project_areas_project_without_summary_row_is_not_tested(
    paths: Paths, tmp_path: Path
) -> None:
    copy = copy_warehouse(paths, tmp_path)
    con = duckdb.connect(str(copy))
    try:
        row = con.execute(
            "select project_id from marts.fct_vegetation_summary order by project_id limit 1"
        ).fetchone()
        assert row is not None
        dropped = row[0]
        con.execute("delete from marts.fct_vegetation_summary where project_id = ?", [dropped])
    finally:
        con.close()
    altered = Paths(root=paths.root, duckdb_override=copy)
    assert cli(altered, write_sources(tmp_path / "SOURCES.md")) == 0
    by_id = area_properties(altered)
    assert dropped in by_id
    assert_matches_summary(by_id[dropped], None)


@pytest.mark.parametrize("cea", ["false", None])
def test_project_areas_trend_fields_withheld_for_cea_masked_projects(
    paths: Paths, tmp_path: Path, cea: str | None
) -> None:
    masked, _ = mark_cea_extent(paths, tmp_path)
    summary = summary_by_project(masked.duckdb)
    assert any(summary.get(p, {}).get("trend_class") != "not_tested" for p in CEA_MASKED_PROJECTS)
    assert cli(masked, write_sources(tmp_path / "SOURCES.md", cea=cea)) == 0
    by_id = area_properties(masked)
    for project_id in CEA_MASKED_PROJECTS:
        props = by_id[project_id]
        assert props["trend_class"] == "not_tested"
        assert props["slope_per_year"] is None
        assert props["mk_p_value"] is None
        assert props["fitted_years"] is None
    others = set(by_id) - set(CEA_MASKED_PROJECTS)
    assert others
    for project_id in others:
        assert_matches_summary(by_id[project_id], summary.get(project_id))


def test_project_areas_trend_fields_kept_when_cea_redistributable(
    paths: Paths, tmp_path: Path
) -> None:
    masked, _ = mark_cea_extent(paths, tmp_path)
    seed_cea(masked)
    summary = summary_by_project(masked.duckdb)
    assert cli(masked, write_sources(tmp_path / "SOURCES.md", cea="true")) == 0
    by_id = area_properties(masked)
    for project_id, props in by_id.items():
        assert_matches_summary(props, summary.get(project_id))


def test_project_areas_is_plain_geojson(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    collection = load_areas(paths)
    assert "crs" not in collection
    for feature in collection["features"]:
        assert "crs" not in feature
        assert feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}


def test_project_areas_are_simplified_and_valid(paths: Paths, tmp_path: Path) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md")) == 0
    features = load_areas(paths)["features"]
    source = geopandas.read_parquet(paths.boundaries_parquet("2026-09-17"))
    source = source[source["project_id"].isin(WA_PROJECTS)]
    output = [shape(f["geometry"]) for f in features]
    assert vertex_count(output) <= vertex_count(list(source.geometry))
    assert all(g.is_valid for g in output)


def test_project_areas_missing_curated_boundaries(paths: Paths, tmp_path: Path) -> None:
    shutil.rmtree(paths.boundaries_curated)
    sources_md = write_sources(tmp_path / "SOURCES.md")
    with pytest.raises(FileNotFoundError, match="curate boundaries"):
        run_export(paths, sources_md)
    assert not paths.export_dir.exists()


def test_project_areas_empty_when_no_wa_projects(paths: Paths, tmp_path: Path) -> None:
    copy = copy_warehouse(paths, tmp_path)
    con = duckdb.connect(str(copy))
    try:
        con.execute("update staging.stg_project_state set state = 'Victoria'")
    finally:
        con.close()
    moved = Paths(root=tmp_path, duckdb_override=copy)
    assert cli(moved, write_sources(tmp_path / "SOURCES.md")) == 0
    collection = load_areas(moved)
    assert collection == {"type": "FeatureCollection", "features": []}
    entry = manifest_of(moved)["files"]["project-areas.geojson"]
    assert entry["rows"] == 0
    assert entry["transformation"] == NO_TRANSFORMATION


def write_boundaries(path: Path, geometries: dict[str, Any]) -> None:
    gdf = geopandas.GeoDataFrame(
        {"project_id": list(geometries)}, geometry=list(geometries.values()), crs="EPSG:7844"
    )
    gdf.to_parquet(path)


def area_attrs(*project_ids: str) -> list[dict[str, Any]]:
    return [
        {
            "project_id": i,
            "name": i,
            "method_family": "x",
            "changed": False,
            "trend_class": "not_tested",
            "slope_per_year": None,
            "mk_p_value": None,
            "fitted_years": 0,
        }
        for i in project_ids
    ]


def test_project_area_collection_keeps_only_polygonal_parts(tmp_path: Path) -> None:
    square = Polygon([(120, -30), (120.1, -30), (120.1, -29.9), (120, -29.9)])
    mixed = GeometryCollection([square, LineString([(121, -30), (121.1, -30.1)])])
    parquet = tmp_path / "b.parquet"
    write_boundaries(parquet, {"A": mixed})
    collection, transformation = _project_area_collection(parquet, area_attrs("A"))
    assert [f["geometry"]["type"] for f in collection["features"]] == ["MultiPolygon"]
    assert shape(collection["features"][0]["geometry"]).is_valid
    assert transformation != NO_TRANSFORMATION
    assert transformation != TRANSFORM_PLACEHOLDER


def test_project_area_collection_drops_geometry_without_polygons(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    square = Polygon([(120, -30), (120.1, -30), (120.1, -29.9), (120, -29.9)])
    line_only = GeometryCollection([LineString([(121, -30), (121.1, -30.1)])])
    parquet = tmp_path / "b.parquet"
    write_boundaries(parquet, {"A": square, "B": line_only})
    with caplog.at_level("WARNING"):
        collection, _ = _project_area_collection(parquet, area_attrs("A", "B"))
    assert area_ids(collection) == ["A"]
    assert "B dropped" in caplog.text


def test_project_area_collection_drops_sliver_emptied_by_rounding(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sliver = Polygon([(120, -30), (120.0000001, -30), (120.0000001, -29.9999999)])
    parquet = tmp_path / "b.parquet"
    write_boundaries(parquet, {"S": sliver})
    with caplog.at_level("WARNING"):
        collection, transformation = _project_area_collection(parquet, area_attrs("S"))
    assert collection["features"] == []
    assert "S dropped" in caplog.text
    assert transformation != TRANSFORM_PLACEHOLDER


def seed_cea(paths: Paths) -> None:
    raw = paths.root / "raw" / "cea" / "2026-11-01" / "EOP100754.zip"
    raw.parent.mkdir(parents=True)
    shutil.copy(CEA_FIXTURE, raw)
    curate_cea(paths)


def load_cea(paths: Paths) -> dict[str, Any]:
    entry = manifest_of(paths)["files"]["cea.geojson"]
    loaded: dict[str, Any] = json.loads((paths.export_dir / entry["file"]).read_text("utf-8"))
    return loaded


def test_cea_written_and_listed_when_redistributable(paths: Paths, tmp_path: Path) -> None:
    seed_cea(paths)
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", cea="true")) == 0
    files = manifest_of(paths)["files"]
    assert set(files) == LOGICAL_NAMES | {"cea.geojson"}
    entry = files["cea.geojson"]
    assert re.fullmatch(r"cea-[0-9a-f]{8}\.geojson", entry["file"])
    target = paths.export_dir / entry["file"]
    assert entry["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert entry["rows"] == len(load_cea(paths)["features"]) == 2
    assert entry["source_crs"] == "EPSG:7844"
    assert entry["target_crs"] == "EPSG:4326"
    assert isinstance(entry["transformation"], str) and entry["transformation"]
    assert entry["transformation"] != TRANSFORM_PLACEHOLDER
    assert entry["transformation"] != NO_TRANSFORMATION
    assert entry["simplify_tolerance"] > 0
    assert entry["simplify_unit"] == "degree"
    assert entry["simplify_crs"] == "EPSG:7844"
    assert entry["cea_as_of"] == "2026-11-01"


@pytest.mark.parametrize("cea", ["false", None])
def test_cea_skipped_when_not_redistributable(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str], cea: str | None
) -> None:
    seed_cea(paths)
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", cea=cea)) == 0
    out = capsys.readouterr().out
    assert not list(paths.export_dir.glob("cea-*.geojson"))
    assert set(manifest_of(paths)["files"]) == LOGICAL_NAMES
    assert "cea.geojson skipped" in out
    assert ("redistribute_public 'false'" if cea else "no row") in out


def test_cea_coordinates_in_western_australia(paths: Paths, tmp_path: Path) -> None:
    seed_cea(paths)
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", cea="true")) == 0
    points = [
        pair
        for f in load_cea(paths)["features"]
        for pair in coordinates(f["geometry"]["coordinates"])
    ]
    assert points
    assert all(112 < lon < 130 and -36 < lat < -13 for lon, lat in points)


def test_cea_features_carry_project_id(paths: Paths, tmp_path: Path) -> None:
    seed_cea(paths)
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", cea="true")) == 0
    collection = load_cea(paths)
    assert collection["features"]
    assert "crs" not in collection
    for feature in collection["features"]:
        assert feature["properties"] == {"project_id": "EOP100754"}
        assert feature["geometry"]["type"] in ("Polygon", "MultiPolygon")
        assert shape(feature["geometry"]).is_valid
        assert "crs" not in feature


def test_cea_excludes_non_wa_projects(paths: Paths, tmp_path: Path) -> None:
    seed_cea(paths)
    copy = copy_warehouse(paths, tmp_path)
    con = duckdb.connect(str(copy))
    try:
        con.execute(
            "update staging.stg_project_state set state = 'Victoria' where project_id = 'EOP100754'"
        )
    finally:
        con.close()
    moved = Paths(root=tmp_path, duckdb_override=copy)
    assert cli(moved, write_sources(tmp_path / "SOURCES.md", cea="true")) == 0
    assert load_cea(moved)["features"] == []


def test_cea_true_but_curated_table_missing(paths: Paths, tmp_path: Path) -> None:
    sources_md = write_sources(tmp_path / "SOURCES.md", cea="true")
    with pytest.raises(FileNotFoundError, match="curate cea"):
        run_export(paths, sources_md)
    assert not paths.export_dir.exists()


def test_cea_rerun_keeps_name(paths: Paths, tmp_path: Path) -> None:
    seed_cea(paths)
    sources_md = write_sources(tmp_path / "SOURCES.md", cea="true")
    first = run_export(paths, sources_md)["files"]["cea.geojson"]
    second = run_export(paths, sources_md)["files"]["cea.geojson"]
    assert first["file"] == second["file"]
    assert first["sha256"] == second["sha256"]


def test_cea_collection_rejects_wrong_crs(tmp_path: Path) -> None:
    square = Polygon([(120, -30), (120.1, -30), (120.1, -29.9), (120, -29.9)])
    gdf = geopandas.GeoDataFrame(
        {"project_id": ["A"], "feature_index": [0], "as_of": ["2026-11-01"]},
        geometry=[square],
        crs="EPSG:4326",
    )
    parquet = tmp_path / "cea.parquet"
    gdf.to_parquet(parquet)
    with pytest.raises(ValueError):
        _cea_collection(parquet, {"A"})


def test_cea_collection_simplifies_in_source_degrees(tmp_path: Path) -> None:
    ring = [(120 + i * 0.01, -30 + (0.00001 if i % 2 else 0)) for i in range(11)]
    shape_ = Polygon([*ring, (120.1, -29.9), (120, -29.9)])
    gdf = geopandas.GeoDataFrame(
        {"project_id": ["A"], "feature_index": [0], "as_of": ["2026-11-01"]},
        geometry=[shape_],
        crs="EPSG:7844",
    )
    parquet = tmp_path / "cea.parquet"
    gdf.to_parquet(parquet)
    collection, _, as_of = _cea_collection(parquet, ["A"])
    assert as_of == "2026-11-01"
    assert SIMPLIFY_TOLERANCE > 0.00001
    assert shapely.get_num_coordinates(shape(collection["features"][0]["geometry"])) < len(
        shape_.exterior.coords
    )


def test_preflip_checks_cea_entry(paths: Paths, tmp_path: Path) -> None:
    seed_cea(paths)
    sources_md = write_sources(tmp_path / "SOURCES.md", cea="true")
    run_export(paths, sources_md)
    assert preflip.check_sources(paths.export_dir, sources_md) == []
    row = next(r for r in sources.read_rows(sources_md) if r.source == CEA_SOURCE)
    sources.upsert(sources_md, replace(row, redistribute_public="false"))
    failures = preflip.check_sources(paths.export_dir, sources_md)
    assert failures
    assert "cea-" in "\n".join(f.render() for f in failures)


CEA_MASKED_PROJECTS = ("EOP100754", "ERF101309")


def mark_cea_extent(paths: Paths, tmp_path: Path) -> tuple[Paths, int]:
    """Paths over a warehouse copy where some, not all, projects are CEA-masked, and that count."""
    copy = copy_warehouse(paths, tmp_path)
    con = duckdb.connect(str(copy))
    try:
        placeholders = ", ".join("?" for _ in CEA_MASKED_PROJECTS)
        con.execute(
            "update marts.fct_vegetation_trend set extent = 'cea' "
            f"where project_id in ({placeholders})",
            list(CEA_MASKED_PROJECTS),
        )
        row = con.execute(
            "select count(*) from marts.fct_vegetation_trend where extent = 'cea'"
        ).fetchone()
        remaining = con.execute(
            "select count(*) from marts.fct_vegetation_trend where extent <> 'cea'"
        ).fetchone()
    finally:
        con.close()
    assert row is not None and remaining is not None
    assert row[0] > 0 and remaining[0] > 0
    return Paths(root=paths.root, duckdb_override=copy), int(row[0])


def exported_trend(paths: Paths) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    files = manifest_of(paths)["files"]
    rows = parquet_rows(paths.export_dir / files["trend.parquet"]["file"])
    by_project: dict[str, Any] = json.loads(
        (paths.export_dir / files["trend-by-project.json"]["file"]).read_text("utf-8")
    )
    return rows, by_project


@pytest.mark.parametrize("cea", ["false", None])
def test_trend_withholds_cea_rows_when_cea_not_redistributable(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str], cea: str | None
) -> None:
    masked, cea_rows = mark_cea_extent(paths, tmp_path)
    sources_md = write_sources(tmp_path / "SOURCES.md", cea=cea)
    assert cli(masked, sources_md) == 0
    out = capsys.readouterr().out
    rows, by_project = exported_trend(masked)
    files = manifest_of(masked)["files"]
    assert rows
    assert {row["extent"] for row in rows} == {"project_area"}
    assert set(by_project) == {row["project_id"] for row in rows}
    assert not set(by_project) & set(CEA_MASKED_PROJECTS)
    assert all(
        point["extent"] == "project_area" for series in by_project.values() for point in series
    )
    assert f"trend: {cea_rows} CEA-masked row(s) withheld" in out
    assert str(cea_skip_reason(sources_md)) in out
    for logical in ("trend.parquet", "trend-by-project.json"):
        assert files[logical]["withheld_cea_rows"] == cea_rows
        assert files[logical]["crs"] == ["EPSG:3577"]
        assert files[logical]["resolution_m"] == [10.0]
        assert files[logical]["resolution_unit"] == "metre"
    assert files["trend.parquet"]["rows"] == len(rows)
    assert files["trend-by-project.json"]["rows"] == len(by_project)
    assert "cea.geojson" not in files
    assert preflip.check_sources(masked.export_dir, sources_md) == []


def test_trend_keeps_cea_rows_when_cea_redistributable(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    masked, cea_rows = mark_cea_extent(paths, tmp_path)
    seed_cea(masked)
    assert cli(masked, write_sources(tmp_path / "SOURCES.md", cea="true")) == 0
    out = capsys.readouterr().out
    rows, by_project = exported_trend(masked)
    files = manifest_of(masked)["files"]
    con = duckdb.connect(str(masked.duckdb), read_only=True)
    try:
        row = con.execute("select count(*) from marts.fct_vegetation_trend").fetchone()
    finally:
        con.close()
    assert row is not None
    assert len(rows) == files["trend.parquet"]["rows"] == row[0]
    assert sum(1 for r in rows if r["extent"] == "cea") == cea_rows
    extents = {point["extent"] for series in by_project.values() for point in series}
    assert extents == {"cea", "project_area"}
    assert set(CEA_MASKED_PROJECTS) <= set(by_project)
    for logical in ("trend.parquet", "trend-by-project.json"):
        assert files[logical]["withheld_cea_rows"] == 0
    assert "trend: 0 CEA-masked row(s) withheld" in out
    assert "cea.geojson" in files


def test_trend_withheld_count_is_zero_without_cea_rows(
    paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(paths, write_sources(tmp_path / "SOURCES.md", cea="false")) == 0
    out = capsys.readouterr().out
    files = manifest_of(paths)["files"]
    assert "trend: 0 CEA-masked row(s) withheld" in out
    assert files["trend.parquet"]["withheld_cea_rows"] == 0
    assert files["trend-by-project.json"]["withheld_cea_rows"] == 0


def test_export_carries_nothing_about_offsets_while_the_offsets_row_is_false(
    tmp_path: Path, offsets_warehouse: Paths
) -> None:
    """The offsets row is not redistributable, so no offsets file or manifest entry."""
    shutil.copytree(offsets_warehouse.boundaries_curated, tmp_path / "curated" / "boundaries")
    paths = Paths(root=tmp_path, duckdb_override=offsets_warehouse.duckdb)
    sources_md = write_sources(tmp_path / "SOURCES.md")
    sources.upsert(
        sources_md,
        sources.SourceRow(
            OFFSETS_SOURCE,
            "https://example.invalid/offsets",
            "Custom test licence",
            "2026-11-15",
            "n/a",
            "EPSG:7844",
            "false",
            "",
        ),
    )
    run_export(paths, sources_md)
    manifest = manifest_of(paths)
    assert set(manifest["files"]) == LOGICAL_NAMES
    assert not [f for f in paths.export_dir.iterdir() if "offset" in f.name.lower()]
    assert not [name for name in manifest["files"] if "offset" in name.lower()]
    assert not [
        entry["file"] for entry in manifest["files"].values() if "offset" in entry["file"].lower()
    ]
    # Changed when the offsets files landed: the manifest now records why the offsets were
    # skipped (so it does mention offsets), and TABLE_SOURCES now has offsets keys, which
    # must all name the offsets source.
    reason = manifest["skipped"]["offsets"]
    assert isinstance(reason, str)
    assert OFFSETS_SOURCE in reason
    assert "false" in reason
    offsets_keys = [name for name in TABLE_SOURCES if "offset" in name.lower()]
    assert offsets_keys
    assert all(OFFSETS_SOURCE in TABLE_SOURCES[name] for name in offsets_keys)


# --- WA offsets files -------------------------------------------------------------------------

OFFSETS_AS_OF = "2026-11-15"
OFFSET_LOGICALS = ("offsets", "offset-trend", "offset-overlap", "offset-trend-sensitivity")
OFFSET_MAP_LOGICALS = ("offset-points", "wa-boundary")
ABS_AS_OF = "2026-11-19"
OFFSETS_FEATURES_QUERY = (
    "select s.offset_id, s.offset_type, s.statutory_part, s.offset_bioregions, "
    "a.stated_area_ha, a.computed_area_ha, s.decision_year, s.trend_class, "
    "s.slope_per_year, s.mk_p_value, s.fitted_years, s.is_small_site, "
    "v.comparison_class, v.not_compared_reason, v.gap_slope_per_year, v.gap_mk_p_value, "
    "v.ring_trend_class "
    "from marts.fct_offset_vegetation_summary s "
    "left join marts.fct_offset_area a on a.offset_id = s.offset_id and a.as_of = ? "
    "left join marts.fct_offset_surroundings v on v.offset_id = s.offset_id"
)


def offsets_sources(
    tmp_path: Path, redistribute: str | None = "true", abs_states: str | None = "true"
) -> Path:
    sources_md = write_sources(tmp_path / "SOURCES.md")
    if abs_states is not None:
        sources.upsert(
            sources_md,
            sources.SourceRow(
                ABS_STATES_SOURCE,
                "https://example.invalid/abs",
                "CC BY 4.0",
                "2026-11-19",
                "n/a",
                "EPSG:7844",
                abs_states,
                "",
            ),
        )
    if redistribute is not None:
        sources.upsert(
            sources_md,
            sources.SourceRow(
                OFFSETS_SOURCE,
                "https://example.invalid/offsets",
                "CC BY-NC 4.0",
                "2026-11-18",
                "n/a",
                "EPSG:7844",
                redistribute,
                "",
            ),
        )
    return sources_md


@pytest.fixture
def offsets_paths(tmp_path: Path, offsets_warehouse: Paths) -> Paths:
    """A private data root with the curated boundaries and offsets of ``offsets_warehouse``."""
    shutil.copytree(offsets_warehouse.boundaries_curated, tmp_path / "curated" / "boundaries")
    shutil.copytree(offsets_warehouse.offsets_curated, tmp_path / "curated" / "offsets")
    snapshot = tmp_path / "raw" / "abs-states" / ABS_AS_OF
    snapshot.mkdir(parents=True)
    shutil.copyfile(ABS_FIXTURE, snapshot / ABS_STATES_FILENAME)
    return Paths(root=tmp_path, duckdb_override=offsets_warehouse.duckdb)


def mart_rows(paths: Paths, query: str, params: list[Any] | None = None) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(query, params or []).fetchall()
    finally:
        con.close()


def export_offsets(paths: Paths, tmp_path: Path) -> dict[str, Any]:
    return run_export(paths, offsets_sources(tmp_path))


def exported_json(paths: Paths, manifest: dict[str, Any], logical: str) -> Any:
    return json.loads((paths.export_dir / manifest["files"][logical]["file"]).read_text("utf-8"))


def digit_key(offset_id: str) -> int:
    return int(offset_id)


def test_offsets_constants() -> None:
    assert FORMAT_VERSION == 1
    assert OFFSET_FEATURE_FIELDS == (
        "offset_id",
        "offset_type",
        "statutory_part",
        "offset_bioregions",
        "stated_area_ha",
        "computed_area_ha",
        "decision_year",
        "trend_class",
        "slope_per_year",
        "mk_p_value",
        "fitted_years",
        "is_small_site",
        "surroundings_class",
        "surroundings_reason",
        "surroundings_slope",
        "surroundings_p",
        "surroundings_ring_class",
    )
    assert OFFSET_SENSITIVITY_FIELDS == ("method", "parameter", "trend_class", "offset_count")
    assert OFFSET_TREND_FIELDS == (
        "offset_id",
        "year",
        "ndvi_median",
        "valid_fraction",
        "observation_count",
        "ring_ndvi_median",
    )
    assert OFFSET_OVERLAP_FIELDS == (
        "offset_id",
        "project_id",
        "project_name",
        "overlap_ha",
        "share_of_offset",
        "share_of_project",
        "touches_cea",
        "is_sliver",
    )
    assert len(OFFSET_WITHHELD_FIELDS) == 11
    assert {"proponent", "delivery_agent", "rationale", "offset_location"} <= set(
        OFFSET_WITHHELD_FIELDS
    )


def test_offsets_table_sources() -> None:
    assert TABLE_SOURCES["offsets"] == (OFFSETS_SOURCE, DEA_S2_SOURCE)
    assert TABLE_SOURCES["offset-trend"] == (OFFSETS_SOURCE, DEA_S2_SOURCE)
    assert TABLE_SOURCES["offset-overlap"] == (OFFSETS_SOURCE, REGISTER_SOURCE, AREAS_SOURCE)
    assert TABLE_SOURCES["offset-trend-sensitivity"] == (OFFSETS_SOURCE, DEA_S2_SOURCE)
    for logical in (*OFFSET_LOGICALS, "cea"):
        assert logical not in REQUIRED_TABLE_SOURCES
    assert TABLE_SOURCES["offset-points"] == (OFFSETS_SOURCE, DEA_S2_SOURCE)
    assert TABLE_SOURCES["wa-boundary"] == (ABS_STATES_SOURCE,)
    for logical in OFFSET_MAP_LOGICALS:
        assert logical not in REQUIRED_TABLE_SOURCES
    assert set(REQUIRED_TABLE_SOURCES) == set(TABLE_SOURCES) - {
        "cea",
        *OFFSET_LOGICALS,
        *OFFSET_MAP_LOGICALS,
    }


@pytest.mark.parametrize(
    ("row", "expected"), [("true", True), ("false", False), (None, False)], ids=str
)
def test_offsets_redistributable_and_skip_reason_agree(
    tmp_path: Path, row: str | None, expected: bool
) -> None:
    sources_md = offsets_sources(tmp_path, row)
    result = offsets_redistributable(sources_md)
    assert isinstance(result, bool)
    assert result is expected
    reason = offsets_skip_reason(sources_md)
    if expected:
        assert reason is None
    else:
        assert isinstance(reason, str)
        assert reason.startswith("offsets files skipped: ")
        assert OFFSETS_SOURCE in reason


def test_offsets_files_written_with_matching_manifest_entries(
    offsets_paths: Paths, tmp_path: Path
) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    assert manifest == manifest_of(offsets_paths)
    assert manifest["format_version"] == 1
    assert manifest["skipped"] == {}
    assert set(manifest["files"]) == LOGICAL_NAMES | set(OFFSET_LOGICALS) | set(OFFSET_MAP_LOGICALS)
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    counts = {
        "offsets": len(features),
        "offset-trend": mart_rows(
            offsets_paths, "select count(*) from marts.fct_offset_vegetation_trend"
        )[0][0],
        "offset-overlap": mart_rows(
            offsets_paths, "select count(*) from marts.fct_offset_accu_overlap"
        )[0][0],
        "offset-trend-sensitivity": mart_rows(
            offsets_paths, "select count(*) from marts.fct_offset_trend_sensitivity"
        )[0][0],
    }
    summary_count = mart_rows(
        offsets_paths, "select count(*) from marts.fct_offset_vegetation_summary"
    )[0][0]
    assert counts["offsets"] == summary_count > 0
    assert counts["offset-trend"] > 0
    assert counts["offset-overlap"] > 0
    assert counts["offset-trend-sensitivity"] > 0
    ext = {
        "offsets": "geojson",
        "offset-trend": "json",
        "offset-overlap": "json",
        "offset-trend-sensitivity": "json",
    }
    for logical in OFFSET_LOGICALS:
        entry = manifest["files"][logical]
        written = offsets_paths.export_dir / entry["file"]
        assert written.is_file()
        digest = hashlib.sha256(written.read_bytes()).hexdigest()
        assert entry["sha256"] == digest
        assert entry["file"] == f"{logical}-{digest[:8]}.{ext[logical]}"
        assert entry["rows"] == counts[logical]
    assert (offsets_paths.export_dir / "manifest.json").stat().st_mtime_ns >= max(
        (offsets_paths.export_dir / manifest["files"][n]["file"]).stat().st_mtime_ns
        for n in OFFSET_LOGICALS
    )


def test_offsets_features_carry_only_the_allowlist_and_match_the_marts(
    offsets_paths: Paths, tmp_path: Path
) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    collection = exported_json(offsets_paths, manifest, "offsets")
    assert collection["type"] == "FeatureCollection"
    features = collection["features"]
    ids = [f["properties"]["offset_id"] for f in features]
    assert ids == sorted(ids, key=digit_key)
    expected = {
        row[0]: dict(zip(OFFSET_FEATURE_FIELDS, row, strict=True))
        for row in mart_rows(offsets_paths, OFFSETS_FEATURES_QUERY, [OFFSETS_AS_OF])
    }
    assert set(ids) == set(expected)
    classes = set()
    for feature in features:
        assert set(feature["properties"]) == set(OFFSET_FEATURE_FIELDS)
        want = expected[feature["properties"]["offset_id"]]
        for key in ("trend_class", "slope_per_year", "fitted_years", "is_small_site"):
            assert feature["properties"][key] == want[key]
        if want["mk_p_value"] is None:
            assert feature["properties"]["mk_p_value"] is None
        else:
            assert feature["properties"]["mk_p_value"] == pytest.approx(want["mk_p_value"])
        for key in ("computed_area_ha", "stated_area_ha"):
            assert feature["properties"][key] == pytest.approx(want[key])
        assert feature["properties"]["surroundings_class"] == want["surroundings_class"]
        assert feature["properties"]["surroundings_reason"] == want["surroundings_reason"]
        assert feature["properties"]["surroundings_ring_class"] == want["surroundings_ring_class"]
        for key in ("surroundings_slope", "surroundings_p"):
            if want[key] is None:
                assert feature["properties"][key] is None
            else:
                assert feature["properties"][key] == pytest.approx(want[key])
        classes.add(feature["properties"]["trend_class"])
    assert len(classes) > 1
    p_values = [f["properties"]["mk_p_value"] for f in features]
    assert any(p is not None for p in p_values)
    assert any(p is None for p in p_values)
    small = {f["properties"]["is_small_site"] for f in features}
    assert {True, False} <= small


def test_offsets_features_carry_the_surroundings_cases(
    offsets_paths: Paths, tmp_path: Path
) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    props = {f["properties"]["offset_id"]: f["properties"] for f in features}
    greener = props[GREENER]
    assert greener["surroundings_class"] == "greener"
    assert greener["surroundings_reason"] is None
    assert isinstance(greener["surroundings_slope"], float)
    assert isinstance(greener["surroundings_p"], float)
    water = props[WATER_BY_LAND_FRACTION]
    assert water["surroundings_class"] == "not_compared"
    assert water["surroundings_reason"] == "ring_mostly_water"
    assert water["surroundings_slope"] is None
    assert water["surroundings_p"] is None
    assert not set(OFFSET_WITHHELD_FIELDS) & set(greener)


def test_offsets_features_carry_the_ring_class(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    props = {f["properties"]["offset_id"]: f["properties"] for f in features}
    for offset_id, ring_class in RING_EXPECTED.items():
        assert props[offset_id]["surroundings_ring_class"] == ring_class, offset_id
    not_compared = [p for p in props.values() if p["surroundings_class"] == "not_compared"]
    assert not_compared
    assert all(p["surroundings_ring_class"] is None for p in not_compared)
    assert props[WATER_BY_LAND_FRACTION]["surroundings_ring_class"] is None


def test_offset_trend_rows_carry_the_ring_series(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    trend = exported_json(offsets_paths, manifest, "offset-trend")
    assert not set(OFFSET_WITHHELD_FIELDS) & set(trend[0])
    ring = {
        (offset_id, year): median
        for offset_id, year, median in mart_rows(
            offsets_paths,
            "select offset_id, year, ndvi_median from marts.fct_offset_ring_trend",
        )
    }
    greener = [r for r in trend if r["offset_id"] == GREENER]
    assert greener
    assert any(r["ring_ndvi_median"] is not None for r in greener)
    for row in greener:
        assert row["ring_ndvi_median"] == ring.get((GREENER, row["year"]))
    for offset_id in (WATER_BY_LAND_FRACTION, WATER_BY_NDVI, TOO_FEW_YEARS, NO_RING):
        rows = [r for r in trend if r["offset_id"] == offset_id]
        assert all(r["ring_ndvi_median"] is None for r in rows)
    assert any(r["ring_ndvi_median"] is not None for r in trend)


def test_offset_trend_sensitivity_file_matches_the_mart_and_the_geojson(
    offsets_paths: Paths, tmp_path: Path
) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    exported = exported_json(offsets_paths, manifest, "offset-trend-sensitivity")
    rows = mart_rows(
        offsets_paths,
        "select method, parameter, trend_class, offset_count "
        "from marts.fct_offset_trend_sensitivity order by method, parameter, trend_class",
    )
    assert len(exported) == len(rows) > 0
    for got, want in zip(exported, rows, strict=True):
        assert set(got) == set(OFFSET_SENSITIVITY_FIELDS)
        assert got["method"] == want[0]
        assert got["parameter"] == pytest.approx(want[1])
        assert got["trend_class"] == want[2]
        assert got["offset_count"] == want[3]
    assert manifest["files"]["offset-trend-sensitivity"]["rows"] == len(exported)

    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    in_geojson = {f["properties"]["offset_id"] for f in features}
    summary = mart_rows(
        offsets_paths,
        "select offset_id, trend_class from marts.fct_offset_vegetation_summary",
    )
    left_out = [trend_class for offset_id, trend_class in summary if offset_id not in in_geojson]
    assert len(left_out) == manifest["files"]["offsets"]["fund_only_offsets"]
    expected = Counter(f["properties"]["trend_class"] for f in features) + Counter(left_out)
    alpha_10 = {
        row["trend_class"]: row["offset_count"]
        for row in exported
        if row["method"] == "mann_kendall" and row["parameter"] == pytest.approx(0.1)
    }
    assert alpha_10 == {k: expected.get(k, 0) for k in alpha_10}
    assert {k: v for k, v in alpha_10.items() if v} == dict(expected)


def test_offsets_features_are_not_vacuous_about_areas(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    assert all(isinstance(f["properties"]["computed_area_ha"], float) for f in features)


def test_offset_trend_and_overlap_records(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    trend = exported_json(offsets_paths, manifest, "offset-trend")
    overlap = exported_json(offsets_paths, manifest, "offset-overlap")
    assert trend
    assert overlap
    assert all(set(r) == set(OFFSET_TREND_FIELDS) for r in trend)
    assert all(set(r) == set(OFFSET_OVERLAP_FIELDS) for r in overlap)
    assert [(r["offset_id"], r["year"]) for r in trend] == sorted(
        (r["offset_id"], r["year"]) for r in trend
    )
    assert [(r["offset_id"], r["project_id"]) for r in overlap] == sorted(
        (r["offset_id"], r["project_id"]) for r in overlap
    )
    want_trend = mart_rows(
        offsets_paths,
        "select t.offset_id, t.year, t.ndvi_median, t.valid_fraction, t.observation_count, "
        "case when v.comparison_class <> 'not_compared' then r.ndvi_median end "
        "from marts.fct_offset_vegetation_trend t "
        "left join marts.fct_offset_surroundings v on v.offset_id = t.offset_id "
        "left join marts.fct_offset_ring_trend r on r.offset_id = t.offset_id and r.year = t.year "
        "order by t.offset_id, t.year",
    )
    assert [tuple(r[k] for k in OFFSET_TREND_FIELDS) for r in trend] == want_trend
    want_overlap = mart_rows(
        offsets_paths,
        "select offset_id, project_id, project_name, overlap_ha, share_of_offset, "
        "share_of_project, touches_cea, is_sliver "
        "from marts.fct_offset_accu_overlap order by offset_id, project_id",
    )
    assert [tuple(r[k] for k in OFFSET_OVERLAP_FIELDS) for r in overlap] == want_overlap


OVERLAP_QUERY = (
    "select offset_id, project_id, project_name, overlap_ha, share_of_offset, "
    "share_of_project, touches_cea, is_sliver "
    "from marts.fct_offset_accu_overlap order by offset_id, project_id"
)


def mark_touches_cea(paths: Paths, tmp_path: Path) -> Paths:
    """Paths over a warehouse copy whose overlap rows carry both true and false touches_cea."""
    copy = copy_warehouse(paths, tmp_path)
    con = duckdb.connect(str(copy))
    try:
        # The fixture has a single overlap row; add a second so both values can be present.
        con.execute(
            "insert into marts.fct_offset_accu_overlap "
            "select * replace ('XTEST000001' as project_id) from marts.fct_offset_accu_overlap"
        )
        con.execute(
            "update marts.fct_offset_accu_overlap set touches_cea = (project_id <> 'XTEST000001')"
        )
        values = {
            row[0]
            for row in con.execute(
                "select touches_cea from marts.fct_offset_accu_overlap"
            ).fetchall()
        }
    finally:
        con.close()
    assert values == {True, False}
    return Paths(root=paths.root, duckdb_override=copy)


def overlap_export_lines(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("offset-overlap:")]


@pytest.mark.parametrize("cea", ["false", None], ids=str)
def test_offset_overlap_touches_cea_withheld_when_cea_not_redistributable(
    offsets_paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str], cea: str | None
) -> None:
    marked = mark_touches_cea(offsets_paths, tmp_path)
    sources_md = offsets_sources(tmp_path)
    if cea is not None:
        sources.upsert(
            sources_md,
            sources.SourceRow(
                CEA_SOURCE, "https://example.invalid", "CC BY 4.0", "2026-11-01", "0" * 64, "n/a",
                cea, "",
            ),
        )  # fmt: skip
    capsys.readouterr()
    manifest = run_export(marked, sources_md)
    out = capsys.readouterr().out
    want = mart_rows(marked, OVERLAP_QUERY)
    non_null = sum(1 for row in want if row[6] is not None)
    assert non_null > 0
    overlap = exported_json(marked, manifest, "offset-overlap")
    assert len(overlap) == len(want)
    assert all(set(r) == set(OFFSET_OVERLAP_FIELDS) for r in overlap)
    assert all(r["touches_cea"] is None for r in overlap)
    got = [tuple(r[k] for k in OFFSET_OVERLAP_FIELDS) for r in overlap]
    assert [(*g[:6], g[7]) for g in got] == [(*w[:6], w[7]) for w in want]
    entry = manifest["files"]["offset-overlap"]
    assert entry["withheld_touches_cea_rows"] == non_null
    assert entry["rows"] == len(want)
    assert overlap_export_lines(out) == [
        f"offset-overlap: {non_null} touches_cea value(s) withheld "
        "(the CEA source row is not redistributable)"
    ]
    for logical in ("offsets", "offset-trend", "offset-trend-sensitivity", "offset-points"):
        assert logical in manifest["files"]
    assert manifest["skipped"] == {}


def test_offset_overlap_touches_cea_kept_when_cea_redistributable(
    offsets_paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_cea(offsets_paths)
    marked = mark_touches_cea(offsets_paths, tmp_path)
    sources_md = offsets_sources(tmp_path)
    sources.upsert(
        sources_md,
        sources.SourceRow(
            CEA_SOURCE, "https://example.invalid", "CC BY 4.0", "2026-11-01", "0" * 64, "n/a",
            "true", "",
        ),
    )  # fmt: skip
    capsys.readouterr()
    manifest = run_export(marked, sources_md)
    out = capsys.readouterr().out
    want = mart_rows(marked, OVERLAP_QUERY)
    overlap = exported_json(marked, manifest, "offset-overlap")
    assert [tuple(r[k] for k in OFFSET_OVERLAP_FIELDS) for r in overlap] == want
    assert {r["touches_cea"] for r in overlap} == {True, False}
    entry = manifest["files"]["offset-overlap"]
    assert "withheld_touches_cea_rows" not in entry
    assert {"offsets_as_of", "licence", "attribution"} <= set(entry)
    assert set(entry) == set(manifest["files"]["offset-trend-sensitivity"])
    assert overlap_export_lines(out) == []


def test_offsets_files_carry_no_withheld_text(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    dim_fields = ("proponent", "delivery_agent", "security_arrangements", "governance_arrangements")
    stg_fields = ("rationale", "offset_conditions", "offset_location", "project_location")
    values: dict[str, set[str]] = {}
    for field in dim_fields:
        rows = mart_rows(offsets_paths, f"select {field} from marts.dim_offset")
        values[field] = {r[0].strip() for r in rows if r[0] and r[0].strip()}
    for field in stg_fields:
        rows = mart_rows(offsets_paths, f"select {field} from staging.stg_offsets")
        values[field] = {r[0].strip() for r in rows if r[0] and r[0].strip()}
    for field, found in values.items():
        assert found, f"fixture has no non-blank {field}; the check would be vacuous"
    blobs = (
        b"".join(
            (offsets_paths.export_dir / manifest["files"][n]["file"]).read_bytes()
            for n in OFFSET_LOGICALS
        )
        + (offsets_paths.export_dir / "manifest.json").read_bytes()
    )
    text = blobs.decode("utf-8")
    for field, found in values.items():
        for value in found:
            assert value not in text, f"{field} value {value!r} was published"
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    trend = exported_json(offsets_paths, manifest, "offset-trend")
    overlap = exported_json(offsets_paths, manifest, "offset-overlap")
    keys = {k for f in features for k in f["properties"]} | {k for r in trend for k in r}
    assert not keys & set(OFFSET_WITHHELD_FIELDS)
    # The overlap file's project_name is the ACCU project name, not the offset's own.
    overlap_keys = {k for r in overlap for k in r}
    assert not (overlap_keys & set(OFFSET_WITHHELD_FIELDS)) - {"project_name"}


def test_offsets_geojson_crs_and_manifest_fields(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    assert features
    for feature in features:
        for lon, lat in coordinates(feature["geometry"]["coordinates"]):
            assert 112 <= lon <= 130
            assert -36 <= lat <= -13
    entry = manifest["files"]["offsets"]
    assert entry["offsets_as_of"] == OFFSETS_AS_OF
    assert entry["source_crs"] == "EPSG:7844"
    assert entry["target_crs"] == "EPSG:4326"
    assert entry["area_crs"] == "EPSG:3577"
    assert entry["area_unit"] == "ha"
    assert entry["simplify_tolerance"] == SIMPLIFY_TOLERANCE
    assert entry["simplify_unit"] == "degree"
    assert entry["simplify_crs"] == "EPSG:7844"
    assert entry["transformation"]
    assert entry["transformation"] != NO_TRANSFORMATION
    geometry_ids = set(
        geopandas.read_parquet(offsets_paths.offsets_geometry_parquet(OFFSETS_AS_OF))["offset_id"]
    )
    current = {r[0] for r in mart_rows(offsets_paths, OFFSETS_FEATURES_QUERY, [OFFSETS_AS_OF])}
    assert entry["fund_only_offsets"] == len(current - geometry_ids)


def test_offsets_without_geometry_rows_are_counted_and_left_out(
    offsets_paths: Paths, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    baseline = export_offsets(offsets_paths, tmp_path)
    base_total = len(exported_json(offsets_paths, baseline, "offsets")["features"])
    base_count = baseline["files"]["offsets"]["fund_only_offsets"]
    fund_only = {
        r[0]
        for r in mart_rows(
            offsets_paths,
            "select offset_id from staging.stg_offsets "
            "where is_fund_only and as_of = (select max(as_of) from staging.stg_offsets)",
        )
    }
    target = sorted(fund_only)[0]
    other = next(
        r[0]
        for r in mart_rows(offsets_paths, "select offset_id from marts.fct_offset_area")
        if r[0] not in fund_only
    )
    for dropped, warned in ((target, False), (other, True)):
        path = offsets_paths.offsets_geometry_parquet(OFFSETS_AS_OF)
        gdf = geopandas.read_parquet(path)
        shutil.copy(path, tmp_path / "geometry-backup.parquet")
        gdf[gdf["offset_id"] != dropped].to_parquet(path)
        caplog.clear()
        with caplog.at_level("WARNING", logger="accu_tracker.export"):
            manifest = run_export(offsets_paths, offsets_sources(tmp_path))
        shutil.copy(tmp_path / "geometry-backup.parquet", path)
        total = len(exported_json(offsets_paths, manifest, "offsets")["features"])
        assert total == base_total - 1
        assert manifest["files"]["offsets"]["fund_only_offsets"] == base_count + 1
        ids = {
            f["properties"]["offset_id"]
            for f in exported_json(offsets_paths, manifest, "offsets")["features"]
        }
        assert dropped not in ids
        mentioned = [r for r in caplog.records if dropped in r.getMessage()]
        assert bool(mentioned) is warned


def test_offset_trend_entry_records_grid_and_window(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    entry = manifest["files"]["offset-trend"]
    assert entry["crs"] == ["EPSG:3577"]
    assert entry["resolution_m"] == [10.0]
    assert entry["resolution_unit"] == "metre"
    low, high = mart_rows(
        offsets_paths,
        "select min(window_start), max(window_end) from marts.fct_offset_vegetation_trend",
    )[0]
    assert entry["window_start"] == low.isoformat()
    assert entry["window_end"] == high.isoformat()
    for record in exported_json(offsets_paths, manifest, "offset-trend"):
        assert not {"crs", "resolution_m", "window_start", "window_end"} & set(record)


def test_offsets_entries_carry_licence_and_attribution(
    offsets_paths: Paths, tmp_path: Path
) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    for logical in OFFSET_LOGICALS:
        entry = manifest["files"][logical]
        assert entry["licence"] == "CC BY-NC 4.0"
        assert entry["attribution"] == OFFSETS_ATTRIBUTION
        assert entry["offsets_as_of"] == OFFSETS_AS_OF
        assert entry["area_crs"] == "EPSG:3577"
        assert entry["area_unit"] == "ha"
        for phrase in (
            "Department of Water and Environmental Regulation",
            "WA Offsets Register (DWER-078)",
            "https://creativecommons.org/licenses/by-nc/4.0/",
            "modified",
        ):
            assert phrase in entry["attribution"]


def test_offsets_rerun_keeps_names(offsets_paths: Paths, tmp_path: Path) -> None:
    first = export_offsets(offsets_paths, tmp_path)
    second = export_offsets(offsets_paths, tmp_path)
    for logical in OFFSET_LOGICALS:
        assert first["files"][logical]["file"] == second["files"][logical]["file"]


def assert_offsets_skipped(paths: Paths, manifest: dict[str, Any], *causes: str) -> str:
    assert set(manifest["files"]) == LOGICAL_NAMES
    assert not [f for f in paths.export_dir.iterdir() if "offset" in f.name.lower()]
    reason = manifest["skipped"]["offsets"]
    assert isinstance(reason, str)
    assert reason.startswith("offsets files skipped: ")
    for cause in causes:
        assert cause in reason
    return reason


def test_offsets_skipped_when_row_missing(
    offsets_paths: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = run_export(offsets_paths, offsets_sources(tmp_path, None))
    reason = assert_offsets_skipped(offsets_paths, manifest, OFFSETS_SOURCE)
    assert str(tmp_path / "SOURCES.md") not in reason
    out = capsys.readouterr().out
    assert reason not in out
    assert str(tmp_path / "SOURCES.md") in out
    assert OFFSETS_SOURCE in out


@pytest.mark.parametrize("value", ["false", "no"])
def test_offsets_skipped_when_row_not_true(
    offsets_paths: Paths, tmp_path: Path, value: str
) -> None:
    manifest = run_export(offsets_paths, offsets_sources(tmp_path, value))
    assert_offsets_skipped(offsets_paths, manifest, OFFSETS_SOURCE, value)


def test_offsets_skipped_when_marts_absent(
    paths: Paths, warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = tmp_path / "plain.duckdb"
    shutil.copy(warehouse.duckdb, plain)
    con = duckdb.connect(str(plain))
    try:
        rows = con.execute(
            "select table_name, table_type from information_schema.tables "
            "where table_schema = 'marts' and table_name like '%offset%'"
        ).fetchall()
        for name, kind in rows:
            noun = "view" if kind == "VIEW" else "table"
            con.execute(f"drop {noun} marts.{name}")
    finally:
        con.close()
    plain_paths = Paths(root=paths.root, duckdb_override=plain)
    manifest = run_export(plain_paths, offsets_sources(tmp_path))
    assert set(manifest["files"]) == LOGICAL_NAMES
    reason = assert_offsets_skipped(plain_paths, manifest, "fct_offset_area")
    assert str(plain) not in reason
    assert str(plain) in capsys.readouterr().out


def test_offsets_skipped_when_geometry_parquet_absent(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    shutil.copytree(offsets_warehouse.boundaries_curated, tmp_path / "curated" / "boundaries")
    paths = Paths(root=tmp_path, duckdb_override=offsets_warehouse.duckdb)
    manifest = run_export(paths, offsets_sources(tmp_path))
    reason = assert_offsets_skipped(paths, manifest, "geometry", OFFSETS_AS_OF)
    assert str(tmp_path) not in reason
    assert f"curated/offsets/geometry/{OFFSETS_AS_OF}.parquet" in reason


def test_offsets_skipped_when_the_sensitivity_mart_is_absent(
    offsets_paths: Paths, tmp_path: Path
) -> None:
    """The first monthly export after deploy runs before the offsets dbt build adds the mart."""
    copy = tmp_path / "no-sensitivity.duckdb"
    shutil.copy(offsets_paths.duckdb, copy)
    con = duckdb.connect(str(copy))
    try:
        kind = con.execute(
            "select table_type from information_schema.tables "
            "where table_schema = 'marts' and table_name = 'fct_offset_trend_sensitivity'"
        ).fetchone()
        assert kind is not None
        con.execute(
            f"drop {'view' if kind[0] == 'VIEW' else 'table'} marts.fct_offset_trend_sensitivity"
        )
    finally:
        con.close()
    paths = Paths(root=offsets_paths.root, duckdb_override=copy)
    manifest = run_export(paths, offsets_sources(tmp_path))
    assert_offsets_skipped(paths, manifest, "fct_offset_trend_sensitivity")
    assert set(manifest["files"]) == LOGICAL_NAMES


@pytest.mark.parametrize("cause", ["row_missing", "marts_absent", "geometry_absent"])
def test_offsets_skip_reasons_leave_no_home_path_in_the_manifest(
    offsets_warehouse: Paths, tmp_path: Path, cause: str
) -> None:
    """The manifest is uploaded, so a skip reason must pass the preflip leak check."""
    root = tmp_path / "home" / "someone" / "data"
    sources_dir = tmp_path / "home" / "someone" / "repo" / "data"
    sources_dir.mkdir(parents=True)
    root.mkdir(parents=True)
    shutil.copytree(offsets_warehouse.boundaries_curated, root / "curated" / "boundaries")
    duckdb_path = offsets_warehouse.duckdb
    if cause == "marts_absent":
        duckdb_path = root / "plain.duckdb"
        shutil.copy(offsets_warehouse.duckdb, duckdb_path)
        con = duckdb.connect(str(duckdb_path))
        try:
            rows = con.execute(
                "select table_name, table_type from information_schema.tables "
                "where table_schema = 'marts' and table_name like '%offset%'"
            ).fetchall()
            for name, kind in rows:
                con.execute(f"drop {'view' if kind == 'VIEW' else 'table'} marts.{name}")
        finally:
            con.close()
    paths = Paths(root=root, duckdb_override=duckdb_path)
    sources_md = offsets_sources(sources_dir, None if cause == "row_missing" else "true")
    assert "/home/" in str(sources_md)
    assert "/home/" in str(paths.root)
    if cause == "marts_absent":
        assert "/home/" in str(paths.duckdb)
    manifest = run_export(paths, sources_md)
    assert manifest["skipped"]["offsets"].startswith("offsets files skipped: ")
    assert "/home/" not in (paths.export_dir / "manifest.json").read_text(encoding="utf-8")
    failures = preflip.check_leaks(tmp_path / "no-site", paths.export_dir, [])
    assert failures == []


def test_data_root_that_never_built_offsets_still_exports_accu_files(
    paths: Paths, tmp_path: Path
) -> None:
    manifest = run_export(paths, write_sources(tmp_path / "SOURCES.md"))
    assert set(manifest["files"]) == LOGICAL_NAMES
    assert manifest["skipped"]["offsets"].startswith("offsets files skipped: ")
