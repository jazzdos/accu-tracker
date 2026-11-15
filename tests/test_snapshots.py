import csv
import json
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import pytest

from accu_tracker.config import Paths
from accu_tracker.load import connect, load_register
from accu_tracker.snapshots import (
    OFFSETS_SELECTOR,
    PROJECT_DIR,
    DbtError,
    build,
    reset_snapshot_history,
    run_dbt,
    snapshot_all,
)
from tests.fixture_root import FIXTURES, REGISTER_FILENAME

NEWER = "2026-11-20"
OLDER = "2026-09-20"
BACKFILLED_PROJECT = "EOP100702"


def test_project_dir_is_the_repo_dbt_folder() -> None:
    assert PROJECT_DIR.name == "dbt"
    assert (PROJECT_DIR / "dbt_project.yml").is_file()
    assert (PROJECT_DIR / "profiles.yml").is_file()


def test_run_dbt_builds_the_command_and_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, object] = {}

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("accu_tracker.snapshots.dbt_executable", lambda: "/fake/dbt")
    paths = Paths(root=tmp_path, duckdb_override=tmp_path / "x.duckdb")
    run_dbt(["snapshot", "--vars", json.dumps({"as_of": "2026-10-20"})], paths=paths)
    command = captured["command"]
    assert isinstance(command, list)
    assert command[0] == "/fake/dbt"
    assert command[1:4] == ["--quiet", "--no-use-colors", "--log-path"]
    assert "snapshot" in command
    assert command[-4:] == ["--project-dir", str(PROJECT_DIR), "--profiles-dir", str(PROJECT_DIR)]
    env = captured["env"]
    assert isinstance(env, dict)
    assert env["ACCU_TRACKER_DUCKDB"] == str(tmp_path / "x.duckdb")


def test_run_dbt_raises_with_output_on_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "Failure in test x", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("accu_tracker.snapshots.dbt_executable", lambda: "/fake/dbt")
    with pytest.raises(DbtError, match="Failure in test x"):
        run_dbt(["build"], paths=Paths(root=tmp_path))


def _lay_out(root: Path, snapshots: dict[str, Path]) -> Paths:
    for as_of, source in snapshots.items():
        folder = root / "raw" / "register" / as_of
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, folder / REGISTER_FILENAME)
    return Paths(root=root)


def _load(paths: Paths) -> None:
    con = connect(paths)
    try:
        load_register(con, paths)
    finally:
        con.close()


