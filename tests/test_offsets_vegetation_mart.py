"""Marts fct_offset_vegetation_trend and fct_offset_vegetation_summary on the offsets fixture."""

import csv
import json
import shutil
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from scipy.stats import kendalltau, theilslopes

from accu_tracker import export
from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, DbtError, run_dbt
from tests.fixture_root import OFFSET_VEGETATION_CSV

TREND = "fct_offset_vegetation_trend"
SUMMARY = "fct_offset_vegetation_summary"
SINGULAR = "assert_one_offset_vegetation_summary_row_per_current_offset"
TREND_SINGULAR = "assert_one_offset_vegetation_trend_row_per_offset_year"
SENSITIVITY = "fct_offset_trend_sensitivity"
SENSITIVITY_SINGULAR = "assert_offset_trend_sensitivity_is_complete"
SEED = "offset_mann_kendall_null"
SEED_SINGULAR = "assert_offset_mann_kendall_null_is_complete"
MIN_OBSERVATIONS = 3
SCHEMA_YML = Path(PROJECT_DIR, "models", "marts", "schema.yml")
DBT_PROJECT = PROJECT_DIR / "dbt_project.yml"
SUMMARY_SQL = PROJECT_DIR / "models" / "marts" / f"{SUMMARY}.sql"
SLOPE_EPSILON = 1e-9
EM_DASH = "—"
SUMMARY_COLUMNS = (
    "offset_id, decision_year, slope_per_year, n_years, fitted_years, mk_p_value, mean_before,"
    " mean_after, pixel_count, is_small_site, trend_class, no_trend_reason, offset_type,"
    " statutory_part, offset_bioregions"
)
CLASSES = {"rising", "falling", "no_clear_trend", "not_tested"}


def _vars() -> dict[str, Any]:
    return dict(yaml.safe_load(DBT_PROJECT.read_text())["vars"])


def _csv_rows() -> list[dict[str, str]]:
    with OFFSET_VEGETATION_CSV.open(newline="") as handle:
        return list(csv.DictReader(handle))


