from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from accu_tracker import budget, cli, s2_trend
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.monthly import MonthlyError, MonthlySteps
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
    assert "cap 1000.0 GB" in out
    assert "block size: 512" in out
    assert "approximate" in out


def test_s2_estimate_takes_a_block_size(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-root", str(warehouse.root), "s2", "estimate", "--full", "--block-size", "256"]
    assert main(args) == 0
    assert "block size: 256" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["estimate", "run"])
def test_s2_help_lists_the_block_size(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", command, "--help"])
    assert exc.value.code == 0
    assert "--block-size" in capsys.readouterr().out


def test_s2_rejects_a_zero_block_size(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--data-root", str(warehouse.root), "s2", "estimate", "--block-size", "0"]
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2


def test_s2_run_refuses_without_yes(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--data-root", str(warehouse.root), "s2", "run", "--only", "EOP100754"]) == 2
    assert "metered" in capsys.readouterr().err


def test_s2_run_with_yes_calls_the_trend_runner(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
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
    assert main([*args, "--cap-gb", "1"]) == 2
    assert "exceeds the cap" in capsys.readouterr().err


def test_s2_run_checks_the_cap_against_the_load_units(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[str] = []

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen.extend(p.project_id for p in projects)
        return 0

    monkeypatch.setattr(s2_trend, "run", fake_run)
    args = ["--data-root", str(warehouse.root), "s2", "run", "--yes", "--only", "EOP100754"]
    # Under 100 GB per load unit; the whole project bounding box (no longer loaded) is over.
    assert main([*args, "--cap-gb", "100"]) == 0
    assert seen == ["EOP100754"]
    assert "within cap" in capsys.readouterr().out


def _count(text: str, label: str) -> int:
    match = re.search(rf"^{label}: ([\d,]+)$", text, re.MULTILINE)
    assert match is not None, text
    return int(match.group(1).replace(",", ""))


def test_s2_estimate_uses_the_cea_extent_load_units(
    warehouse: Paths, cea_paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    only = ["s2", "estimate", "--only", "EOP100754"]
    assert main(["--data-root", str(warehouse.root), *only]) == 0
    area_out = capsys.readouterr().out
    assert main(["--data-root", str(cea_paths.root), *only]) == 0
    cea_out = capsys.readouterr().out

    assert _count(area_out, "load units") == 6
    assert _count(area_out, "blocks") == 11
    assert _count(cea_out, "load units") == 2
    assert _count(cea_out, "blocks") < _count(area_out, "blocks")
    assert "extent: 0 cea, 1 project_area" in area_out
    assert "extent: 1 cea, 0 project_area" in cea_out

    projects = [p for p in s2_trend.load_subset(cea_paths) if p.project_id == "EOP100754"]
    expected = sum(
        budget.project_blocks(u for p in projects for u in s2_trend.project_load_units(p)).values()
    )
    assert _count(cea_out, "blocks") == expected


def test_s2_estimate_counts_projects_per_extent(
    cea_paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-root", str(cea_paths.root), "s2", "estimate", "--full"]) == 0
    assert "extent: 1 cea, 4 project_area" in capsys.readouterr().out


def test_s2_run_hands_cea_extent_projects_to_run(
    cea_paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, str]] = []

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen.extend((p.project_id, p.extent) for p in projects)
        return 0

    monkeypatch.setattr(s2_trend, "run", fake_run)
    args = ["--data-root", str(cea_paths.root), "s2", "run", "--yes", "--only", "EOP100754"]
    assert main(args) == 0
    assert seen == [("EOP100754", s2_trend.EXTENT_CEA)]


def test_s2_estimate_with_an_empty_selection(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-root", str(warehouse.root), "s2", "estimate", "--sample", "0"]
    assert main(args) == 0
    assert "projects: 0" in capsys.readouterr().out


def test_s2_run_rejects_unknown_ids(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--data-root", str(warehouse.root), "s2", "estimate", "--only", "NOPE"]) == 1
    assert "not in the subset: NOPE" in capsys.readouterr().err


def test_monthly_refuses_without_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("must not be called without --yes")

    monkeypatch.setattr(cli, "http_fetch", forbidden)
    monkeypatch.setattr(cli, "run_monthly", forbidden)
    assert main(["--data-root", str(tmp_path), "monthly"]) == 2
    assert "metered" in capsys.readouterr().err


def test_monthly_with_yes_runs_the_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []

    def fake_fetch(url: str) -> bytes:
        raise AssertionError("fetch is only passed through")

    def recorder(paths: Paths, **kwargs: object) -> int:
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(cli, "http_fetch", fake_fetch)
    monkeypatch.setattr(cli, "run_monthly", recorder)
    code = main(
        ["--data-root", str(tmp_path), "monthly", "--yes", "--sources", str(tmp_path / "S.md")]
    )
    assert code == 0
    assert len(calls) == 1
    assert calls[0]["fetch"] is fake_fetch
    assert isinstance(calls[0]["steps"], MonthlySteps)


def test_monthly_failure_exits_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(paths: Paths, **kwargs: object) -> int:
        raise MonthlyError("load: boom")

    monkeypatch.setattr(cli, "run_monthly", failing)
    assert main(["--data-root", str(tmp_path), "monthly", "--yes"]) == 1
    err = capsys.readouterr().err
    assert "error:" in err
    assert "load" in err


@pytest.mark.parametrize("command", ["estimate", "run"])
def test_s2_help_states_the_limits_of_the_cap(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", command, "--help"])
    assert exc.value.code == 0
    # argparse wraps at any space and after a hyphen, so compare without whitespace.
    text = "".join(capsys.readouterr().out.split()).lower()
    assert "perinvocation" in text
    assert "gdalrasterbytes" in text
    assert "overshootbyoneproject-year" in text


# --- s2 run --threads --------------------------------------------------------------------


def _threads_args(warehouse: Paths, *extra: str) -> list[str]:
    return [
        "--data-root", str(warehouse.root), "s2", "run", *extra,
        "--only", "EOP100754", "--cap-gb", "1000",
    ]  # fmt: skip


def _recording_run(
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, object]:
    seen: dict[str, object] = {}

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen.update(kwargs)
        return 0

    monkeypatch.setattr(s2_trend, "run", fake_run)
    return seen


def _load_with_pool(items, bands, *, pool=1, **kwargs):  # type: ignore[no-untyped-def]
    raise NotImplementedError


def _load_lacking_pool(items, bands, *, crs, resolution, bbox):  # type: ignore[no-untyped-def]
    raise NotImplementedError


def test_s2_threads_option_is_on_run_only(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", "run", "--help"])
    assert exc.value.code == 0
    assert "--threads" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        main(["s2", "estimate", "--help"])
    assert exc.value.code == 0
    assert "--threads" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    [
        ["s2", "estimate", "--threads", "2"],
        ["s2", "run", "--yes", "--threads", "0"],
        ["s2", "run", "--yes", "--threads", "x"],
    ],
    ids=["estimate", "zero", "text"],
)
def test_s2_threads_rejects_bad_use(args: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2


def test_s2_run_passes_threads_to_the_runner(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(s2_trend.dea, "load_ard", _load_with_pool)
    seen = _recording_run(monkeypatch)
    assert main(_threads_args(warehouse, "--yes", "--threads", "4")) == 0
    assert seen["threads"] == 4
    seen.clear()
    assert main(_threads_args(warehouse, "--yes")) == 0
    assert seen["threads"] == 1


def test_s2_run_refuses_threads_when_load_ard_has_no_pool(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(s2_trend.dea, "load_ard", _load_lacking_pool)

    def fail_run(*args: object, **kwargs: object) -> int:
        raise AssertionError("the runner must not start without pool support")

    monkeypatch.setattr(s2_trend, "run", fail_run)
    assert main(_threads_args(warehouse, "--yes", "--threads", "4")) == 2
    err = capsys.readouterr().err
    assert "load_ard" in err and "pool" in err

    seen = _recording_run(monkeypatch)
    assert main(_threads_args(warehouse, "--yes")) == 0
    assert seen["threads"] == 1


def test_s2_run_help_states_what_threads_changes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", "run", "--help"])
    assert exc.value.code == 0
    text = "".join(capsys.readouterr().out.split()).lower()
    assert "readthreadsperload" in text
    assert "thecap,thebytesreportandtheresultsareunchanged" in text
    assert "haspoolparameter" in text or "nopoolparameter" in text
