from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from accu_tracker import budget, cli, s2_trend
from accu_tracker.cli import DOWNLOAD_GATE_MESSAGE, main
from accu_tracker.config import Paths
from accu_tracker.load_units import LoadUnit
from accu_tracker.monthly import MonthlyError, MonthlySteps
from tests.fixture_root import REGISTER_SNAPSHOTS


def test_ingest_refuses_to_download_without_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["--data-root", str(tmp_path), "ingest", "register", "--sources", str(tmp_path / "S.md")]
    )
    assert code == 2
    assert "refusing to download without --yes" in capsys.readouterr().err


def test_download_gate_message_has_no_connection_wording() -> None:
    assert DOWNLOAD_GATE_MESSAGE == "refusing to download without --yes"
    assert "connection" not in DOWNLOAD_GATE_MESSAGE.lower()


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
    assert "cap 1000.0 GiB" in out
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
    assert "refusing to download without --yes" in capsys.readouterr().err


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
    assert "refusing to download without --yes" in capsys.readouterr().err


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


@pytest.mark.parametrize("command", ["estimate", "run"])
def test_s2_threads_option_is_on_estimate_and_run(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", command, "--help"])
    assert exc.value.code == 0
    assert "--threads" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    [
        ["s2", "estimate", "--threads", "0"],
        ["s2", "run", "--yes", "--threads", "0"],
        ["s2", "run", "--yes", "--threads", "x"],
    ],
    ids=["estimate-zero", "zero", "text"],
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


# --- s2 memory budget --------------------------------------------------------------------


def _estimate(warehouse: Paths, *extra: str) -> list[str]:
    return ["--data-root", str(warehouse.root), "s2", "estimate", "--full", *extra]


def _fixture_plans(
    warehouse: Paths, *, threads: int = 1, memory: budget.MemoryBudget | None = None
) -> list[tuple[LoadUnit, budget.UnitMemoryPlan]]:
    memory = memory or budget.MemoryBudget.from_gb(budget.DEFAULT_MEMORY_GB)
    return [
        (
            unit,
            budget.plan_unit(
                s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
                observations=25,
                threads=threads,
                memory=memory,
            ),
        )
        for project in s2_trend.load_subset(warehouse)
        for unit in s2_trend.project_load_units(project)
    ]


# The fixture load units are at most about 6 km wide (0.2 Mpx), so none is chunked under the
# default 4 GiB budget; a 256 px block with 1.1 GiB makes exactly one of the 11 units chunk.
CHUNKING = ("--block-size", "256", "--memory-gb", "1.1")


def test_s2_estimate_prints_the_largest_unit_peak_under_the_default_budget(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_estimate(warehouse)) == 0
    out = capsys.readouterr().out
    largest = max(_fixture_plans(warehouse), key=lambda item: item[1].pixels)[1]
    assert not largest.chunked
    assert "memory budget: 4.0 GiB" in out
    line = next(ln for ln in out.splitlines() if ln.startswith("largest unit memory:"))
    assert f"unchunked peak {budget.format_gib(largest.unchunked_peak_bytes)} (estimate)" in line
    assert "fits the 4.0 GiB budget" in line
    assert "25 observations (the configured --observations 25" in out
    assert "s2 run uses the searched" in out
    assert "chunked: 0" in out
    assert "smallest chunk edge" not in out


def test_s2_estimate_prints_the_chunk_edge_and_extra_read_factor(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_estimate(warehouse, *CHUNKING)) == 0
    out = capsys.readouterr().out
    memory = budget.MemoryBudget.from_gb(1.1, 256)
    plans = _fixture_plans(warehouse, memory=memory)
    chunked = [p for _, p in plans if p.chunked]
    assert len(chunked) == 1
    assert "memory budget: 1.1 GiB" in out
    assert f"chunked: {len(chunked)}" in out
    edge_line = next(ln for ln in out.splitlines() if ln.startswith("smallest chunk edge:"))
    assert f"{chunked[0].chunk_edge_px} px" in edge_line
    factor = budget.extra_read_factor(chunked[0].chunk_edge_px or 0, 256)
    assert f"extra-read factor: {factor:.2f}x" in edge_line
    assert "estimates" in edge_line and "not measured" in edge_line


def test_s2_estimate_with_a_huge_memory_budget_chunks_nothing(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_estimate(warehouse, "--memory-gb", "4000")) == 0
    out = capsys.readouterr().out
    assert "chunked: 0" in out
    assert "refused by s2 run: 0" in out
    assert "smallest chunk edge" not in out
    assert "memory budget: 4000.0 GiB" in out


@pytest.mark.parametrize("command", ["estimate", "run"])
@pytest.mark.parametrize("value", ["0", "-1", "-0.5", "x"])
def test_s2_rejects_a_non_positive_memory_budget(
    command: str, value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", command, "--memory-gb", value])
    assert exc.value.code == 2
    assert "--memory-gb" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["estimate", "run"])
def test_s2_help_lists_the_memory_budget(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", command, "--help"])
    assert exc.value.code == 0
    text = "".join(capsys.readouterr().out.split())
    assert "--memory-gb" in text
    assert "MemoryMax=4G" in text
    assert "dask" in text


def test_s2_estimate_threads_match_plan_unit(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    memory = budget.MemoryBudget.from_gb(1.1, 256)
    plans = _fixture_plans(warehouse, threads=8, memory=memory)
    chunked = next(p for _, p in plans if p.chunked)
    one_worker = next(p for _, p in _fixture_plans(warehouse, memory=memory) if p.chunked)
    assert chunked.workers != one_worker.workers  # --threads changes the plan
    assert main(_estimate(warehouse, *CHUNKING, "--threads", "8")) == 0
    out = capsys.readouterr().out
    edge_line = next(ln for ln in out.splitlines() if ln.startswith("smallest chunk edge:"))
    assert f"{chunked.chunk_edge_px} px" in edge_line
    # The largest unit is the one the model chunks, so its line carries the plan's workers.
    largest = max(plans, key=lambda item: item[1].pixels)[1]
    assert largest.chunked
    line = next(ln for ln in out.splitlines() if ln.startswith("largest unit memory:"))
    assert line == f"largest unit memory: {largest.describe()}"
    assert f"with {largest.workers} workers" in line
    assert main(_estimate(warehouse, *CHUNKING)) == 0
    assert capsys.readouterr().out != out


def test_s2_estimate_with_an_empty_selection_prints_no_load_units(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-root", str(warehouse.root), "s2", "estimate", "--sample", "0"]
    assert main(args) == 0
    assert "load units: 0" in capsys.readouterr().out


def test_s2_run_refuses_a_unit_that_cannot_fit_one_chunk(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: object, **kwargs: object) -> int:
        raise AssertionError("nothing may start when a unit cannot fit the memory budget")

    monkeypatch.setattr(s2_trend, "run", fail)
    monkeypatch.setattr(s2_trend, "gdal_network_counter", fail)
    monkeypatch.setattr(s2_trend.dea, "search", fail)
    args = ["--data-root", str(warehouse.root), "s2", "run", "--yes", "--only", "EOP100754"]
    assert main([*args, "--cap-gb", "1000", "--memory-gb", "0.01"]) == 2
    err = capsys.readouterr().err
    assert "EOP100754" in err
    assert "observations" in err
    assert "cannot fit one 512 px chunk at one worker" in err
    assert "--memory-gb" in err and "--block-size" in err


def test_s2_run_refusal_comes_after_the_yes_and_cap_checks(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-root", str(warehouse.root), "s2", "run", "--only", "EOP100754"]
    assert main([*args, "--memory-gb", "0.01"]) == 2
    assert "refusing to download without --yes" in capsys.readouterr().err
    assert main([*args, "--yes", "--cap-gb", "1", "--memory-gb", "0.01"]) == 2
    assert "exceeds the cap" in capsys.readouterr().err


def test_s2_run_passes_the_memory_budget_to_the_runner(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _recording_run(monkeypatch)
    assert main(_threads_args(warehouse, "--yes")) == 0
    assert seen["memory"] == budget.MemoryBudget.from_gb(4.0, block_px=512)
    seen.clear()
    assert main(_threads_args(warehouse, "--yes", "--memory-gb", "2", "--block-size", "256")) == 0
    assert seen["memory"] == budget.MemoryBudget.from_gb(2.0, 256)
    seen.clear()
    assert main(_threads_args(warehouse, "--yes", "--retry-failed")) == 0
    assert seen["memory"] == budget.MemoryBudget.from_gb(4.0, block_px=512)
    assert seen["retry_failed"] is True