def _summary(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    cursor = con.execute(f"select {SUMMARY_COLUMNS} from marts.{SUMMARY}")
    names = [column[0] for column in cursor.description]
    return {str(row[0]): dict(zip(names, row, strict=True)) for row in cursor.fetchall()}


def _copy(warehouse: Paths, tmp_path: Path) -> Paths:
    root = tmp_path / "copy"
    shutil.copytree(warehouse.root, root)
    return Paths(root=root)


@contextmanager
def _writable(paths: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(paths.duckdb))
    try:
        yield con
    finally:
        con.close()


def _fitted_series(con: duckdb.DuckDBPyConnection) -> dict[str, list[tuple[int, float]]]:
    """Offset id to the (year, ndvi_median) pairs the summary fits, ordered by year."""
    rows = con.execute(
        f"""
        select t.offset_id, t.year, t.ndvi_median
        from marts.{TREND} t
        join marts.dim_offset d using (offset_id)
        where d.is_current
          and t.observation_count >= ?
          and t.ndvi_median is not null
          and (d.decision_date is null or t.year >= year(d.decision_date))
        order by t.offset_id, t.year
        """,
        [_vars()["min_observations"]],
    ).fetchall()
    series: dict[str, list[tuple[int, float]]] = {}
    for offset_id, year, value in rows:
        series.setdefault(str(offset_id), []).append((int(year), float(value)))
    return series


def _mk_class(
    p_value: float | None, slope: float | None, fitted_years: int, alpha: float, min_years: int
) -> str:
    if fitted_years < min_years or p_value is None:
        return "not_tested"
    if slope is not None and p_value < alpha and slope > 0:
        return "rising"
    if slope is not None and p_value < alpha and slope < 0:
        return "falling"
    return "no_clear_trend"


def _slope_class(slope: float | None, n_years: int, cutoff: float) -> str:
    if n_years < 2 or slope is None:
        return "none"
    if slope > cutoff + SLOPE_EPSILON:
        return "rising"
    if slope < -(cutoff + SLOPE_EPSILON):
        return "falling"
    return "flat"


def _read_summary(paths: Paths) -> dict[str, dict[str, Any]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return _summary(con)
    finally:
        con.close()


def test_trend_table_keeps_the_ok_rows_and_summary_leaves_out_a_removed_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    ok_rows = [row for row in _csv_rows() if row["status"] == "ok"]
    count = offsets_query.execute(f"select count(*) from marts.{TREND}").fetchone()
    assert count == (len(ok_rows),)
    in_trend = offsets_query.execute(
        f"select count(*) from marts.{TREND} where offset_id = '900007'"
    ).fetchone()
    assert in_trend == (1,)
    assert "900007" not in _summary(offsets_query)


def test_summary_has_one_row_for_each_current_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    summary = _summary(offsets_query)
    expected = {str(number) for number in (*range(900001, 900007), *range(900008, 900012))}
    assert set(summary) == expected
    current = offsets_query.execute(
        "select count(*) from marts.dim_offset where is_current"
    ).fetchone()
    assert current is not None
    assert offsets_query.execute(f"select count(*) from marts.{SUMMARY}").fetchone() == current


@pytest.mark.parametrize(
    ("offset_id", "slope", "year_count", "trend_class", "mean_before", "mean_after", "p", "p_tol"),
    [
        ("900001", 0.018, 6, "rising", 0.305, 0.365, 0.002777777777777778, 1e-9),
        ("900002", -0.01875, 5, "falling", 0.52, 0.464, 0.016666666666666666, 1e-9),
        ("900005", 0.01, 5, "rising", None, 0.27, 0.08333333333333333, 1e-9),
        ("900006", 1 / 120, 5, "no_clear_trend", None, 0.422, 0.23333333333333334, 1e-9),
        ("900011", 0.002, 4, "rising", None, 0.3025, 0.07095149242730564, 1e-6),
    ],
)
def test_slopes_means_and_p_values_match_the_hand_computed_values(
    offsets_query: duckdb.DuckDBPyConnection,
    offset_id: str,
    slope: float,
    year_count: int,
    trend_class: str,
    mean_before: float | None,
    mean_after: float,
    p: float,
    p_tol: float,
) -> None:
    row = _summary(offsets_query)[offset_id]
    assert row["slope_per_year"] == pytest.approx(slope, abs=1e-9)
    assert row["n_years"] == row["fitted_years"] == year_count
    assert row["trend_class"] == trend_class
    assert row["mean_after"] == pytest.approx(mean_after, abs=1e-9)
    assert row["mean_before"] == pytest.approx(mean_before, abs=1e-9)
    assert row["mk_p_value"] == pytest.approx(p, abs=p_tol)
    assert row["no_trend_reason"] is None


def test_every_slope_equals_scipy_theilslopes_over_the_filtered_series(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    decision_years = dict(
        offsets_query.execute(
            "select offset_id, year(decision_date) from marts.dim_offset where is_current"
        ).fetchall()
    )
    series: dict[str, list[tuple[int, float]]] = {}
    for row in _csv_rows():
        if row["status"] != "ok" or not row["ndvi_median"]:
            continue
        if int(row["observation_count"]) < MIN_OBSERVATIONS:
            continue
        series.setdefault(row["project_id"], []).append(
            (int(row["year"]), float(row["ndvi_median"]))
        )
    checked = 0
    for offset_id, built in _summary(offsets_query).items():
        decision_year = decision_years[offset_id]
        window = [
            (year, value)
            for year, value in series.get(offset_id, [])
            if decision_year is None or year >= decision_year
        ]
        if len(window) < 2:
            assert built["slope_per_year"] is None, offset_id
            continue
        expected = theilslopes([value for _, value in window], [year for year, _ in window])[0]
        assert built["slope_per_year"] == pytest.approx(expected, abs=1e-9), offset_id
        checked += 1
    assert checked == 6


def test_fitted_years_equal_n_years_for_every_row(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    for offset_id, row in _summary(offsets_query).items():
        assert row["fitted_years"] == row["n_years"], offset_id


def test_mk_p_value_matches_scipy_kendalltau_for_every_tested_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    series = _fitted_series(offsets_query)
    min_years = _vars()["offset_trend_min_years"]
    checked = 0
    tied = 0
    for offset_id, row in _summary(offsets_query).items():
        if row["fitted_years"] < min_years:
            assert row["mk_p_value"] is None, offset_id
            continue
        years = [year for year, _ in series[offset_id]]
        values = [value for _, value in series[offset_id]]
        assert len(series[offset_id]) == row["fitted_years"], offset_id
        has_ties = len(set(values)) < len(values)
        expected = kendalltau(years, values).pvalue
        assert row["mk_p_value"] == pytest.approx(expected, abs=1e-3 if has_ties else 1e-6), (
            offset_id
        )
        checked += 1
        tied += has_ties
    assert checked == 5
    assert tied >= 1


def test_trend_class_follows_the_rule_for_every_row(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    alpha = _vars()["offset_trend_alpha"]
    min_years = _vars()["offset_trend_min_years"]
    summary = _summary(offsets_query)
    for offset_id, row in summary.items():
        expected = _mk_class(
            row["mk_p_value"], row["slope_per_year"], row["fitted_years"], alpha, min_years
        )
        assert row["trend_class"] == expected, offset_id
    assert {row["trend_class"] for row in summary.values()} == CLASSES


def test_a_slope_of_exactly_the_old_threshold_with_float_error_is_not_tested_on_three_years(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    raw_pairwise_slope = (0.31 - 0.3) / 2
    assert raw_pairwise_slope > 0.005
    row = _summary(offsets_query)["900004"]
    assert row["slope_per_year"] == pytest.approx(0.005, abs=1e-9)
    assert row["fitted_years"] == 3
    assert row["trend_class"] == "not_tested"
    assert row["no_trend_reason"] == "too_few_years"
    assert row["mk_p_value"] is None


def test_the_summary_sql_has_no_pre_v2_class_literal() -> None:
    text = SUMMARY_SQL.read_text()
    assert "'flat'" not in text
    assert "'none'" not in text


def test_one_usable_year_is_too_few_years(offsets_query: duckdb.DuckDBPyConnection) -> None:
    row = _summary(offsets_query)["900010"]
    assert row["n_years"] == 1
    assert row["slope_per_year"] is None
    assert row["trend_class"] == "not_tested"
    assert row["mk_p_value"] is None
    assert row["no_trend_reason"] == "too_few_years"
    assert row["mean_after"] == pytest.approx(0.33, abs=1e-9)


def test_fund_only_unmeasured_and_no_valid_pixels_offsets_have_their_reasons(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    summary = _summary(offsets_query)
    assert summary["900003"]["no_trend_reason"] == "fund_only"
    assert summary["900009"]["no_trend_reason"] == "not_measured"
    failed = summary["900008"]
    assert failed["no_trend_reason"] == "no_valid_pixels"
    assert failed["pixel_count"] is None
    assert failed["is_small_site"] is None
    assert failed["trend_class"] == "not_tested"
    assert failed["n_years"] == 0
    assert failed["mean_after"] is None


def test_decision_before_the_first_measured_year_has_no_mean_before(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    summary = _summary(offsets_query)
    early = summary["900005"]
    assert early["decision_year"] == 2017
    assert early["mean_before"] is None
    assert early["mean_after"] == pytest.approx(0.27, abs=1e-9)
    assert early["slope_per_year"] == pytest.approx(0.01, abs=1e-9)
    placeholder = summary["900006"]
    assert placeholder["decision_year"] is None
    assert placeholder["mean_before"] is None
    assert placeholder["slope_per_year"] == pytest.approx(1 / 120, abs=1e-9)
    assert placeholder["n_years"] == 5
    assert placeholder["mean_after"] == pytest.approx(0.422, abs=1e-9)


def test_small_site_flag_uses_the_pixel_count_of_the_ok_rows(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    summary = _summary(offsets_query)
    assert summary["900011"]["pixel_count"] == 12
    assert summary["900011"]["is_small_site"] is True
    assert summary["900002"]["pixel_count"] == 20
    assert summary["900002"]["is_small_site"] is True
    assert summary["900001"]["is_small_site"] is False
    assert summary["900004"]["is_small_site"] is False


def test_offset_attributes_equal_the_latest_staged_values(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    staged = {
        str(row[0]): tuple(row[1:])
        for row in offsets_query.execute(
            "select offset_id, offset_type, statutory_part, offset_bioregions"
            " from staging.stg_offsets"
            " qualify row_number() over (partition by offset_id order by as_of desc) = 1"
        ).fetchall()
    }
    built = {
        offset_id: (row["offset_type"], row["statutory_part"], row["offset_bioregions"])
        for offset_id, row in _summary(offsets_query).items()
    }
    assert built == {offset_id: staged[offset_id] for offset_id in built}


def test_offset_min_pixels_var_changes_the_small_site_flag(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    run_dbt(["run", "--select", SUMMARY, "--vars", "{offset_min_pixels: 5000}"], paths=paths)
    summary = _read_summary(paths)
    assert summary["900002"]["is_small_site"] is True
    assert summary["900004"]["is_small_site"] is True
    assert summary["900001"]["pixel_count"] == 5000
    assert summary["900001"]["is_small_site"] is False


def test_offset_trend_alpha_var_changes_the_trend_class(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    run_dbt(["run", "--select", SUMMARY, "--vars", "{offset_trend_alpha: 0.05}"], paths=paths)
    summary = _read_summary(paths)
    assert summary["900005"]["trend_class"] == "no_clear_trend"
    assert summary["900011"]["trend_class"] == "no_clear_trend"
    assert summary["900001"]["trend_class"] == "rising"
    assert summary["900002"]["trend_class"] == "falling"


def test_offset_trend_min_years_var_changes_the_tested_offsets(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    run_dbt(["run", "--select", SUMMARY, "--vars", "{offset_trend_min_years: 5}"], paths=paths)
    summary = _read_summary(paths)
    assert summary["900011"]["trend_class"] == "not_tested"
    assert summary["900011"]["no_trend_reason"] == "too_few_years"
    assert summary["900011"]["mk_p_value"] is None
    assert summary["900002"]["trend_class"] == "falling"


def test_offset_trend_min_years_below_four_is_refused(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    with pytest.raises(DbtError, match="offset_trend_min_years"):
        run_dbt(["run", "--select", SUMMARY, "--vars", "{offset_trend_min_years: 3}"], paths=paths)


def test_edited_series_with_ties_a_constant_and_a_long_run_match_scipy(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    with _writable(paths) as con:
        con.execute(
            "update raw.offset_vegetation_trend set ndvi_median = 0.34"
            " where offset_id = '900001' and year between 2020 and 2022"
        )
        for year, value in zip(range(2019, 2024), (0.5, 0.5, 0.47, 0.44, 0.44), strict=True):
            con.execute(
                "update raw.offset_vegetation_trend set ndvi_median = ?"
                " where offset_id = '900002' and year = ?",
                [value, year],
            )
        con.execute(
            "update raw.offset_vegetation_trend set ndvi_median = 0.27 where offset_id = '900005'"
        )
        con.execute(
            """
            insert into raw.offset_vegetation_trend by name
            select t.* exclude (year, ndvi_median),
                2005 + r.k as year,
                0.2 + ((7 * r.k) % 19) / 1000.0 as ndvi_median
            from raw.offset_vegetation_trend t, range(14) r(k)
            where t.offset_id = '900006' and t.year = 2019
            """
        )
    run_dbt(["run", "--select", TREND, SUMMARY], paths=paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        summary = _summary(con)
        series = _fitted_series(con)
    finally:
        con.close()
    for offset_id, expected in (("900001", 0.015685089789788036), ("900002", 0.0367138563627041)):
        years = [year for year, _ in series[offset_id]]
        values = [value for _, value in series[offset_id]]
        assert len(set(values)) < len(values)
        assert kendalltau(years, values).pvalue == pytest.approx(expected, abs=1e-9)
        assert summary[offset_id]["mk_p_value"] == pytest.approx(expected, abs=1e-3), offset_id
    assert summary["900005"]["mk_p_value"] == 1.0
    assert summary["900005"]["trend_class"] == "no_clear_trend"
    long_run = summary["900006"]
    years = [year for year, _ in series["900006"]]
    values = [value for _, value in series["900006"]]
    assert long_run["fitted_years"] == 19
    assert len(set(values)) == len(values)
    asymptotic = kendalltau(years, values, method="asymptotic").pvalue
    assert asymptotic == pytest.approx(0.000888542259374652, abs=1e-9)
    assert long_run["mk_p_value"] == pytest.approx(asymptotic, abs=1e-6)


def test_a_missing_geometry_outranks_not_measured(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    with _writable(paths) as con:
        con.execute("delete from raw.offset_geometry where offset_id in ('900009', '900011')")
    run_dbt(["run", "--select", "stg_offsets", SUMMARY], paths=paths)
    summary = _read_summary(paths)
    assert summary["900009"]["no_trend_reason"] == "no_geometry"
    assert summary["900011"]["n_years"] == 4
    assert summary["900011"]["no_trend_reason"] is None


def test_singular_test_passes_then_fails_on_a_duplicate_summary_row(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    run_dbt(["test", "--select", SINGULAR], paths=paths)
    with _writable(paths) as con:
        con.execute(
            f"insert into marts.{SUMMARY} select * from marts.{SUMMARY} where offset_id = '900001'"
        )
    with pytest.raises(DbtError):
        run_dbt(["test", "--select", SINGULAR], paths=paths)


def test_singular_test_fails_on_a_summary_row_for_a_non_current_offset(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    with _writable(paths) as con:
        con.execute(f"update marts.{SUMMARY} set offset_id = '900007' where offset_id = '900001'")
    with pytest.raises(DbtError):
        run_dbt(["test", "--select", SINGULAR], paths=paths)


def test_both_models_and_their_singular_tests_are_selected_by_the_offsets_tag(
    offsets_warehouse: Paths,
) -> None:
    result = run_dbt(
        [
            "ls",
            "--select",
            "tag:offsets",
            "--output",
            "json",
            "--output-keys",
            "name",
            "resource_type",
        ],
        paths=offsets_warehouse,
    )
    nodes = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    required = {
        TREND,
        SUMMARY,
        SINGULAR,
        TREND_SINGULAR,
        SENSITIVITY,
        SENSITIVITY_SINGULAR,
        SEED,
        SEED_SINGULAR,
    }
    assert required <= {node["name"] for node in nodes}


def _models() -> dict[str, dict[str, Any]]:
    schema = yaml.safe_load(SCHEMA_YML.read_text())
    wanted = (TREND, SUMMARY, SENSITIVITY)
    return {model["name"]: model for model in schema["models"] if model["name"] in wanted}


def test_schema_documents_every_built_column(offsets_query: duckdb.DuckDBPyConnection) -> None:
    models = _models()
    assert set(models) == {TREND, SUMMARY, SENSITIVITY}
    for name, model in models.items():
        assert str(model["description"]).strip()
        documented = [column["name"] for column in model["columns"]]
        built = [row[0] for row in offsets_query.execute(f"describe marts.{name}").fetchall()]
        assert documented == built, name
        assert all(str(column.get("description", "")).strip() for column in model["columns"]), name
    assert "Theil-Sen" in str(models[SUMMARY]["description"])
    assert "Mann-Kendall" in str(models[SUMMARY]["description"])


@pytest.mark.parametrize(
    "path",
    [
        PROJECT_DIR / "models" / "marts" / f"{TREND}.sql",
        PROJECT_DIR / "models" / "marts" / f"{SUMMARY}.sql",
        PROJECT_DIR / "tests" / f"{SINGULAR}.sql",
        PROJECT_DIR / "tests" / f"{TREND_SINGULAR}.sql",
        PROJECT_DIR / "models" / "marts" / f"{SENSITIVITY}.sql",
        PROJECT_DIR / "macros" / "offset_trend.sql",
        PROJECT_DIR / "seeds" / "schema.yml",
        PROJECT_DIR / "seeds" / "make_offset_mann_kendall_null.py",
        PROJECT_DIR / "tests" / f"{SEED_SINGULAR}.sql",
        PROJECT_DIR / "tests" / f"{SENSITIVITY_SINGULAR}.sql",
        SCHEMA_YML,
        PROJECT_DIR / "dbt_project.yml",
    ],
    ids=lambda path: path.name,
)
def test_new_sql_and_yaml_contain_no_em_dash(path: Path) -> None:
    assert EM_DASH not in path.read_text()


def _sensitivity(con: duckdb.DuckDBPyConnection) -> dict[tuple[str, float, str], int]:
    rows = con.execute(
        f"select method, parameter, trend_class, offset_count from marts.{SENSITIVITY}"
    ).fetchall()
    return {
        (method, float(parameter), klass): int(count) for method, parameter, klass, count in rows
    }


def test_sensitivity_has_28_unique_rows_for_the_configured_parameters(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    built = _sensitivity(offsets_query)
    assert len(built) == 28
    assert offsets_query.execute(f"select count(*) from marts.{SENSITIVITY}").fetchone() == (28,)
    for method, expected in (
        ("mann_kendall", [0.05, 0.1, 0.2]),
        ("slope_cutoff", [0.003, 0.005, 0.0075, 0.01]),
    ):
        found = sorted({parameter for m, parameter, _ in built if m == method})
        assert found == pytest.approx(expected)


@pytest.mark.parametrize(
    ("method", "parameter", "counts"),
    [
        ("mann_kendall", 0.05, (1, 1, 3, 5)),
        ("mann_kendall", 0.1, (3, 1, 1, 5)),
        ("mann_kendall", 0.2, (3, 1, 1, 5)),
        ("slope_cutoff", 0.003, (4, 1, 1, 4)),
        ("slope_cutoff", 0.005, (3, 1, 2, 4)),
        ("slope_cutoff", 0.0075, (3, 1, 2, 4)),
        ("slope_cutoff", 0.01, (1, 1, 4, 4)),
    ],
)
def test_sensitivity_counts_match_the_hand_counts(
    offsets_query: duckdb.DuckDBPyConnection,
    method: str,
    parameter: float,
    counts: tuple[int, int, int, int],
) -> None:
    classes = (
        ("rising", "falling", "no_clear_trend", "not_tested")
        if method == "mann_kendall"
        else ("rising", "falling", "flat", "none")
    )
    built = _sensitivity(offsets_query)
    got = tuple(built[(method, parameter, klass)] for klass in classes)
    assert got == counts


def test_sensitivity_at_the_summary_alpha_equals_the_summary_class_counts(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    tally = Counter(row["trend_class"] for row in _summary(offsets_query).values())
    built = _sensitivity(offsets_query)
    alpha = _vars()["offset_trend_alpha"]
    for klass in CLASSES:
        assert built[("mann_kendall", alpha, klass)] == tally.get(klass, 0), klass


def test_sensitivity_equals_a_python_recompute_from_the_summary(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    variables = _vars()
    min_years = variables["offset_trend_min_years"]
    rows = list(_summary(offsets_query).values())
    expected: dict[tuple[str, float, str], int] = {}
    for alpha in variables["offset_sensitivity_alphas"]:
        tally = Counter(
            _mk_class(r["mk_p_value"], r["slope_per_year"], r["fitted_years"], alpha, min_years)
            for r in rows
        )
        for klass in CLASSES:
            expected[("mann_kendall", float(alpha), klass)] = tally.get(klass, 0)
    for cutoff in variables["offset_sensitivity_cutoffs"]:
        tally = Counter(_slope_class(r["slope_per_year"], r["n_years"], cutoff) for r in rows)
        for klass in ("rising", "falling", "flat", "none"):
            expected[("slope_cutoff", float(cutoff), klass)] = tally.get(klass, 0)
    built = _sensitivity(offsets_query)
    assert built.keys() == expected.keys()
    for key, count in expected.items():
        assert built[key] == count, key


def test_dbt_project_vars_for_the_offset_trend() -> None:
    variables = _vars()
    assert variables["offset_sensitivity_alphas"] == [0.05, 0.1, 0.2]
    assert variables["offset_sensitivity_cutoffs"] == [0.003, 0.005, 0.0075, 0.01]
    assert variables["offset_trend_alpha"] == 0.1
    assert variables["offset_trend_min_years"] == 4
    assert "offset_trend_threshold" not in variables


def test_sensitivity_singular_test_passes_then_fails_on_a_duplicate_row(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    run_dbt(["test", "--select", SENSITIVITY_SINGULAR], paths=paths)
    with _writable(paths) as con:
        con.execute(
            f"insert into marts.{SENSITIVITY} select * from marts.{SENSITIVITY}"
            " where method = 'mann_kendall' and parameter = 0.1 and trend_class = 'rising'"
        )
    with pytest.raises(DbtError):
        run_dbt(["test", "--select", SENSITIVITY_SINGULAR], paths=paths)


def _rows(paths: Paths, sql: str, params: list[Any] | None = None) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(sql, params or []).fetchall()
    finally:
        con.close()


def test_ring_rows_in_the_raw_table_change_no_site_mart_or_export(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    with _writable(paths) as con:
        con.execute(
            """
            insert into raw.offset_vegetation_trend by name
            select * replace ('offset_ring' as extent, 1 - ndvi_median as ndvi_median)
            from raw.offset_vegetation_trend
            """
        )
        con.execute(
            """
            insert into raw.offset_vegetation_trend by name
            select t.* replace (
                o.offset_id as offset_id,
                cast(2017 + r.k as bigint) as year,
                'offset_ring' as extent,
                'ok' as status,
                null as failure,
                0.2 + 0.05 * r.k as ndvi_median,
                6 as observation_count,
                5000 as pixel_count
            )
            from raw.offset_vegetation_trend t
            cross join (values ('900009'), ('900008')) o(offset_id)
            cross join range(6) r(k)
            where t.offset_id = '900001' and t.status = 'ok' and t.extent <> 'offset_ring'
              and t.year = (
                  select min(year) from raw.offset_vegetation_trend
                  where offset_id = '900001' and status = 'ok' and extent <> 'offset_ring'
              )
            """
        )
        ring_rows = con.execute(
            "select count(*) from raw.offset_vegetation_trend where extent = 'offset_ring'"
        ).fetchone()
        ring_only = con.execute(
            "select count(*) from raw.offset_vegetation_trend"
            " where extent = 'offset_ring' and offset_id in ('900009', '900008')"
        ).fetchone()
    assert ring_rows is not None and ring_rows[0] > 0
    assert ring_only is not None and ring_only[0] >= 12
    run_dbt(["run", "--select", TREND, SUMMARY, SENSITIVITY], paths=paths)
    run_dbt(["test", "--select", TREND, TREND_SINGULAR], paths=paths)

    assert _read_summary(paths) == _read_summary(offsets_warehouse)
    summary = _read_summary(paths)
    assert summary["900009"]["no_trend_reason"] == "not_measured"
    assert summary["900008"]["no_trend_reason"] == "no_valid_pixels"
    assert _rows(paths, f"select distinct extent from marts.{TREND}") == [("offset_site",)]
    queries: list[tuple[str, list[Any]]] = [
        (f"select * exclude (run_at) from marts.{TREND} order by offset_id, year", []),
        (export.OFFSET_TREND_QUERY, []),
        (export.OFFSET_SENSITIVITY_QUERY, []),
        (export.OFFSETS_FEATURES_QUERY + " order by s.offset_id", ["2026-11-15"]),
    ]
    for sql, params in queries:
        built = _rows(paths, sql, params)
        assert built, sql
        assert built == _rows(offsets_warehouse, sql, params), sql
