"""``python -m accu_tracker.trend_class_counts``: the before and after trend class counts."""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pytest
from scipy import stats

from accu_tracker import trend_class_counts
from accu_tracker.config import Paths
from accu_tracker.trend_class_counts import (
    AFTER_CLASSES,
    BEFORE_CLASSES,
    after_class,
    before_class,
    class_counts,
    least_squares_slope,
    main,
)
from tests.fixture_root import VEGETATION_CSV
from tests.test_site import export_fixture


@pytest.fixture(scope="session")
def fixture_export(warehouse: Paths, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return export_fixture(warehouse, tmp_path_factory.mktemp("counts-export"))


def s(*pairs: tuple[float, float | None]) -> list[dict[str, Any]]:
    return [{"year": year, "ndvi_median": ndvi} for year, ndvi in pairs]


def years(values: list[float], start: int = 2018, obs: int = 8) -> list[dict[str, Any]]:
    return [
        {"year": start + i, "ndvi_median": v, "observation_count": obs}
        for i, v in enumerate(values)
    ]


# before_class, replicating test_trend_class_boundaries in tests/test_site.py


@pytest.mark.parametrize(
    ("series", "expected"),
    [
        (s((2020, 0.30), (2021, 0.305)), "flat"),
        (s((2020, 0.50), (2021, 0.495)), "flat"),
        (s((2020, 0.25), (2021, 0.255), (2022, 0.26)), "flat"),
        (s((2020, 0.30), (2021, 0.306)), "rising"),
        (s((2020, 0.50), (2021, 0.494)), "falling"),
        (s((2020, 0.3), (2021, 0.4)), "rising"),
        (s((2020, 0.4), (2021, 0.4), (2022, 0.4)), "flat"),
        ([], "none"),
        (s((2020, 0.3)), "none"),
        (s((2020, 0.3), (2020, 0.4)), "none"),
        (s((2020, 0.3), (2021, None)), "none"),
        (s((2020, 0.3), (2021, float("nan"))), "none"),
    ],
)
def test_before_class_boundaries(series: list[dict[str, Any]], expected: str) -> None:
    assert before_class(series) == expected


def test_before_class_drops_null_ndvi_but_keeps_the_rest() -> None:
    series = s((2020, 0.3), (2021, None), (2022, 0.4))
    assert before_class(series) == "rising"


def test_least_squares_slope() -> None:
    assert least_squares_slope(s((2020, 1.0), (2021, 3.0), (2022, 5.0))) == pytest.approx(2.0)
    assert least_squares_slope(s((2020, 1.0))) is None
    assert least_squares_slope(s((2020, 1.0), (2020, 2.0))) is None


# after_class


def test_after_class_three_fitted_years_is_not_tested() -> None:
    assert after_class(years([0.1, 0.2, 0.3]), None) == "not_tested"


def test_after_class_empty_is_not_tested() -> None:
    assert after_class([], None) == "not_tested"


def test_after_class_rising_and_falling() -> None:
    assert after_class(years([0.1, 0.2, 0.3, 0.4, 0.5, 0.6]), None) == "rising"
    assert after_class(years([0.6, 0.5, 0.4, 0.3, 0.2, 0.1]), None) == "falling"


def test_after_class_noisy_series_is_no_clear_trend() -> None:
    assert after_class(years([0.3, 0.5, 0.2, 0.45, 0.25, 0.4]), None) == "no_clear_trend"


def test_after_class_constant_series_is_no_clear_trend_like_the_dbt_macro() -> None:
    assert after_class(years([0.4, 0.4, 0.4, 0.4, 0.4]), None) == "no_clear_trend"


def test_after_class_ties_use_the_tie_corrected_p() -> None:
    values = [0.1, 0.1, 0.2, 0.2, 0.3, 0.3, 0.4, 0.4]
    p = stats.kendalltau(list(range(len(values))), values).pvalue
    assert p < 0.10
    assert after_class(years(values), None) == "rising"


def test_after_class_excludes_pre_registration_and_thin_years() -> None:
    # 2018 to 2021 would fit a rising line; registration in 2020 leaves two years.
    series = years([0.1, 0.2, 0.3, 0.4])
    assert after_class(series, 2020) == "not_tested"
    # A year with observation_count 2 is not fitted: 4 good years minus 1 leaves 3.
    thin = years([0.1, 0.2, 0.3, 0.4])
    thin[1]["observation_count"] = 2
    assert after_class(thin, None) == "not_tested"
    # Registration in 2019 still keeps 2019 itself.
    assert after_class(years([0.9, 0.1, 0.2, 0.3, 0.4, 0.5]), 2019) == "rising"
    # Null ndvi and null observation_count are dropped.
    nulls = years([0.1, 0.2, 0.3, 0.4])
    nulls[0]["ndvi_median"] = None
    nulls[1]["observation_count"] = None
    assert after_class(nulls, None) == "not_tested"


def test_class_counts_has_every_class_even_when_zero() -> None:
    counts = class_counts(["rising", "rising", "none"], BEFORE_CLASSES)
    assert counts == {"rising": 2, "flat": 0, "falling": 0, "none": 1}
    assert list(class_counts([], AFTER_CLASSES)) == list(AFTER_CLASSES)


# integration on the fixture warehouse


def fixture_series() -> dict[str, list[dict[str, Any]]]:
    table = pd.read_csv(VEGETATION_CSV, dtype={"project_id": str})
    out: dict[str, list[dict[str, Any]]] = {}
    for row in table.sort_values(["project_id", "year"]).to_dict("records"):
        out.setdefault(row["project_id"], []).append(
            {
                "year": int(row["year"]),
                "ndvi_median": row["ndvi_median"],
                "observation_count": int(row["observation_count"]),
            }
        )
    return out


def independent_counts(
    warehouse: Paths,
) -> tuple[dict[str, int], dict[str, int], int]:
    con = duckdb.connect(str(warehouse.duckdb), read_only=True)
    try:
        rows = con.execute(
            "select a.project_id, d.registration_year from marts.fct_project_area a "
            "join marts.dim_project d on d.project_id = a.project_id and d.is_current "
            "where a.project_id in (select project_id from staging.stg_project_state "
            "where state = 'Western Australia')"
        ).fetchall()
    finally:
        con.close()
    series = fixture_series()
    mapped = {project_id: reg for project_id, reg in rows}
    before = dict.fromkeys(BEFORE_CLASSES, 0)
    after = dict.fromkeys(AFTER_CLASSES, 0)
    for project_id, reg in mapped.items():
        own = series.get(project_id, [])
        before[before_class(own)] += 1
        after[after_class(own, reg)] += 1
    return before, after, len(mapped)


def test_duckdb_mode_matches_independent_counts(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--duckdb", str(warehouse.duckdb), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    before, after, total = independent_counts(warehouse)
    assert total > 0
    assert result["total"] == total
    assert result["before"] == before
    assert result["after"] == after
    assert sum(result["before"].values()) == total
    assert sum(result["after"].values()) == total
    transitions = result["transitions"]
    assert sum(sum(row.values()) for row in transitions.values()) == total
    for cls, row in transitions.items():
        assert sum(row.values()) == before[cls]
    assert result["as_of"]
    assert result["mode"] == "duckdb"
    cross = result["dbt_crosscheck"]
    if not cross["available"]:
        pytest.skip(f"dbt mart has no trend_class column yet: {cross['note']}")
    assert cross["mismatches"] == 0, cross["mismatched_projects"]


def test_duckdb_mode_text_output(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--duckdb", str(warehouse.duckdb)]) == 0
    text = capsys.readouterr().out
    for word in ("Before", "After", "rising", "no_clear_trend", "not_tested", "Total"):
        assert word in text


def test_withhold_cea_runs(warehouse: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--duckdb", str(warehouse.duckdb), "--withhold-cea", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["withhold_cea"] is True
    assert result["total"] == independent_counts(warehouse)[2]


def test_export_mode_matches_duckdb_mode(
    warehouse: Paths, fixture_export: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--duckdb", str(warehouse.duckdb), "--json"]) == 0
    from_duckdb = json.loads(capsys.readouterr().out)
    assert main(["--export", str(fixture_export), "--json"]) == 0
    from_export = json.loads(capsys.readouterr().out)
    assert from_export["mode"] == "export"
    for key in ("total", "before", "after", "transitions"):
        assert from_export[key] == from_duckdb[key]
    manifest = json.loads((fixture_export / "manifest.json").read_text(encoding="utf-8"))
    assert from_export["as_of"] == manifest["generated_at"]


def test_export_mode_rejects_unsafe_file_name(
    fixture_export: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "export"
    shutil.copytree(fixture_export, copy)
    manifest_path = copy / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["trend-by-project.json"]["file"] = "../trend.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert main(["--export", str(copy)]) == 2
    assert "unsafe" in capsys.readouterr().err


def test_export_mode_missing_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--export", str(tmp_path / "nope")]) == 2
    assert "manifest.json" in capsys.readouterr().err


def test_missing_duckdb_file_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--duckdb", str(tmp_path / "missing.duckdb")]) == 2
    assert "missing.duckdb" in capsys.readouterr().err


def test_missing_table_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "empty.duckdb"
    duckdb.connect(str(path)).close()
    assert main(["--duckdb", str(path)]) == 2
    assert "table" in capsys.readouterr().err


def test_duckdb_is_opened_read_only(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[dict[str, Any]] = []
    real = duckdb.connect

    def spy(*args: Any, **kwargs: Any) -> duckdb.DuckDBPyConnection:
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(trend_class_counts.duckdb, "connect", spy)
    assert main(["--duckdb", str(warehouse.duckdb)]) == 0
    capsys.readouterr()
    assert calls
    assert all(call.get("read_only") is True for call in calls)


def test_runs_on_a_read_only_file(
    warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "accu.duckdb"
    shutil.copy2(warehouse.duckdb, copy)
    os.chmod(copy, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    before = copy.stat().st_mtime_ns
    try:
        assert main(["--duckdb", str(copy)]) == 0
    finally:
        os.chmod(copy, stat.S_IRUSR | stat.S_IWUSR)
    capsys.readouterr()
    assert copy.stat().st_mtime_ns == before
