"""A register snapshot in a historical layout builds through dbt with every test passing."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from datetime import date

import duckdb
import pytest

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.snapshots import build, snapshot_all
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    FIXTURES,
    REGISTER_FILENAME,
    build_fixture_root,
)

HISTORICAL_AS_OF = "2024-04-12"


@pytest.fixture(scope="module")
def backfilled(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """Fixture root plus a 2024-04-12 snapshot with Excel serial dates and absent columns."""
    root = build_fixture_root(tmp_path_factory.mktemp("accu-backfill"))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    folder = paths.raw / "register" / HISTORICAL_AS_OF
    folder.mkdir(parents=True)
    shutil.copy(FIXTURES / "register_historical_2024-04.csv", folder / REGISTER_FILENAME)
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


@pytest.fixture
def con(backfilled: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect(str(backfilled.duckdb), read_only=True)
    try:
        yield connection
    finally:
        connection.close()


def test_history_starts_at_the_historical_snapshot(con: duckdb.DuckDBPyConnection) -> None:
    row = con.sql("select cast(min(dbt_valid_from) as date) from snapshots.snap_project").fetchone()
    assert row == (date(2024, 4, 12),)


def test_serials_and_slash_dates_parse_and_absent_columns_are_null(
    con: duckdb.DuckDBPyConnection,
) -> None:
    rows = {
        row[0]: row[1:]
        for row in con.sql(
            "select project_id, date_registered, permanence_finish, supplementary_information, "
            "agent, project_activities, kaccu_fy2026_27 from staging.stg_register "
            "where as_of = date '2024-04-12'"
        ).fetchall()
    }
    assert rows["ERF101339"][:2] == (date(2012, 8, 17), date(2040, 1, 11))
    assert rows["EOP100754"] == (
        date(2014, 1, 14),
        None,
        "https://example.invalid/supplementary.zip",
        None,
        None,
        0,
    )


def test_dimension_history_reaches_back_to_the_historical_snapshot(
    con: duckdb.DuckDBPyConnection,
) -> None:
    row = con.sql(
        "select min(valid_from) from marts.dim_project where project_id = 'EOP100754'"
    ).fetchone()
    assert row == (date(2024, 4, 12),)
