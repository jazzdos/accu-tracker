"""Drive dbt as a subprocess: one history snapshot per register ``as_of``, then build.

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


def snapshot_all(paths: Paths, *, project_dir: Path = PROJECT_DIR) -> list[str]:
    """Replay history: build ``stg_register`` then run ``dbt snapshot`` once per ``as_of``."""
    run_dbt(["run", "--select", "stg_register"], paths=paths, project_dir=project_dir)
    as_ofs = register_as_ofs(paths)
    for as_of in as_ofs:
        run_dbt(
            ["snapshot", "--vars", json.dumps({"as_of": as_of})],
            paths=paths,
            project_dir=project_dir,
        )
    return as_ofs


def build(paths: Paths, *, project_dir: Path = PROJECT_DIR) -> None:
    """``dbt build``: models, the snapshot at the latest ``as_of``, and every test."""
    run_dbt(["build"], paths=paths, project_dir=project_dir)
