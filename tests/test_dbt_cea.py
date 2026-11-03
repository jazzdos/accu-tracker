"""CEA staging model and the cea_outside_project mart, built on the fixture CEA zip."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

import duckdb
import pytest
import yaml
from shapely.geometry import LineString, box

from accu_tracker.boundaries import curate
from accu_tracker.cea import curate_cea
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.snapshots import build, run_dbt, snapshot_all
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    boundary_frame,
    build_fixture_root,
)
from tests.test_cea import write_cea_zip

HERE: Final = Path(__file__).resolve().parent
CEA_ZIP: Final = HERE / "fixtures" / "cea" / "EOP100754_CEA.zip"
DBT_MODELS: Final = HERE.parent / "dbt" / "models"
TOLERANCE_HA: Final = 0.1


@pytest.fixture(scope="module")
def cea_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """Fixture root with boundaries and the fixture CEA zip curated, loaded and built in dbt."""
    root = build_fixture_root(tmp_path_factory.mktemp("accu-cea"))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    cea_zip = paths.raw / "cea" / "2026-11-01" / "EOP100754.zip"
    cea_zip.parent.mkdir(parents=True)
    shutil.copy(CEA_ZIP, cea_zip)
    curate_cea(paths)
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


@pytest.fixture
def cea_query(cea_warehouse: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(cea_warehouse.duckdb), read_only=True)
    try:
        yield con
    finally:
        con.close()


def _edge_cea(project_id: str, outside_width_deg: float) -> Any:
    """A CEA across the west edge of the project's parcel, ``outside_width_deg`` wide outside it.

    The strip is 0.001 degrees tall (about 111 m), so the outside area is roughly
    ``outside_width_deg`` x 1.07e3 ha: 4e-5 gives about 0.043 ha and 3e-4 about 0.32 ha.
    """
    parcel = boundary_frame().set_index("PROJ_ID").geometry[project_id]
    y = parcel.centroid.y
    row = parcel.intersection(LineString([(parcel.bounds[0] - 1, y), (parcel.bounds[2] + 1, y)]))
    x = row.bounds[0]
    return box(x - outside_width_deg, y - 0.0005, x + 0.001, y + 0.0005)


@pytest.fixture(scope="module")
def tolerance_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """CEAs with outside areas either side of the 0.1 ha tolerance.

    ERF101365 has a 0.043 ha CEA (index 0) and a 0.32 ha CEA (index 1); ERF101373 has only a
    0.043 ha CEA.
    """
    root = build_fixture_root(tmp_path_factory.mktemp("accu-cea-tolerance"))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    raw = paths.raw / "cea" / "2026-11-01"
    write_cea_zip(
        raw / "ERF101365.zip",
        "ERF101365",
        [_edge_cea("ERF101365", 4e-5), _edge_cea("ERF101365", 3e-4)],
    )
    write_cea_zip(raw / "ERF101373.zip", "ERF101373", [_edge_cea("ERF101373", 4e-5)])
    curate_cea(paths)
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


def _tolerance_rows(paths: Paths) -> list[tuple[str, int, list[int]]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.sql(
            "select project_id, cea_features_outside, feature_indexes "
            "from marts.cea_outside_project order by project_id"
        ).fetchall()
    finally:
        con.close()
    return [(str(row[0]), int(row[1]), list(row[2])) for row in rows]


def _model(path: Path, name: str) -> dict[str, Any]:
    models: list[dict[str, Any]] = yaml.safe_load(path.read_text())["models"]
    return next(model for model in models if model["name"] == name)


def test_stg_cea_is_typed_and_has_no_geometry(cea_query: duckdb.DuckDBPyConnection) -> None:
    types = dict(
        cea_query.sql(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'staging' and table_name = 'stg_cea'"
        ).fetchall()
    )
    assert types["feature_index"] == "INTEGER"
    assert types["area_ha_3577"] == "DOUBLE"
    assert types["area_outside_project_ha_3577"] == "DOUBLE"
    assert types["as_of"] == "DATE"
    assert types["project_area_as_of"] == "DATE"
    assert "geometry" not in types
    assert cea_query.sql("select count(*) from staging.stg_cea").fetchone() == (2,)


def test_cea_outside_project_lists_the_misplaced_cea(
    cea_query: duckdb.DuckDBPyConnection,
) -> None:
    rows = cea_query.sql(
        "select project_id, feature_indexes, cea_features_outside, area_outside_ha_3577 "
        "from marts.cea_outside_project"
    ).fetchall()
    assert len(rows) == 1
    project_id, feature_indexes, features_outside, area_outside = rows[0]
    assert project_id == "EOP100754"
    assert feature_indexes == [1]
    assert features_outside == 1
    assert 3.5 < area_outside < 4.5
    inside = cea_query.sql(
        "select area_outside_project_ha_3577 from staging.stg_cea where feature_index = 0"
    ).fetchone()
    assert inside is not None
    assert inside[0] < 0.001


def test_stg_cea_schema_tests_the_project_key(cea_query: duckdb.DuckDBPyConnection) -> None:
    model = _model(DBT_MODELS / "staging" / "schema.yml", "stg_cea")
    column = next(col for col in model["columns"] if col["name"] == "project_id")
    assert "not_null" in column["tests"]
    relationships = [
        test["relationships"]
        for test in column["tests"]
        if isinstance(test, dict) and "relationships" in test
    ]
    assert len(relationships) == 1
    assert "stg_register_current" in relationships[0]["to"]
    assert relationships[0]["field"] == "project_id"


def test_cea_outside_project_description_states_tolerance_crs_and_units() -> None:
    model = _model(DBT_MODELS / "marts" / "schema.yml", "cea_outside_project")
    description = str(model["description"])
    assert "0.1 ha" in description
    assert "EPSG:3577" in description
    assert "hectares" in description


def test_cea_outside_project_applies_the_tolerance(
    cea_query: duckdb.DuckDBPyConnection,
) -> None:
    rows = cea_query.sql("select max_outside_ha_3577 from marts.cea_outside_project").fetchall()
    assert rows
    assert all(row[0] > TOLERANCE_HA for row in rows)
    direct = cea_query.sql(
        "select count(*), count(distinct project_id) from staging.stg_cea "
        f"where area_outside_project_ha_3577 > {TOLERANCE_HA}"
    ).fetchone()
    assert direct is not None
    mart = cea_query.sql(
        "select sum(cea_features_outside), count(*) from marts.cea_outside_project"
    ).fetchone()
    assert mart is not None
    assert (mart[0], mart[1]) == (direct[0], direct[1])


def test_tolerance_separates_a_sliver_from_a_real_overlap(tolerance_warehouse: Paths) -> None:
    con = duckdb.connect(str(tolerance_warehouse.duckdb), read_only=True)
    try:
        outside = con.sql(
            "select project_id, feature_index, area_outside_project_ha_3577 "
            "from staging.stg_cea order by project_id, feature_index"
        ).fetchall()
    finally:
        con.close()
    areas = {(row[0], row[1]): row[2] for row in outside}
    assert 0 < areas["ERF101365", 0] < TOLERANCE_HA
    assert areas["ERF101365", 1] > TOLERANCE_HA
    assert 0 < areas["ERF101373", 0] < TOLERANCE_HA
    # Only the CEA over 0.1 ha is listed; the project whose only overlap is a sliver is absent.
    assert _tolerance_rows(tolerance_warehouse) == [("ERF101365", 1, [1])]


def test_tolerance_variable_overrides_the_default(tolerance_warehouse: Paths) -> None:
    run_dbt(
        ["run", "--select", "cea_outside_project", "--vars", "{cea_outside_tolerance_ha: 5}"],
        paths=tolerance_warehouse,
    )
    assert _tolerance_rows(tolerance_warehouse) == []
    run_dbt(["run", "--select", "cea_outside_project"], paths=tolerance_warehouse)
    assert _tolerance_rows(tolerance_warehouse) == [("ERF101365", 1, [1])]


def test_stg_cea_warns_when_the_outside_area_predates_the_boundaries() -> None:
    model = _model(DBT_MODELS / "staging" / "schema.yml", "stg_cea")
    column = next(col for col in model["columns"] if col["name"] == "project_area_as_of")
    relationships = [
        test["relationships"]
        for test in column["tests"]
        if isinstance(test, dict) and "relationships" in test
    ]
    assert len(relationships) == 1
    assert "stg_boundaries" in relationships[0]["to"]
    assert relationships[0]["field"] == "as_of"
    assert relationships[0]["config"]["severity"] == "warn"