def _older_snapshot(dest: Path) -> Path:
    """The 2026-10-20 fixture with one tracked column (proponent) changed for one project."""
    with (FIXTURES / "register_2026-10-20.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    for row in rows:
        if row["Project ID"] == BACKFILLED_PROJECT:
            row["Project Proponent"] = "Older Proponent"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return dest


def _snap_rows(paths: Paths) -> list[tuple[object, ...]]:
    """Every column of the snapshot table, sorted.

    No column depends on the wall clock: ``snapshot_at`` and ``dbt_updated_at`` are the
    ``as_of`` cast to a timestamp, ``dbt_valid_from`` and ``dbt_valid_to`` come from
    ``as_of`` values, and ``dbt_scd_id`` hashes ``project_id`` and ``snapshot_at``. Rows
    from two different databases are therefore comparable without excluding a column.
    """
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(
            "select * from snapshots.snap_project order by project_id, dbt_valid_from, dbt_scd_id"
        ).fetchall()
    finally:
        con.close()


@dataclass(frozen=True)
class Backfilled:
    incremental: Paths
    fresh: Paths


@pytest.fixture(scope="module")
def backfilled(tmp_path_factory: pytest.TempPathFactory) -> Backfilled:
    newer = {NEWER: FIXTURES / f"register_{NEWER}.csv"}
    base = tmp_path_factory.mktemp("snapshots")
    older = {OLDER: _older_snapshot(base / "older" / "register.csv")}

    incremental = _lay_out(base / "incremental", newer)
    _load(incremental)
    snapshot_all(incremental)
    _lay_out(incremental.root, older)
    _load(incremental)
    snapshot_all(incremental)

    fresh = _lay_out(base / "fresh", {**newer, **older})
    _load(fresh)
    snapshot_all(fresh)
    return Backfilled(incremental=incremental, fresh=fresh)


def test_backfilling_an_older_snapshot_matches_a_fresh_load(backfilled: Backfilled) -> None:
    rows = _snap_rows(backfilled.incremental)
    assert rows == _snap_rows(backfilled.fresh)
    assert len(rows) == 24
    assert any("Older Proponent" in row for row in rows)


def test_older_row_ends_where_the_newer_row_starts(backfilled: Backfilled) -> None:
    con = duckdb.connect(str(backfilled.incremental.duckdb), read_only=True)
    try:
        rows = con.execute(
            "select proponent, cast(dbt_valid_from as date), cast(dbt_valid_to as date) "
            "from snapshots.snap_project where project_id = ? order by dbt_valid_from",
            [BACKFILLED_PROJECT],
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 2
    older, newer = rows
    assert older == ("Older Proponent", date(2026, 9, 20), date(2026, 11, 20))
    assert newer[1:] == (date(2026, 11, 20), None)
    assert older[2] == newer[1]


def test_snapshot_all_twice_leaves_the_row_count_unchanged(backfilled: Backfilled) -> None:
    def count() -> int:
        con = duckdb.connect(str(backfilled.incremental.duckdb), read_only=True)
        try:
            return len(con.execute("select * from snapshots.snap_project").fetchall())
        finally:
            con.close()

    before = count()
    snapshot_all(backfilled.incremental)
    assert count() == before == 24


def test_reset_snapshot_history_is_a_no_op_without_the_table(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path, duckdb_override=tmp_path / "empty.duckdb")
    duckdb.connect(str(paths.duckdb)).close()
    reset_snapshot_history(paths)

    con = duckdb.connect(str(paths.duckdb))
    try:
        con.execute("create schema snapshots")
        con.execute("create table snapshots.snap_project as select 1 as project_id")
    finally:
        con.close()
    reset_snapshot_history(paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        found = con.execute(
            "select count(*) from information_schema.tables "
            "where table_schema = 'snapshots' and table_name = 'snap_project'"
        ).fetchone()
    finally:
        con.close()
    assert found == (0,)


def test_build_passes_select_and_exclude_to_dbt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recorded: list[list[str]] = []

    def fake_run_dbt(args: Sequence[str], **kwargs: object) -> None:
        recorded.append(list(args))

    monkeypatch.setattr("accu_tracker.snapshots.run_dbt", fake_run_dbt)
    paths = Paths(root=tmp_path)
    selector = (OFFSETS_SELECTOR,)
    results = [
        build(paths, project_dir=tmp_path),
        build(paths, project_dir=tmp_path, exclude=selector),
        build(paths, project_dir=tmp_path, select=selector),
        build(paths, project_dir=tmp_path, select=selector, exclude=selector),
    ]
    assert results == [[], [], [], []]
    assert recorded == [
        ["build"],
        ["build", "--exclude", "tag:offsets"],
        ["build", "--select", "tag:offsets"],
        ["build", "--select", "tag:offsets", "--exclude", "tag:offsets"],
    ]


def _dbt_ls(tmp_path: Path, selection: list[str]) -> list[dict[str, object]]:
    args = ["ls", *selection]
    for kind in ("model", "snapshot", "test"):
        args += ["--resource-type", kind]
    args += ["--output", "json", "--output-keys", "name", "tags"]
    result = run_dbt(args, paths=Paths(root=tmp_path))
    return [
        json.loads(line) for line in result.stdout.splitlines() if line.lstrip().startswith("{")
    ]


def test_accu_build_selection_holds_no_offsets_node(tmp_path: Path) -> None:
    accu = _dbt_ls(tmp_path, ["--exclude", OFFSETS_SELECTOR])
    names = [str(node["name"]) for node in accu]
    assert names
    assert "dim_project" in names
    assert not [name for name in names if "offset" in name]
    assert not [node for node in accu if "offsets" in node["tags"]]  # type: ignore[operator]
    offsets = {str(node["name"]) for node in _dbt_ls(tmp_path, ["--select", OFFSETS_SELECTOR])}
    assert {"dim_offset", "snap_offset"} <= offsets
