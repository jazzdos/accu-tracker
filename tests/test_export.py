"""``accu-tracker export``: versioned names, manifest last, redistribution gate."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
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
from accu_tracker.cea import CEA_SOURCE, curate_cea
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.export import (
    AREAS_SOURCE,
    DEA_S2_SOURCE,
    NO_TRANSFORMATION,
    REGISTER_SOURCE,
    SIMPLIFY_TOLERANCE,
    TABLE_SOURCES,
    _cea_collection,
    _project_area_collection,
    cea_redistributable,
    cea_skip_reason,
    run_export,
)
from accu_tracker.offsets import OFFSETS_SOURCE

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
        assert set(props) == {"project_id", "name", "method_family", "changed"}
        assert isinstance(props["name"], str) and props["name"]
        assert isinstance(props["method_family"], str) and props["method_family"]
        assert isinstance(props["changed"], bool)
        assert props["changed"] is (props["project_id"] == "ERF101339")
        assert props["changed"] is (props["project_id"] in changed_ids)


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
        {"project_id": i, "name": i, "method_family": "x", "changed": False} for i in project_ids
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
    """The offsets row is not redistributable, so no offsets file, manifest entry or source."""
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
    assert "offset" not in (paths.export_dir / "manifest.json").read_text("utf-8").lower()
    assert not [name for name in TABLE_SOURCES if "offset" in name.lower()]
    assert not [names for names in TABLE_SOURCES.values() if OFFSETS_SOURCE in names]
