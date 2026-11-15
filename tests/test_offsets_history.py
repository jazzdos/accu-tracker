"""Type-2 offsets history: snapshots.snap_offset and marts.dim_offset, replayed by the CLI.

The fixture has two offsets snapshots (tests/fixtures/offsets/README.md). Between 2026-10-15
and 2026-11-15: 900002 changes condition status, 900003 moves a vertex, 900005 only rotates its
ring start and gains float noise, 900007 is removed and 900011 is new.
"""

import contextlib
import dataclasses
import io
import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from accu_tracker import snapshots
from accu_tracker.boundaries import curate
from accu_tracker.cli import build_parser, main
from accu_tracker.config import Paths
from accu_tracker.load import load_tables
from accu_tracker.offsets import curate_offsets
from accu_tracker.snapshots import PROJECT_DIR, DbtError, run_dbt, snapshot_offsets
from tests.fixture_root import build_fixture_root, lay_offsets_snapshots

AS_OFS = ("2026-10-15", "2026-11-15")
TRACKED = [
    "offset_type",
    "condition_status",
    "stated_area_ha",
    "security_arrangements",
    "governance_arrangements",
    "delivery_agent",
    "decision_date",
    "decision_number",
    "project_number",
    "project_name",
    "proponent",
    "project_status",
    "statutory_process",
    "geometry_fingerprint",
]
DIM_COLUMNS = ["offset_sk", "offset_id", *TRACKED, "valid_from", "valid_to", "is_current"]
SNAP_OFFSET_ROWS = (
    "select * from snapshots.snap_offset order by offset_id, dbt_valid_from, dbt_scd_id"
)
SNAP_PROJECT_ROWS = (
    "select * from snapshots.snap_project order by project_id, dbt_valid_from, dbt_scd_id"
)
DIM_ROWS = "select * from marts.dim_offset order by offset_id, valid_from"


def _cli(paths: Paths, *args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["--data-root", str(paths.root), *args])
    return code, out.getvalue()


