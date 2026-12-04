import csv
import io
import shutil
from dataclasses import fields
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
import pytest

from accu_tracker import s2_trend
from accu_tracker.boundaries import curate
from accu_tracker.cea import curate_cea
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.load import VEGETATION_TREND_DDL, load_all
from accu_tracker.schema import REGISTER_COLUMNS, REGISTER_LAYOUTS, check_header, source_columns
from tests.fixture_root import build_fixture_root


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    root = build_fixture_root(tmp_path / "data")
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    return paths


def test_register_columns_cover_the_75_headers() -> None:
    assert len(REGISTER_COLUMNS) == 75
    assert list(REGISTER_COLUMNS)[:5] == [
        "Project Proponent",
        "Agent",
        "Significantly Involved Person(s), Description of involvement",
        "Project Name",
        "Project ID",
    ]
    assert REGISTER_COLUMNS["KACCUs Units Issued in Financial Year 2012/13"] == "kaccu_fy2012_13"
    assert REGISTER_COLUMNS["NKACCUs Units Issued in Financial Year 2026/27"] == "nkaccu_fy2026_27"
    assert list(REGISTER_COLUMNS)[-1] == "Project revoked"


def test_check_header_names_the_drift() -> None:
    columns = list(REGISTER_COLUMNS)
    check_header(columns)
    with pytest.raises(ValueError, match="missing \\['Project revoked'\\]"):
        check_header(columns[:-1])
    with pytest.raises(ValueError, match="extra \\['Surprise'\\]"):
        check_header([*columns, "Surprise"])


def test_load_all_builds_the_raw_schema(paths: Paths) -> None:
    counts = load_all(paths)
    assert counts == {
        "register_snapshots": 41,
        "boundaries": 5,
        "cea": 0,
        "vegetation_trend": 54,
    }
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        types = dict(
            con.sql(
                "select column_name, data_type from information_schema.columns "
                "where table_schema = 'raw' and table_name = 'register_snapshots'"
            ).fetchall()
        )
        assert types["as_of"] == "DATE"
        assert types["kaccu_fy2012_13"] == "VARCHAR"
        assert types["source_file"] == "VARCHAR"
        as_ofs = con.sql(
            "select as_of, count(*) from raw.register_snapshots group by 1 order by 1"
        ).fetchall()
        assert [(str(a), n) for a, n in as_ofs] == [("2026-10-20", 20), ("2026-11-20", 21)]
        assert "geometry" not in [
            row[0]
            for row in con.sql(
                "select column_name from information_schema.columns "
                "where table_schema = 'raw' and table_name = 'boundaries'"
            ).fetchall()
        ]
        trend_types = dict(
            con.sql(
                "select column_name, data_type from information_schema.columns "
                "where table_schema = 'raw' and table_name = 'vegetation_trend'"
            ).fetchall()
        )
        assert trend_types["window_start"] == "DATE"
        assert trend_types["run_at"] == "TIMESTAMP"
        assert trend_types["extent"] == "VARCHAR"
        assert trend_types["load_units"] == "INTEGER"
        assert trend_types["valid_pixels"] == "BIGINT"
    finally:
        con.close()


def test_load_all_is_idempotent(paths: Paths) -> None:
    assert load_all(paths) == load_all(paths)


@pytest.fixture
def cea_paths(paths: Paths) -> Paths:
    target = paths.raw / "cea" / "2026-11-01" / "EOP100754.zip"
    target.parent.mkdir(parents=True)
    shutil.copy(Path(__file__).parent / "fixtures" / "cea" / "EOP100754_CEA.zip", target)
    curate_cea(paths)
    return paths


def test_load_all_loads_curated_cea_without_geometry(cea_paths: Paths) -> None:
    counts = load_all(cea_paths)
    assert counts["cea"] == 2
    expected = gpd.read_parquet(cea_paths.cea_parquet).sort_values(["project_id", "feature_index"])
    con = duckdb.connect(str(cea_paths.duckdb), read_only=True)
    try:
        assert con.sql("select count(*) from raw.cea").fetchone() == (2,)
        assert con.sql(
            "select count(distinct (project_id, feature_index)) from raw.cea"
        ).fetchone() == (2,)
        types = dict(
            con.sql(
                "select column_name, data_type from information_schema.columns "
                "where table_schema = 'raw' and table_name = 'cea'"
            ).fetchall()
        )
        assert types["as_of"] == "DATE"
        assert types["area_outside_project_ha_3577"] == "DOUBLE"
        assert types["project_area_as_of"] == "VARCHAR"
        assert "geometry" not in types
        assert con.sql("select distinct as_of::varchar from raw.cea").fetchall() == [
            ("2026-11-01",)
        ]
        rows = con.sql(
            "select area_ha_3577 from raw.cea order by project_id, feature_index"
        ).fetchall()
    finally:
        con.close()
    areas = [row[0] for row in rows]
    assert all(area > 0 for area in areas)
    assert areas == pytest.approx(list(expected["area_ha_3577"]), abs=1e-9)


