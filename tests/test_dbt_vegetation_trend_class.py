"""The ACCU vegetation summary carries the Mann-Kendall classes the offsets summary uses."""

import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pytest
from scipy.stats import kendalltau, theilslopes

from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, run_dbt
from tests.fixture_root import VEGETATION_CSV

SUMMARY = "fct_vegetation_summary"
OFFSET_SUMMARY = "fct_offset_vegetation_summary"
CLASSES = {"rising", "falling", "no_clear_trend", "not_tested"}
ALPHA = 0.10
MIN_YEARS = 4
EXACT_MAX_YEARS = 10
EM_DASH = "\N{EM DASH}"
SQL_DIR = PROJECT_DIR / "models" / "marts"
SERIES_SQL = """
    select t.project_id, t.year, t.ndvi_median
    from marts.fct_vegetation_trend t
    join marts.dim_project d using (project_id)
    where d.is_current
      and t.observation_count >= 3
      and t.ndvi_median is not null
      and (d.registration_year is null or t.year >= d.registration_year)
    order by 1, 2
"""
READ_SUMMARY = (
    "select project_id, fitted_years, post_years, mk_p_value, trend_class, ndvi_slope_per_year "
    f"from marts.{SUMMARY}"
)


def _rule(p_value: float | None, slope: float | None, fitted_years: int) -> str:
    if fitted_years < MIN_YEARS or p_value is None:
        return "not_tested"
    if slope is not None and p_value < ALPHA and slope > 0:
        return "rising"
    if slope is not None and p_value < ALPHA and slope < 0:
        return "falling"
    return "no_clear_trend"