def _rows(paths: Paths, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(sql, list(params)).fetchall()
    finally:
        con.close()


def _curated_root(dest: Path, offsets_as_ofs: tuple[str, ...]) -> Paths:
    root = build_fixture_root(dest)
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    if offsets_as_ofs:
        lay_offsets_snapshots(root, offsets_as_ofs)
        for as_of in offsets_as_ofs:
            curate_offsets(paths, as_of)
    return paths


def _copy(paths: Paths, tmp_path: Path) -> Paths:
    root = tmp_path / "copy"
    shutil.copytree(paths.root, root)
    return Paths(root=root)


@dataclasses.dataclass(frozen=True)
class History:
    paths: Paths
    snapshot_stdout: str
    dim_after_snapshot: list[tuple[Any, ...]]


@pytest.fixture(scope="module")
def history(tmp_path_factory: pytest.TempPathFactory) -> History:
    paths = _curated_root(tmp_path_factory.mktemp("offsets-history") / "data", AS_OFS)
    assert _cli(paths, "load")[0] == 0
    assert _cli(paths, "dbt", "snapshot-all")[0] == 0
    code, stdout = _cli(paths, "dbt", "snapshot-offsets")
    assert code == 0
    dim = _rows(paths, DIM_ROWS)
    assert _cli(paths, "dbt", "build")[0] == 0
    return History(paths=paths, snapshot_stdout=stdout, dim_after_snapshot=dim)


def _offset_rows(paths: Paths, offset_id: str, columns: str) -> list[tuple[Any, ...]]:
    return _rows(
        paths,
        f"select {columns} from marts.dim_offset where offset_id = ? order by valid_from",
        (offset_id,),
    )


def test_offset_tracked_columns_var() -> None:
    project = yaml.safe_load(Path("dbt/dbt_project.yml").read_text())
    assert project["vars"]["offset_tracked_columns"] == TRACKED
    assert project["vars"]["offsets_as_of"] is None


def test_snapshot_offsets_cli_reports_both_dates(history: History) -> None:
    assert "snapshotted 2 offsets dates: 2026-10-15, 2026-11-15" in history.snapshot_stdout


def test_rows_per_offset(history: History) -> None:
    counts = dict(
        _rows(history.paths, "select offset_id, count(*) from marts.dim_offset group by 1")
    )
    assert counts == {
        "900001": 1,
        "900002": 2,
        "900003": 2,
        "900004": 1,
        "900005": 1,
        "900006": 1,
        "900007": 1,
        "900008": 1,
        "900009": 1,
        "900010": 1,
        "900011": 1,
    }


def test_condition_status_change_opens_a_row(history: History) -> None:
    rows = _offset_rows(
        history.paths, "900002", "condition_status, valid_from, valid_to, is_current"
    )
    assert rows == [
        ("Current", date(2026, 10, 15), date(2026, 11, 15), False),
        ("Complete", date(2026, 11, 15), None, True),
    ]


def test_moved_vertex_opens_a_row_through_the_fingerprint(history: History) -> None:
    rows = _offset_rows(history.paths, "900003", ", ".join(TRACKED))
    assert len(rows) == 2
    fingerprint = TRACKED.index("geometry_fingerprint")
    assert rows[0][fingerprint] != rows[1][fingerprint]
    others = [index for index in range(len(TRACKED)) if index != fingerprint]
    assert [rows[0][index] for index in others] == [rows[1][index] for index in others]


def test_rotated_ring_and_float_noise_open_no_row(history: History) -> None:
    rows = _offset_rows(history.paths, "900005", "valid_from, is_current")
    assert rows == [(date(2026, 10, 15), True)]


def test_new_offset_starts_at_its_first_snapshot(history: History) -> None:
    rows = _offset_rows(history.paths, "900011", "valid_from, is_current")
    assert rows == [(date(2026, 11, 15), True)]


def test_removed_offset_is_closed_and_has_no_current_row(history: History) -> None:
    rows = _offset_rows(history.paths, "900007", "valid_from, valid_to, is_current")
    assert rows == [(date(2026, 10, 15), date(2026, 11, 15), False)]
    current = _rows(
        history.paths,
        "select count(*) from marts.dim_offset where is_current and offset_id = '900007'",
    )
    assert current == [(0,)]
    removed = _rows(
        history.paths,
        "select as_of, on_register from snapshots.snap_offset "
        "where offset_id = '900007' and not on_register",
    )
    assert removed == [(date(2026, 11, 15), False)]
    assert _rows(history.paths, "select count(*) from snapshots.snap_offset") == [(14,)]


def test_unchanged_and_residual_impact_offsets_have_one_row(history: History) -> None:
    for offset_id in ("900001", "900009"):
        rows = _offset_rows(history.paths, offset_id, "valid_from, is_current")
        assert rows == [(date(2026, 10, 15), True)], offset_id


def test_current_rows_match_the_latest_snapshot(history: History) -> None:
    current = {
        row[0]
        for row in _rows(history.paths, "select offset_id from marts.dim_offset where is_current")
    }
    latest = {
        row[0]
        for row in _rows(
            history.paths,
            "select offset_id from staging.stg_offsets where as_of = date '2026-11-15'",
        )
    }
    assert current == latest
    differs = " or ".join(f"d.{col} is distinct from s.{col}" for col in TRACKED)
    mismatched = _rows(
        history.paths,
        "select d.offset_id from marts.dim_offset d "
        "join staging.stg_offsets s on s.offset_id = d.offset_id and s.as_of = date '2026-11-15' "
        f"where d.is_current and ({differs})",
    )
    assert mismatched == []


def test_dim_offset_columns_are_documented(history: History) -> None:
    built = [
        row[0]
        for row in _rows(
            history.paths,
            "select column_name from information_schema.columns "
            "where table_schema = 'marts' and table_name = 'dim_offset' order by ordinal_position",
        )
    ]
    assert built == DIM_COLUMNS
    schema = yaml.safe_load(Path("dbt/models/marts/schema.yml").read_text())
    model = next(m for m in schema["models"] if m["name"] == "dim_offset")
    assert str(model.get("description", "")).strip()
    assert {column["name"] for column in model["columns"]} == set(DIM_COLUMNS)
    for column in model["columns"]:
        assert str(column.get("description", "")).strip(), column["name"]


def test_build_leaves_dim_offset_unchanged(history: History) -> None:
    assert _rows(history.paths, DIM_ROWS) == history.dim_after_snapshot


def test_offsets_tag_lists_snapshot_model_and_tests(history: History) -> None:
    result = run_dbt(
        [
            "ls",
            "--select",
            "tag:offsets",
            "--output",
            "json",
            "--output-keys",
            "name",
            "resource_type",
        ],
        paths=history.paths,
    )
    nodes = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    types = {node["name"]: node["resource_type"] for node in nodes}
    assert types["snap_offset"] == "snapshot"
    expected = {
        "dim_offset",
        "assert_one_current_row_per_offset",
        "assert_no_overlapping_offset_validity",
        "assert_offset_valid_from_matches_as_of",
        "unique_dim_offset_offset_sk",
        "not_null_dim_offset_offset_sk",
        "not_null_dim_offset_offset_id",
        "not_null_dim_offset_valid_from",
        "not_null_dim_offset_is_current",
    }
    assert expected <= set(types)


@pytest.mark.parametrize(
    ("name", "tamper"),
    [
        (
            "assert_one_current_row_per_offset",
            "update marts.dim_offset set is_current = true where offset_id = '900002'",
        ),
        (
            "assert_no_overlapping_offset_validity",
            "update marts.dim_offset set valid_to = null "
            "where offset_id = '900002' and valid_from = date '2026-10-15'",
        ),
        (
            "assert_offset_valid_from_matches_as_of",
            "update marts.dim_offset set valid_from = date '2026-10-16' where offset_id = '900001'",
        ),
    ],
)
def test_history_dbt_tests_fail_on_a_broken_dimension(
    history: History, tmp_path: Path, name: str, tamper: str
) -> None:
    copy = _copy(history.paths, tmp_path)
    con = duckdb.connect(str(copy.duckdb))
    try:
        con.execute(tamper)
    finally:
        con.close()
    with pytest.raises(DbtError, match=name):
        run_dbt(["test", "--select", name], paths=copy)


def test_snapshot_offsets_twice_gives_identical_rows(history: History, tmp_path: Path) -> None:
    copy = _copy(history.paths, tmp_path)
    snapshot_offsets(copy)
    assert _rows(copy, SNAP_OFFSET_ROWS) == _rows(history.paths, SNAP_OFFSET_ROWS)


def test_reverse_load_order_gives_the_same_history(history: History, tmp_path: Path) -> None:
    paths = _curated_root(tmp_path / "data", ("2026-11-15",))
    load_tables(paths)
    snapshot_offsets(paths)
    lay_offsets_snapshots(paths.root, ("2026-10-15",))
    curate_offsets(paths, "2026-10-15")
    load_tables(paths)
    snapshot_offsets(paths)
    rows = _rows(paths, SNAP_OFFSET_ROWS)
    assert len(rows) == 14
    assert rows == _rows(history.paths, SNAP_OFFSET_ROWS)


def test_histories_do_not_disturb_each_other(tmp_path: Path) -> None:
    paths = _curated_root(tmp_path / "data", ())
    register = paths.raw / "register" / "2026-11-20"
    holding = tmp_path / "holding"
    holding.mkdir()
    shutil.move(str(register), str(holding / register.name))
    lay_offsets_snapshots(paths.root, ("2026-10-15",))
    curate_offsets(paths, "2026-10-15")
    load_tables(paths)
    snapshots.snapshot_all(paths)
    snapshot_offsets(paths)
    shutil.move(str(holding / register.name), str(register))
    lay_offsets_snapshots(paths.root, ("2026-11-15",))
    curate_offsets(paths, "2026-11-15")
    load_tables(paths)
    projects_before = _rows(paths, SNAP_PROJECT_ROWS)
    offsets_before = _rows(paths, SNAP_OFFSET_ROWS)
    assert _cli(paths, "dbt", "snapshot-offsets")[0] == 0
    assert _rows(paths, SNAP_PROJECT_ROWS) == projects_before
    offsets_after = _rows(paths, SNAP_OFFSET_ROWS)
    assert offsets_after != offsets_before
    assert len(offsets_after) == 14
    assert _cli(paths, "dbt", "snapshot-all")[0] == 0
    assert _rows(paths, SNAP_OFFSET_ROWS) == offsets_after
    assert _rows(paths, SNAP_PROJECT_ROWS) != projects_before
    newer = _rows(
        paths,
        "select count(*) from snapshots.snap_project "
        "where cast(dbt_valid_from as date) = date '2026-11-20'",
    )
    assert newer[0][0] > 0


def test_returning_offset_opens_a_new_row(history: History, tmp_path: Path) -> None:
    copy = _copy(history.paths, tmp_path)
    for curated in (copy.offsets_rows_parquet, copy.offsets_geometry_parquet):
        table = pq.read_table(curated("2026-10-15"))
        index = table.schema.get_field_index("as_of")
        field = table.schema.field(index)
        replaced = pa.array(["2026-12-15"] * table.num_rows, type=field.type)
        table = table.set_column(index, field, replaced)
        destination = curated("2026-12-15")
        destination.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, destination)
    load_tables(copy)
    snapshot_offsets(copy)
    run_dbt(["build", "--select", "tag:offsets"], paths=copy)
    assert _offset_rows(copy, "900007", "valid_from, valid_to, is_current") == [
        (date(2026, 10, 15), date(2026, 11, 15), False),
        (date(2026, 12, 15), None, True),
    ]
    assert _offset_rows(copy, "900011", "valid_from, valid_to, is_current") == [
        (date(2026, 11, 15), date(2026, 12, 15), False)
    ]
    statuses = [row[0] for row in _offset_rows(copy, "900002", "condition_status")]
    assert statuses == ["Current", "Complete", "Current"]
    assert _rows(copy, "select count(*) from marts.dim_offset where is_current") == [(10,)]


