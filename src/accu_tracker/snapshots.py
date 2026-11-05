"""Drive dbt as a subprocess: one history snapshot per register ``as_of``, then build.

``snapshot_all`` rebuilds the type-2 history from empty on every call and replays every
register ``as_of`` oldest first. The history is a function of the set of register
snapshots only: adding snapshots in any order gives the same rows as a fresh load, and
running it again changes nothing.

``ACCU_TRACKER_DUCKDB`` tells ``dbt/profiles.yml`` which DuckDB file to open.
The dbt project lives in ``dbt/`` at the repo root, found relative to this
file (editable install) unless ``project_dir`` is passed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import duckdb

from accu_tracker.config import DUCKDB_ENV, Paths

PROJECT_DIR = Path(__file__).resolve().parents[2] / "dbt"
# Schema from dbt_project.yml (`+schema: snapshots`) plus the snapshot name.
SNAPSHOT_RELATION = "snapshots.snap_project"


class DbtError(RuntimeError):
    """dbt exited non-zero; the message carries its stdout and stderr."""


def dbt_executable() -> str:
    found = shutil.which("dbt")
    if found:
        return found
    sibling = Path(sys.executable).with_name("dbt")
    if sibling.exists():
        return str(sibling)
    raise DbtError(
        "dbt executable not found; the accu-tracker environment needs dbt-core and dbt-duckdb"
    )


def run_dbt(
    args: Sequence[str], *, paths: Paths, project_dir: Path = PROJECT_DIR
) -> subprocess.CompletedProcess[str]:
    """Run ``dbt <args>`` against ``paths.duckdb``; raise ``DbtError`` on failure."""
    command = [
        dbt_executable(),
        "--quiet",
        "--no-use-colors",
        "--log-path",
        str(project_dir / "logs"),
        *args,
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    env = {**os.environ, DUCKDB_ENV: str(paths.duckdb)}
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise DbtError(
            f"dbt {' '.join(args)} failed (exit {result.returncode})\n"
            f"{result.stdout}\n{result.stderr}"
        )
    return result


def register_as_ofs(paths: Paths) -> list[str]:
    """Distinct register snapshot dates in ``raw.register_snapshots``, oldest first."""
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.sql("select distinct as_of from raw.register_snapshots order by 1").fetchall()
    finally:
        con.close()
    return [row[0].isoformat() for row in rows]


def reset_snapshot_history(paths: Paths) -> None:
    """Drop the snapshot table so the replay rebuilds history from empty.

    A no-op when the schema or the table is absent. ``dbt snapshot`` recreates the
    table on its first run.
    """
    con = duckdb.connect(str(paths.duckdb))
    try:
        con.execute(f"drop table if exists {SNAPSHOT_RELATION}")
    finally:
        con.close()


def snapshot_all(paths: Paths, *, project_dir: Path = PROJECT_DIR) -> list[str]:
    """Rebuild history: build ``stg_register_tracked``, empty the snapshot, replay each ``as_of``.

    The snapshot table is dropped first and every ``as_of`` is replayed oldest first, so
    any set of register snapshots, added in any order, yields the same history and a
    second call leaves it unchanged.
    """
    run_dbt(["run", "--select", "+stg_register_tracked"], paths=paths, project_dir=project_dir)
    as_ofs = register_as_ofs(paths)
    reset_snapshot_history(paths)
    for as_of in as_ofs:
        run_dbt(
            ["snapshot", "--vars", json.dumps({"as_of": as_of})],
            paths=paths,
            project_dir=project_dir,
        )
    return as_ofs


def warned_tests(project_dir: Path = PROJECT_DIR) -> list[str]:
    """Names of tests that warned in the last dbt run, in file order and without duplicates.

    Reads ``target/run_results.json``; a missing or unreadable file means no warnings.
    """
    try:
        data = json.loads((project_dir / "target" / "run_results.json").read_text())
    except (OSError, ValueError):
        return []
    results = data.get("results", []) if isinstance(data, dict) else []
    names: dict[str, None] = {}
    for result in results:
        if not isinstance(result, dict):
            continue
        unique_id = str(result.get("unique_id", ""))
        if result.get("status") == "warn" and unique_id.startswith("test."):
            names[unique_id.split(".")[2]] = None
    return list(names)


def build(paths: Paths, *, project_dir: Path = PROJECT_DIR) -> list[str]:
    """``dbt build``: models, the snapshot at the latest ``as_of``, and every test.

    Returns the names of tests that warned. dbt runs ``--quiet``, so warnings are read from
    ``run_results.json``, which is deleted first so a stale file is never reported.
    """
    (project_dir / "target" / "run_results.json").unlink(missing_ok=True)
    run_dbt(["build"], paths=paths, project_dir=project_dir)
    return warned_tests(project_dir)
