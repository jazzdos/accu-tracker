from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from accu_tracker import s2_trend
from accu_tracker.cli import main
from accu_tracker.config import Paths
from tests.fixture_root import REGISTER_SNAPSHOTS


def test_ingest_refuses_to_download_without_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["--data-root", str(tmp_path), "ingest", "register", "--sources", str(tmp_path / "S.md")]
    )
    assert code == 2
    assert "metered" in capsys.readouterr().err


def test_ingest_from_file_requires_as_of(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--data-root", str(tmp_path), "ingest", "register",
            "--from-file", str(REGISTER_SNAPSHOTS["2026-10-20"]),
            "--sources", str(tmp_path / "S.md"),
        ]
    )  # fmt: skip
    assert code == 1
    assert "--as-of" in capsys.readouterr().err


def test_curate_without_a_raw_snapshot_fails_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-root", str(tmp_path), "curate", "boundaries"]) == 1
    assert "ingest boundaries" in capsys.readouterr().err


def test_s2_estimate_prints_the_budget(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-root", str(warehouse.root), "s2", "estimate", "--full"]) == 0
    out = capsys.readouterr().out
    assert "projects: 5" in out
    assert "cap 10.0 GB" in out


def test_s2_run_refuses_without_yes(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--data-root", str(warehouse.root), "s2", "run", "--only", "EOP100754"]) == 2
    assert "metered" in capsys.readouterr().err


def test_s2_run_with_yes_calls_the_trend_runner(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: dict[str, object] = {}

    def fake_run(paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int]) -> int:
        seen["ids"] = [p.project_id for p in projects]
        seen["years"] = list(years)
        return 7

    monkeypatch.setattr(s2_trend, "run", fake_run)
    code = main(
        [
            "--data-root", str(warehouse.root), "s2", "run", "--yes",
            "--only", "EOP100754", "ERF101309", "--years", "2021", "2022",
            "--cap-gb", "1000",
        ]
    )  # fmt: skip
    assert code == 0
    assert seen == {"ids": ["EOP100754", "ERF101309"], "years": [2021, 2022]}
    assert "wrote 7 project-year rows" in capsys.readouterr().out


def test_s2_run_refuses_over_the_cap(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_run(*args: object, **kwargs: object) -> int:
        raise AssertionError("the runner must not start over the cap")

    monkeypatch.setattr(s2_trend, "run", fail_run)
    args = ["--data-root", str(warehouse.root), "s2", "run", "--yes", "--only", "EOP100754"]
    assert main(args) == 2
    assert "exceeds the cap" in capsys.readouterr().err


def test_s2_run_rejects_unknown_ids(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--data-root", str(warehouse.root), "s2", "estimate", "--only", "NOPE"]) == 1
    assert "not in the subset: NOPE" in capsys.readouterr().err
