"""Marts fct_offset_vegetation_trend and fct_offset_vegetation_summary on the offsets fixture."""

import csv
import json
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from scipy.stats import theilslopes

from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, DbtError, run_dbt
from tests.fixture_root import OFFSET_VEGETATION_CSV

TREND = "fct_offset_vegetation_trend"
SUMMARY = "fct_offset_vegetation_summary"
SINGULAR = "assert_one_offset_vegetation_summary_row_per_current_offset"
TREND_SINGULAR = "assert_one_offset_vegetation_trend_row_per_offset_year"
MIN_OBSERVATIONS = 3
SCHEMA_YML = Path(PROJECT_DIR, "models", "marts", "schema.yml")
EM_DASH = "—"
SUMMARY_COLUMNS = (
    "offset_id, decision_year, slope_per_year, n_years, mean_before, mean_after, pixel_count,"
    " is_small_site, trend_class, no_trend_reason, offset_type, statutory_part, offset_bioregions"
)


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
    ("offset_id", "slope", "year_count", "trend_class", "mean_before", "mean_after"),
    [
        ("900001", 0.018, 6, "rising", 0.305, 0.365),
        ("900002", -0.01875, 5, "falling", 0.52, 0.464),
        ("900011", 0.002, 4, "flat", None, 0.30275),
    ],
)
def test_slopes_and_means_match_the_hand_computed_values(
    offsets_query: duckdb.DuckDBPyConnection,
    offset_id: str,
    slope: float,
    year_count: int,
    trend_class: str,
    mean_before: float | None,
    mean_after: float,
) -> None:
    row = _summary(offsets_query)[offset_id]
    assert row["slope_per_year"] == pytest.approx(slope, abs=1e-9)
    assert row["n_years"] == year_count
    assert row["trend_class"] == trend_class
    assert row["mean_after"] == pytest.approx(mean_after, abs=1e-9)
    assert row["mean_before"] == pytest.approx(mean_before, abs=1e-9)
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


def test_a_slope_of_exactly_the_threshold_with_float_error_stays_flat(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    raw_pairwise_slope = (0.405 - 0.4) / (2021 - 2020)
    assert raw_pairwise_slope > 0.005
    row = _summary(offsets_query)["900004"]
    assert row["slope_per_year"] == pytest.approx(0.005, abs=1e-9)
    assert row["trend_class"] == "flat"
    assert row["n_years"] == 2


def test_one_usable_year_is_too_few_years(offsets_query: duckdb.DuckDBPyConnection) -> None:
    row = _summary(offsets_query)["900010"]
    assert row["n_years"] == 1
    assert row["slope_per_year"] is None
    assert row["trend_class"] == "none"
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
    assert failed["trend_class"] == "none"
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
    assert placeholder["slope_per_year"] == pytest.approx(0.01125, abs=1e-9)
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


def test_offset_trend_threshold_var_changes_the_trend_class(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy(offsets_warehouse, tmp_path)
    run_dbt(["run", "--select", SUMMARY, "--vars", "{offset_trend_threshold: 0.001}"], paths=paths)
    assert _read_summary(paths)["900011"]["trend_class"] == "rising"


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
    assert {TREND, SUMMARY, SINGULAR, TREND_SINGULAR} <= {node["name"] for node in nodes}


def _models() -> dict[str, dict[str, Any]]:
    schema = yaml.safe_load(SCHEMA_YML.read_text())
    return {model["name"]: model for model in schema["models"] if model["name"] in (TREND, SUMMARY)}


def test_schema_documents_every_built_column(offsets_query: duckdb.DuckDBPyConnection) -> None:
    models = _models()
    assert set(models) == {TREND, SUMMARY}
    for name, model in models.items():
        assert str(model["description"]).strip()
        documented = [column["name"] for column in model["columns"]]
        built = [row[0] for row in offsets_query.execute(f"describe marts.{name}").fetchall()]
        assert documented == built, name
        assert all(str(column.get("description", "")).strip() for column in model["columns"]), name
    assert "Theil-Sen" in str(models[SUMMARY]["description"])


@pytest.mark.parametrize(
    "path",
    [
        PROJECT_DIR / "models" / "marts" / f"{TREND}.sql",
        PROJECT_DIR / "models" / "marts" / f"{SUMMARY}.sql",
        PROJECT_DIR / "tests" / f"{SINGULAR}.sql",
        PROJECT_DIR / "tests" / f"{TREND_SINGULAR}.sql",
        SCHEMA_YML,
        PROJECT_DIR / "dbt_project.yml",
    ],
    ids=lambda path: path.name,
)
def test_new_sql_and_yaml_contain_no_em_dash(path: Path) -> None:
    assert EM_DASH not in path.read_text()