def test_load_all_loads_a_cea_parquet_without_the_outside_columns(cea_paths: Paths) -> None:
    old = gpd.read_parquet(cea_paths.cea_parquet).drop(
        columns=["area_outside_project_ha_3577", "project_area_as_of"]
    )
    old.to_parquet(cea_paths.cea_parquet, index=False)
    assert load_all(cea_paths)["cea"] == 2
    con = duckdb.connect(str(cea_paths.duckdb), read_only=True)
    try:
        assert con.sql(
            "select count(*), count(area_outside_project_ha_3577), count(project_area_as_of) "
            "from raw.cea"
        ).fetchone() == (2, 0, 0)
    finally:
        con.close()


def test_load_all_keeps_the_outside_area_from_curate(cea_paths: Paths) -> None:
    load_all(cea_paths)
    con = duckdb.connect(str(cea_paths.duckdb), read_only=True)
    try:
        rows = con.sql(
            "select area_outside_project_ha_3577 < 0.001, "
            "area_outside_project_ha_3577 > 3.5, project_area_as_of "
            "from raw.cea order by feature_index"
        ).fetchall()
    finally:
        con.close()
    assert rows == [(True, False, "2026-09-17"), (False, True, "2026-09-17")]


def test_load_cli_prints_the_cea_count(
    cea_paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-root", str(cea_paths.root), "load"]) == 0
    assert "cea: 2" in capsys.readouterr().out


def test_load_all_is_idempotent_with_cea(cea_paths: Paths) -> None:
    assert load_all(cea_paths) == load_all(cea_paths)


def test_failed_load_keeps_the_previous_raw_tables(paths: Paths) -> None:
    good = load_all(paths)
    table = pd.read_parquet(paths.vegetation_trend)
    table["year"] = "not a number"
    table.to_parquet(paths.vegetation_trend, index=False)
    with pytest.raises(duckdb.Error):
        load_all(paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        counts = {
            name: con.sql(f"select count(*) from raw.{name}").fetchone()
            for name in ("register_snapshots", "boundaries", "cea", "vegetation_trend")
        }
    finally:
        con.close()
    assert {name: row[0] for name, row in counts.items() if row} == good


HISTORICAL_FIXTURE = Path(__file__).parent / "fixtures" / "register_historical_2024-04.csv"


def _write_register(paths: Paths, as_of: str, data: bytes) -> Path:
    folder = paths.raw / "register" / as_of
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "accu-scheme-project-register.csv"
    target.write_bytes(data)
    return target


def _snapshot_rows(paths: Paths, as_of: str, columns: str = "*") -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(
            f"select {columns} from raw.register_snapshots where as_of = date '{as_of}' "
            "order by project_id"
        ).fetchall()
    finally:
        con.close()


def test_historical_layout_loads_under_canonical_names(paths: Paths) -> None:
    _write_register(paths, "2024-04-12", HISTORICAL_FIXTURE.read_bytes())
    load_all(paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        names = [row[0] for row in con.execute("describe raw.register_snapshots").fetchall()]
    finally:
        con.close()
    assert names == [*REGISTER_COLUMNS.values(), "as_of", "source_file", "absent_columns"]
    rows = _snapshot_rows(
        paths,
        "2024-04-12",
        "project_id, supplementary_information, proponent, agent, project_activities, "
        "crediting_period_end, estimation_approach, kaccu_fy2024_25, source_file",
    )
    assert len(rows) == 2
    by_id = {row[0]: row for row in rows}
    assert by_id["EOP100754"] == (
        "EOP100754",
        "https://example.invalid/supplementary.zip",
        "Fixture Proponent Pty Ltd",
        None,
        None,
        None,
        None,
        None,
        "accu-scheme-project-register.csv",
    )


def test_unknown_column_fails_load_naming_it(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    data = HISTORICAL_FIXTURE.read_bytes().replace(b"Notes", b"Mystery column", 1)
    _write_register(paths, "2024-04-12", data)
    with pytest.raises(ValueError, match="Mystery column") as excinfo:
        load_all(paths)
    assert "2024-04-12" in str(excinfo.value)
    assert main(["--data-root", str(paths.root), "load"]) == 1
    assert "Mystery column" in capsys.readouterr().err


def test_cp1252_snapshot_loads_and_stays_byte_identical(paths: Paths) -> None:
    data = HISTORICAL_FIXTURE.read_bytes().replace(
        b"Fixture description - plain", b"Fixture description \x96 dash"
    )
    with pytest.raises(UnicodeDecodeError):
        data.decode("utf-8")
    target = _write_register(paths, "2024-04-12", data)
    load_all(paths)
    rows = _snapshot_rows(paths, "2024-04-12", "project_id, project_description")
    assert dict(rows)["EOP100754"] == "Fixture description \u2013 dash"
    assert target.read_bytes() == data


def test_every_known_layout_loads(paths: Paths) -> None:
    as_ofs = {
        "2024-04": "2024-04-01",
        "2024-10": "2024-10-01",
        "2025-07": "2025-07-01",
        "2025-11": "2025-11-01",
        "2026-09": "2026-09-01",
        "2026-11": "2026-11-01",
    }
    assert list(as_ofs) == list(REGISTER_LAYOUTS)
    for layout, as_of in as_ofs.items():
        header = REGISTER_LAYOUTS[layout]
        cells = {"Project ID": "EOP100754", "Date Project Registered": "14/01/2014"}
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(header)
        writer.writerow([cells.get(column, "n/a") for column in header])
        _write_register(paths, as_of, buffer.getvalue().encode("utf-8"))
    load_all(paths)
    for layout, as_of in as_ofs.items():
        expected = None if layout in ("2024-04", "2024-10") else "n/a"
        rows = _snapshot_rows(paths, as_of, "project_id, agent")
        assert rows == [("EOP100754", expected)], layout


def test_columns_added_in_2026_11_load_and_are_null_before(paths: Paths) -> None:
    link = "https://example.invalid/declaration.pdf"
    cells = {
        "Project ID": "EOP100754",
        "Date Project Registered": "14/01/2014",
        "Declaration statements": link,
    }
    for layout, as_of in (("2026-09", "2026-09-01"), ("2026-11", "2026-11-01")):
        header = REGISTER_LAYOUTS[layout]
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(header)
        writer.writerow([cells.get(column, "n/a") for column in header])
        _write_register(paths, as_of, buffer.getvalue().encode("utf-8"))
    load_all(paths)
    columns = "project_id, vegetation_fuel_mapping_file_url, declaration_statements"
    assert _snapshot_rows(paths, "2026-09-01", columns) == [("EOP100754", None, None)]
    assert _snapshot_rows(paths, "2026-11-01", columns) == [("EOP100754", "n/a", link)]


def test_vegetation_trend_ddl_matches_trend_row() -> None:
    con = duckdb.connect()
    try:
        con.execute("create schema raw")
        con.execute(VEGETATION_TREND_DDL)
        columns = [
            row[0]
            for row in con.sql(
                "select column_name from information_schema.columns "
                "where table_schema = 'raw' and table_name = 'vegetation_trend' "
                "order by ordinal_position"
            ).fetchall()
        ]
    finally:
        con.close()
    assert columns == [field.name for field in fields(s2_trend.TrendRow)]


def _trend_rows(paths: Paths) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.sql(
            "select project_id, year, extent, load_units, valid_pixels "
            "from raw.vegetation_trend order by project_id, year"
        ).fetchall()
    finally:
        con.close()


def test_load_fills_the_pooling_columns_of_a_file_written_before_pooling(paths: Paths) -> None:
    legacy = pd.read_parquet(paths.vegetation_trend)
    assert "extent" not in legacy.columns  # the committed fixture predates pooling
    load_all(paths)
    filled = s2_trend.with_trend_defaults(legacy).sort_values(["project_id", "year"])
    expected = [
        (r.project_id, r.year, r.extent, r.load_units, r.valid_pixels) for r in filled.itertuples()
    ]
    assert _trend_rows(paths) == expected
    assert {row[2:] for row in expected} == {("project_area", 1, 10_800)}


def test_load_keeps_the_pooling_columns_of_a_pooled_file(paths: Paths) -> None:
    table = s2_trend.with_trend_defaults(pd.read_parquet(paths.vegetation_trend))
    table["load_units"] = 3
    table["valid_pixels"] = 7
    table.to_parquet(paths.vegetation_trend, index=False)
    load_all(paths)
    assert {row[2:] for row in _trend_rows(paths)} == {("project_area", 3, 7)}


def test_absent_columns_name_what_each_layout_lacks(paths: Paths) -> None:
    _write_register(paths, "2024-04-12", HISTORICAL_FIXTURE.read_bytes())
    load_all(paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        absent = dict(
            con.execute(
                "select distinct as_of::varchar, absent_columns from raw.register_snapshots"
            ).fetchall()
        )
    finally:
        con.close()
    lacked = source_columns(list(REGISTER_LAYOUTS["2024-04"]))
    assert absent["2024-04-12"] == [
        column for header, column in REGISTER_COLUMNS.items() if header not in lacked
    ]
    assert {"agent", "crediting_period_end", "permanence_start", "project_suppressors"} <= set(
        absent["2024-04-12"]
    )
    assert absent["2026-10-20"] == ["vegetation_fuel_mapping_file_url", "declaration_statements"]
