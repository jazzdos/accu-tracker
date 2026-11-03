"""One contract date in several register spellings must not flip the snapshot."""

import csv
from datetime import date
from pathlib import Path

import duckdb
import pytest

from accu_tracker.config import Paths
from accu_tracker.load import connect, load_register
from accu_tracker.snapshots import snapshot_all
from tests.fixture_root import FIXTURES, REGISTER_FILENAME

AS_OFS = ("2026-08-20", "2026-09-20", "2026-10-20")
SPELLING = "EOP100636"
REAL_CHANGE = "EOP100638"
MULTI_VALUE = "EOP100644"
UNPARSEABLE = "EOP100646"
UNTOUCHED = "EOP100702"

# project id -> contracted_on text in each of the three captures
CONTRACTED_ON = {
    SPELLING: ("Apr-15", "1/04/2015", "42095"),
    REAL_CHANGE: ("Jun-18", "Jun-18", "Jul-18"),
    MULTI_VALUE: ("Nov-15, Jun-18",) * 3,
    UNPARSEABLE: ("TBC",) * 3,
}


def _write_capture(dest: Path, index: int) -> None:
    with (FIXTURES / "register_2026-10-20.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    for row in rows:
        if row["Project ID"] in CONTRACTED_ON:
            row["Contracted on"] = CONTRACTED_ON[row["Project ID"]][index]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture(scope="module")
def paths(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    root = tmp_path_factory.mktemp("contract_dates")
    for index, as_of in enumerate(AS_OFS):
        _write_capture(root / "raw" / "register" / as_of / REGISTER_FILENAME, index)
    paths = Paths(root=root)
    con = connect(paths)
    try:
        load_register(con, paths)
    finally:
        con.close()
    snapshot_all(paths)
    return paths


def _query(paths: Paths, sql: str, params: list[object] | None = None) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(sql, params or []).fetchall()
    finally:
        con.close()


def _staged(paths: Paths, project_id: str) -> list[object]:
    rows = _query(
        paths,
        "select contracted_on from staging.stg_register where project_id = ? order by as_of",
        [project_id],
    )
    return [row[0] for row in rows]


def test_three_spellings_of_one_date_keep_one_snapshot_row(paths: Paths) -> None:
    rows = _query(
        paths,
        "select contracted_on, dbt_valid_to, cast(dbt_valid_from as date) "
        "from snapshots.snap_project where project_id = ?",
        [SPELLING],
    )
    assert rows == [("2015-04-01", None, date(2026, 8, 20))]


def test_a_real_change_of_contract_date_still_opens_a_row(paths: Paths) -> None:
    rows = _query(
        paths,
        "select contracted_on from snapshots.snap_project where project_id = ? "
        "order by dbt_valid_from",
        [REAL_CHANGE],
    )
    assert rows == [("2018-06-01",), ("2018-07-01",)]


def test_only_the_real_change_adds_a_snapshot_row(paths: Paths) -> None:
    projects = _query(paths, "select count(distinct project_id) from staging.stg_register")[0][0]
    rows = _query(paths, "select count(*) from snapshots.snap_project")[0][0]
    assert rows == projects + 1


def test_staging_normalises_contract_dates(paths: Paths) -> None:
    assert _staged(paths, SPELLING) == ["2015-04-01"] * 3
    assert _staged(paths, MULTI_VALUE) == ["2015-11-01, 2018-06-01"] * 3
    assert _staged(paths, UNPARSEABLE) == ["TBC"] * 3
    assert _staged(paths, UNTOUCHED) == [None] * 3