def _summary(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    cursor = con.execute(READ_SUMMARY)
    names = [column[0] for column in cursor.description]
    return {str(row[0]): dict(zip(names, row, strict=True)) for row in cursor.fetchall()}


def _series(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[list[int], list[float]]]:
    out: dict[str, tuple[list[int], list[float]]] = {}
    for project_id, year, value in con.execute(SERIES_SQL).fetchall():
        years, values = out.setdefault(str(project_id), ([], []))
        years.append(int(year))
        values.append(float(value))
    return out


def _edited(warehouse: Paths, tmp_path: Path, edits: list[str]) -> Paths:
    root = tmp_path / "copy"
    shutil.copytree(warehouse.root, root)
    paths = Paths(root=root)
    con = duckdb.connect(str(paths.duckdb))
    try:
        for statement in edits:
            con.execute(statement)
    finally:
        con.close()
    run_dbt(["run", "--select", "fct_vegetation_trend", SUMMARY], paths=paths)
    return paths


def _read(
    paths: Paths,
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[list[int], list[float]]]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return _summary(con), _series(con)
    finally:
        con.close()


def _set_series(project_id: str, first_year: int, values: list[float]) -> list[str]:
    return [
        f"update raw.vegetation_trend set ndvi_median = {value} "
        f"where project_id = '{project_id}' and year = {first_year + k}"
        for k, value in enumerate(values)
    ]


def test_mk_p_value_matches_scipy_kendalltau_for_every_project(
    query: duckdb.DuckDBPyConnection,
) -> None:
    summary = _summary(query)
    series = _series(query)
    assert len(summary) == 5
    for project_id, row in summary.items():
        years, values = series[project_id]
        assert row["fitted_years"] == row["post_years"] == len(years) >= MIN_YEARS, project_id
        if len(set(values)) == 1:  # scipy gives nan for a constant series; the model gives 1.0
            assert row["mk_p_value"] == 1.0, project_id
            continue
        # The model is exact up to 10 fitted years without ties and the normal approximation
        # beyond that; scipy's default switches to the exact test only up to 33 points.
        if len(years) <= EXACT_MAX_YEARS:
            expected = kendalltau(years, values).pvalue
            assert row["mk_p_value"] == pytest.approx(expected, abs=1e-9), project_id
        else:
            expected = kendalltau(years, values, method="asymptotic").pvalue
            assert row["mk_p_value"] == pytest.approx(expected, abs=1e-6), project_id


def test_trend_class_follows_the_rule_on_the_fixture(query: duckdb.DuckDBPyConnection) -> None:
    summary = _summary(query)
    raw = pd.read_csv(VEGETATION_CSV)
    for project_id, row in summary.items():
        fitted = raw[(raw["project_id"] == project_id) & (raw["observation_count"] >= 3)]
        slope = theilslopes(fitted["ndvi_median"], fitted["year"]).slope
        assert row["ndvi_slope_per_year"] == pytest.approx(slope, abs=1e-9)
        expected = _rule(row["mk_p_value"], row["ndvi_slope_per_year"], row["fitted_years"])
        assert row["trend_class"] == expected, project_id
    assert {row["trend_class"] for row in summary.values()} <= CLASSES
    assert "rising" in {row["trend_class"] for row in summary.values()}


def test_edited_series_give_each_class_and_match_scipy(warehouse: Paths, tmp_path: Path) -> None:
    edits = [
        # strictly decreasing over 10 years, was rising
        *_set_series(
            "ERF101339", 2017, [0.40, 0.38, 0.36, 0.33, 0.31, 0.29, 0.26, 0.24, 0.22, 0.2]
        ),
        # noisy, no monotone drift
        *_set_series(
            "ERF101365", 2017, [0.30, 0.35, 0.28, 0.34, 0.29, 0.33, 0.31, 0.32, 0.30, 0.34]
        ),
        # tied NDVI values with a downward drift
        *_set_series("ERF101373", 2017, [0.5, 0.5, 0.47, 0.44, 0.44, 0.40, 0.41, 0.38, 0.38, 0.36]),
        # constant
        "update raw.vegetation_trend set ndvi_median = 0.27, observation_count = 8 "
        "where project_id = 'ERF101309'",
        # only three years keep enough observations after registration
        "update raw.vegetation_trend set observation_count = 1 "
        "where project_id = 'EOP100754' and year > 2016",
    ]
    summary, series = _read(_edited(warehouse, tmp_path, edits))

    falling = summary["ERF101339"]
    assert falling["fitted_years"] == 10
    assert falling["trend_class"] == "falling"

    noisy = summary["ERF101365"]
    years, values = series["ERF101365"]
    assert kendalltau(years, values).pvalue > ALPHA
    assert noisy["trend_class"] == "no_clear_trend"

    tied = summary["ERF101373"]
    years, values = series["ERF101373"]
    assert len(set(values)) < len(values)
    assert tied["mk_p_value"] == pytest.approx(kendalltau(years, values).pvalue, abs=1e-6)
    assert tied["trend_class"] == _rule(tied["mk_p_value"], tied["ndvi_slope_per_year"], 10)

    constant = summary["ERF101309"]
    assert constant["fitted_years"] == 10
    assert constant["mk_p_value"] == 1.0
    assert constant["trend_class"] == "no_clear_trend"

    short = summary["EOP100754"]
    assert short["fitted_years"] == 3
    assert short["mk_p_value"] is None
    assert short["trend_class"] == "not_tested"


def _dbt_ls(warehouse: Paths, selection: list[str]) -> set[str]:
    args = ["ls", *selection]
    for kind in ("model", "seed", "snapshot", "test"):
        args += ["--resource-type", kind]
    args += ["--output", "json", "--output-keys", "name"]
    result = run_dbt(args, paths=warehouse)
    return {
        str(json.loads(line)["name"])
        for line in result.stdout.splitlines()
        if line.lstrip().startswith("{")
    }


def test_accu_build_selection_holds_the_untagged_seed_and_not_the_offsets_one(
    warehouse: Paths,
) -> None:
    names = _dbt_ls(warehouse, ["--exclude", "tag:offsets"])
    assert {
        "mann_kendall_null",
        SUMMARY,
        "assert_mann_kendall_null_is_complete",
        "not_null_mann_kendall_null_n",
    } <= names
    assert "offset_mann_kendall_null" not in names
    assert "assert_offset_mann_kendall_null_is_complete" not in names


def test_offsets_selection_holds_the_offsets_seed_and_not_the_untagged_one(
    warehouse: Paths,
) -> None:
    names = _dbt_ls(warehouse, ["--select", "tag:offsets"])
    assert {"offset_mann_kendall_null", "assert_offset_mann_kendall_null_is_complete"} <= names
    assert "mann_kendall_null" not in names
    assert "assert_mann_kendall_null_is_complete" not in names
    assert SUMMARY not in names


@pytest.mark.parametrize("model", [SUMMARY, OFFSET_SUMMARY])
def test_both_summaries_call_the_shared_macros(model: str) -> None:
    text = (SQL_DIR / f"{model}.sql").read_text()
    assert "mann_kendall_p_values" in text
    assert "offset_trend_class" in text


@pytest.mark.parametrize(
    "path",
    [
        PROJECT_DIR / "macros" / "mann_kendall.sql",
        PROJECT_DIR / "seeds" / "schema.yml",
        PROJECT_DIR / "tests" / "assert_mann_kendall_null_is_complete.sql",
        SQL_DIR / f"{SUMMARY}.sql",
        SQL_DIR / "schema.yml",
    ],
    ids=lambda path: path.name,
)
def test_new_sql_and_yaml_contain_no_em_dash(path: Path) -> None:
    assert EM_DASH not in path.read_text()
