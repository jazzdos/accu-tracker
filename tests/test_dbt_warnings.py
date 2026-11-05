"""Warned dbt tests are reported by ``build`` and the CLI; dbt itself runs ``--quiet``."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from accu_tracker import snapshots
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, build, warned_tests


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A minimal dbt project holding one always-warning test and one always-passing test."""
    folder = tmp_path / "dbt"
    (folder / "tests").mkdir(parents=True)
    for name in ("dbt_project.yml", "profiles.yml"):
        shutil.copy(PROJECT_DIR / name, folder / name)
    (folder / "tests" / "warn_always.sql").write_text(
        "{{ config(severity='warn') }}\nselect 1 as x\n"
    )
    (folder / "tests" / "pass_always.sql").write_text("select 1 as x where false\n")
    # dbt-duckdb creates the database file but not its parent folder.
    (tmp_path / "root" / "curated").mkdir(parents=True)
    return folder


def test_cli_dbt_build_prints_warned_test_and_exits_zero(
    tmp_path: Path, project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "root"
    code = main(["--data-root", str(root), "dbt", "build", "--project-dir", str(project)])
    out = capsys.readouterr().out
    assert code == 0
    assert "dbt test warned: warn_always" in out
    assert "pass_always" not in out
    assert "dbt build passed" in out


def test_build_returns_warned_test_names(tmp_path: Path, project: Path) -> None:
    assert build(Paths(root=tmp_path / "root"), project_dir=project) == ["warn_always"]


def test_build_ignores_a_stale_run_results_file(
    tmp_path: Path, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No-op dbt, so only the unlink in ``build`` can remove the stale file.
    monkeypatch.setattr(snapshots, "run_dbt", lambda *args, **kwargs: None)
    target = project / "target"
    target.mkdir()
    (target / "run_results.json").write_text(
        json.dumps({"results": [{"status": "warn", "unique_id": "test.accu_tracker.stale_warn"}]})
    )
    result = build(Paths(root=tmp_path / "root"), project_dir=project)
    assert result == []


def test_warned_tests_is_empty_without_a_results_file(tmp_path: Path) -> None:
    assert warned_tests(tmp_path) == []


def test_warned_tests_is_empty_for_invalid_json(tmp_path: Path) -> None:
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "run_results.json").write_text("{not json")
    assert warned_tests(tmp_path) == []


def test_warned_tests_keeps_only_warned_test_nodes_in_file_order_without_duplicates(
    tmp_path: Path,
) -> None:
    results = [
        {"status": "pass", "unique_id": "test.accu_tracker.passes"},
        {"status": "warn", "unique_id": "test.accu_tracker.warn_one"},
        {"status": "error", "unique_id": "test.accu_tracker.errors"},
        {"status": "warn", "unique_id": "model.accu_tracker.x"},
        {"status": "warn", "unique_id": "test.accu_tracker.not_null_a_b.abc123"},
        {"status": "warn", "unique_id": "test.accu_tracker.warn_one"},
    ]
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "run_results.json").write_text(json.dumps({"results": results}))
    assert warned_tests(tmp_path) == ["warn_one", "not_null_a_b"]
