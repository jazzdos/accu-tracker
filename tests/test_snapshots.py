import json
import subprocess
from pathlib import Path

import pytest

from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, DbtError, run_dbt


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
