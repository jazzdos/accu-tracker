"""A capture that first adds a tracked column must not open history rows on its own."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import pytest
import yaml

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.schema import HEADER_ALIASES, REGISTER_LAYOUTS
from accu_tracker.snapshots import PROJECT_DIR, build, snapshot_all
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    FIXTURES,
    REGISTER_FILENAME,
    build_fixture_root,
)

BEFORE = "2025-04-17"  # layout 2024-10 lacks the four added tracked columns
BOUNDARY = "2025-07-01"  # layout 2025-07 is the first to carry them
AFTER = "2025-11-11"
FIRST_FIXTURE = "2026-10-20"
LATEST = "2026-11-20"
# as_of -> (header layout, register fixture whose rows the capture is written from)
CAPTURES = {
    BEFORE: ("2024-10", FIRST_FIXTURE),
    BOUNDARY: ("2025-07", FIRST_FIXTURE),
    AFTER: ("2025-11", FIRST_FIXTURE),
    FIRST_FIXTURE: ("2026-09", FIRST_FIXTURE),
    LATEST: ("2026-11", LATEST),
}

UNCHANGED = "EOP100636"
CHANGED_AT_BOUNDARY = "EOP100638"
CHANGED_AFTER_BOUNDARY = "EOP101147"
FILLED_AFTER_BOUNDARY = "EOP101162"
EXISTING_COLUMN_FILLED = "EOP100754"
GONE_BEFORE_BOUNDARY = "ERF999001"

AGENT = "Agent"
SUPPRESSORS = "Project suppressors, if applicable"
PROPONENT = "Project Proponent"
PERMANENCE_FINISH = "Finish date of permanence period, if applicable"
VEGETATION_FUEL = "Vegetation fuel type mapping file URL"
DECLARATION = "Declaration statements"
DECLARATION_LINK = "https://example.invalid/declaration.pdf"
# The register fixtures have 73 columns; layout 2026-11 adds these two.
ADDED_IN_2026_11 = {VEGETATION_FUEL: "n/a", DECLARATION: "n/a"}

# project id -> header -> cell, in every capture whose layout has the header
EVERY_CAPTURE = {
    UNCHANGED: {SUPPRESSORS: "Fixture suppressor"},
    CHANGED_AFTER_BOUNDARY: {AGENT: "Later Agent"},
}
# as_of -> project id -> header -> cell, replacing that project's EVERY_CAPTURE entry
EDITS = {
    BEFORE: {
        CHANGED_AT_BOUNDARY: {PROPONENT: "Earlier Proponent"},
        EXISTING_COLUMN_FILLED: {PERMANENCE_FINISH: "n/a"},
    },
    BOUNDARY: {
        CHANGED_AFTER_BOUNDARY: {AGENT: "Earlier Agent"},
        FILLED_AFTER_BOUNDARY: {AGENT: "n/a"},
    },
    LATEST: {
        UNCHANGED: {**EVERY_CAPTURE[UNCHANGED], DECLARATION: DECLARATION_LINK},
    },
}
# The two register fixtures give 24 rows; each of the five projects below adds one.
EXPECTED_ROWS = 24 + 5


def _write_capture(dest: Path, as_of: str) -> None:
    layout, fixture = CAPTURES[as_of]
    with (FIXTURES / f"register_{fixture}.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    if as_of == BEFORE:
        rows.append({**rows[0], "Project ID": GONE_BEFORE_BOUNDARY})
    edits = {**EVERY_CAPTURE, **EDITS.get(as_of, {})}
    header = REGISTER_LAYOUTS[layout]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            cells = {**ADDED_IN_2026_11, **row, **edits.get(row["Project ID"], {})}
            writer.writerow([cells[HEADER_ALIASES.get(column, column)] for column in header])


@dataclass(frozen=True)
class Built:
    paths: Paths
    raw_bytes: dict[Path, bytes]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Built:
    root = build_fixture_root(tmp_path_factory.mktemp("layout-columns"))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    for as_of in CAPTURES:
        _write_capture(paths.raw / "register" / as_of / REGISTER_FILENAME, as_of)
    raw_bytes = {path: path.read_bytes() for path in (paths.raw / "register").rglob("*.csv")}
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return Built(paths=paths, raw_bytes=raw_bytes)


def _query(built: Built, sql: str, params: list[object] | None = None) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(built.paths.duckdb), read_only=True)
    try:
        return con.execute(sql, params or []).fetchall()
    finally:
        con.close()


def _history(built: Built, column: str, project_id: str) -> list[tuple[object, ...]]:
    return _query(
        built,
        f"select {column}, cast(dbt_valid_from as date), cast(dbt_valid_to as date) "
        "from snapshots.snap_project where project_id = ? order by dbt_valid_from",
        [project_id],
    )


def test_unchanged_project_opens_no_row_at_the_boundary(built: Built) -> None:
    assert _history(built, "agent", UNCHANGED) == [
        ("PF Olsen (Aus) Pty Ltd", date(2025, 4, 17), None)
    ]


def test_current_row_and_dimension_carry_the_latest_value(built: Built) -> None:
    columns = "agent, crediting_period_end, permanence_start, project_suppressors"
    expected = [
        ("PF Olsen (Aus) Pty Ltd", date(2035, 6, 30), date(2013, 11, 22), "Fixture suppressor")
    ]
    for relation, current in (
        ("snapshots.snap_project", "dbt_valid_to is null"),
        ("marts.dim_project", "is_current"),
        ("staging.stg_register_current", "true"),
    ):
        sql = f"select {columns} from {relation} where project_id = ? and {current}"
        assert _query(built, sql, [UNCHANGED]) == expected


def test_no_current_row_differs_from_the_latest_capture(built: Built) -> None:
    config = yaml.safe_load((PROJECT_DIR / "dbt_project.yml").read_text())
    differs = " or ".join(
        f"h.{column} is distinct from l.{column}" for column in config["vars"]["tracked_columns"]
    )
    for relation, current in (
        ("snapshots.snap_project", "h.dbt_valid_to is null"),
        ("marts.dim_project", "h.is_current"),
    ):
        sql = (
            f"select count(*) from {relation} h "
            "join staging.stg_register_current l using (project_id) "
            f"where {current} and ({differs})"
        )
        assert _query(built, sql) == [(0,)]


def test_real_change_at_the_boundary_in_another_column_still_opens_a_row(built: Built) -> None:
    agent = "PF Olsen (Aus) Pty Limited"
    rows = _query(
        built,
        "select proponent, agent, cast(dbt_valid_from as date), cast(dbt_valid_to as date) "
        "from snapshots.snap_project where project_id = ? order by dbt_valid_from",
        [CHANGED_AT_BOUNDARY],
    )
    assert rows == [
        ("Earlier Proponent", agent, date(2025, 4, 17), date(2025, 7, 1)),
        ("ACCU Asset Management Pty Ltd", agent, date(2025, 7, 1), None),
    ]


def test_real_change_in_the_added_column_after_the_boundary_still_opens_a_row(
    built: Built,
) -> None:
    assert _history(built, "agent", CHANGED_AFTER_BOUNDARY) == [
        ("Earlier Agent", date(2025, 4, 17), date(2025, 11, 11)),
        ("Later Agent", date(2025, 11, 11), None),
    ]


def test_carried_value_is_the_boundary_value_even_when_null(built: Built) -> None:
    assert _history(built, "agent", FILLED_AFTER_BOUNDARY) == [
        (None, date(2025, 4, 17), date(2025, 11, 11)),
        ("Corporate Carbon Advisory Pty Ltd", date(2025, 11, 11), None),
    ]


def test_null_to_value_in_a_column_every_layout_has_still_opens_a_row(built: Built) -> None:
    assert _history(built, "permanence_finish", EXISTING_COLUMN_FILLED) == [
        (None, date(2025, 4, 17), date(2025, 7, 1)),
        (date(2040, 1, 11), date(2025, 7, 1), None),
    ]


def test_project_with_no_capture_carrying_the_column_stays_null(built: Built) -> None:
    assert _history(built, "agent", GONE_BEFORE_BOUNDARY) == [(None, date(2025, 4, 17), None)]


def test_row_count_is_the_fixture_history_plus_the_real_changes(built: Built) -> None:
    assert _query(built, "select count(*) from snapshots.snap_project") == [(EXPECTED_ROWS,)]


def test_only_the_tracked_model_holds_written_back_values(built: Built) -> None:
    sql = "select agent from {} where project_id = ? and as_of = ?"
    params: list[object] = [UNCHANGED, date(2025, 4, 17)]
    assert _query(built, sql.format("raw.register_snapshots"), params) == [(None,)]
    assert _query(built, sql.format("staging.stg_register"), params) == [(None,)]
    assert _query(built, sql.format("staging.stg_register_tracked"), params) == [
        ("PF Olsen (Aus) Pty Ltd",)
    ]


def test_staging_carries_the_2026_11_columns(built: Built) -> None:
    sql = (
        "select vegetation_fuel_mapping_file_url, declaration_statements "
        "from staging.stg_register where project_id = ? and as_of = ?"
    )
    assert _query(built, sql, [UNCHANGED, date(2026, 10, 20)]) == [(None, None)]
    assert _query(built, sql, [UNCHANGED, date(2026, 11, 20)]) == [(None, DECLARATION_LINK)]


def test_raw_snapshot_files_are_unchanged(built: Built) -> None:
    assert {path: path.read_bytes() for path in built.raw_bytes} == built.raw_bytes
