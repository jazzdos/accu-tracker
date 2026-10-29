from pathlib import Path

import duckdb
import pandas as pd
import pytest

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.schema import REGISTER_COLUMNS, check_header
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


def test_register_columns_cover_the_73_headers() -> None:
    assert len(REGISTER_COLUMNS) == 73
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
    assert counts == {"register_snapshots": 41, "boundaries": 5, "vegetation_trend": 54}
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
    finally:
        con.close()


def test_load_all_is_idempotent(paths: Paths) -> None:
    assert load_all(paths) == load_all(paths)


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
            for name in ("register_snapshots", "boundaries", "vegetation_trend")
        }
    finally:
        con.close()
    assert {name: row[0] for name, row in counts.items() if row} == good