def test_snapshot_offsets_command_sequence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[list[str]] = []
    resets: list[str] = []

    def record_run(args: Any, **kwargs: Any) -> None:
        calls.append(list(args))

    def record_reset(paths: Paths, relation: str = "") -> None:
        resets.append(relation)

    monkeypatch.setattr(snapshots, "run_dbt", record_run)
    monkeypatch.setattr(snapshots, "offsets_as_ofs", lambda paths: ["2026-10-15", "2026-11-15"])
    monkeypatch.setattr(snapshots, "reset_snapshot_history", record_reset)
    paths = Paths(root=tmp_path)
    assert snapshot_offsets(paths) == ["2026-10-15", "2026-11-15"]
    replay = ["snapshot", "--select", "snap_offset", "--vars"]
    assert calls == [
        ["run", "--select", "+stg_offsets"],
        [*replay, json.dumps({"offsets_as_of": "2026-10-15"})],
        [*replay, json.dumps({"offsets_as_of": "2026-11-15"})],
        ["run", "--select", "dim_offset"],
    ]
    assert resets == ["snapshots.snap_offset"]

    calls.clear()
    monkeypatch.setattr(snapshots, "register_as_ofs", lambda paths: ["2026-10-20"])
    snapshots.snapshot_all(paths)
    assert calls[-1] == [
        "snapshot",
        "--select",
        "snap_project",
        "--vars",
        json.dumps({"as_of": "2026-10-20"}),
    ]


def test_snapshot_offsets_with_no_offsets_creates_empty_tables(tmp_path: Path) -> None:
    paths = _curated_root(tmp_path / "data", ())
    load_tables(paths)
    code, stdout = _cli(paths, "dbt", "snapshot-offsets")
    assert code == 0
    assert "snapshotted 0 offsets dates: " in stdout
    assert _rows(paths, "select count(*) from snapshots.snap_offset") == [(0,)]
    assert _rows(paths, "select count(*) from marts.dim_offset") == [(0,)]


def test_cli_parser_accepts_dbt_snapshot_offsets() -> None:
    args = build_parser().parse_args(["dbt", "snapshot-offsets"])
    assert args.command == "snapshot-offsets"
    assert args.project_dir == PROJECT_DIR
