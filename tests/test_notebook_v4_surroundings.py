from pathlib import Path
from typing import Any

import duckdb
import nbformat
import numpy as np
import pandas as pd
import pytest

from accu_tracker.config import DATA_ENV, DUCKDB_ENV, Paths

NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks" / "06-v4-surroundings.ipynb"
OUTPUTS_ENV = "ACCU_TRACKER_OUTPUTS"
SURROUNDINGS_COLUMNS = [
    "offset_id",
    "site_class",
    "comparison_class",
    "not_compared_reason",
    "gap_slope_per_year",
    "gap_mk_p_value",
    "compared_years",
    "ring_land_fraction",
]
MIN_PAIRED_YEARS = 4
MIN_OBSERVATIONS = 3
SIDES_COLUMNS = ["comparison_class", "site_trend_class", "ring_trend_class", "offsets"]
# Fixture counts (docs/plans/2026-12-05-v4-sides.md, Fixture design). The ring class is empty
# when the offset is not compared.
FIXTURE_SIDES = {
    ("greener", "rising", "no_clear_trend"): 1,
    ("greener", "rising", "falling"): 1,
    ("browner", "rising", "rising"): 1,
    ("no_clear_difference", "no_clear_trend", "no_clear_trend"): 1,
    ("not_compared", "falling", ""): 1,
    ("not_compared", "not_tested", ""): 5,
}


def run_notebook(data_root: Path, outputs: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv(DATA_ENV, str(data_root))
    monkeypatch.delenv(DUCKDB_ENV, raising=False)
    monkeypatch.setenv(OUTPUTS_ENV, str(outputs))
    nb = nbformat.read(NOTEBOOK, as_version=4)
    namespace: dict[str, Any] = {"__name__": "__notebook__"}
    for index, cell in enumerate(nb.cells):
        if cell.cell_type != "code":
            continue
        try:
            exec(compile(cell.source, f"{NOTEBOOK.name}[cell {index}]", "exec"), namespace)
        except Exception as exc:
            raise AssertionError(f"cell {index} failed: {exc!r}") from exc
    return namespace


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def query(paths: Paths, sql: str) -> pd.DataFrame:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def test_surroundings_csv_matches_the_marts(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    written = pd.read_csv(outputs / "v4-surroundings.csv", dtype={"offset_id": str})
    assert list(written.columns) == SURROUNDINGS_COLUMNS
    expected = query(
        offsets_warehouse,
        """
        select s.offset_id, v.trend_class as site_class, s.comparison_class,
               s.not_compared_reason, s.gap_slope_per_year, s.gap_mk_p_value,
               s.compared_years, s.ring_land_fraction
        from marts.fct_offset_surroundings s
        join marts.fct_offset_vegetation_summary v using (offset_id)
        """,
    )
    current = query(offsets_warehouse, "select offset_id from marts.dim_offset where is_current")
    assert len(written) == len(expected) == len(current) > 0
    assert written["offset_id"].is_unique
    assert set(written["offset_id"]) == set(current["offset_id"].astype(str))
    left = written.sort_values("offset_id").reset_index(drop=True)
    right = expected.astype({"offset_id": str}).sort_values("offset_id").reset_index(drop=True)
    pd.testing.assert_frame_equal(left, right, check_dtype=False, check_exact=False)
    assert set(written["comparison_class"]) >= {"greener", "browner", "not_compared"}


def test_crosstab_counts_every_current_offset(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    surroundings = pd.read_csv(outputs / "v4-surroundings.csv", dtype={"offset_id": str})
    cross = pd.read_csv(outputs / "v4-crosstab.csv", index_col=0)
    assert cross.index.name == "site_class"
    assert int(cross.to_numpy().sum()) == len(surroundings)
    for site_class, row in cross.iterrows():
        for comparison_class, count in row.items():
            mask = (surroundings["site_class"] == site_class) & (
                surroundings["comparison_class"] == comparison_class
            )
            assert int(count) == int(mask.sum()), (site_class, comparison_class)


def test_year_correlation_is_pearson_over_paired_years(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    written = pd.read_csv(outputs / "v4-year-correlation.csv", dtype={"offset_id": str})
    assert list(written.columns) == ["offset_id", "paired_years", "pearson_r"]
    site = query(
        offsets_warehouse,
        f"""select offset_id, year, ndvi_median as site from marts.fct_offset_vegetation_trend
            where observation_count >= {MIN_OBSERVATIONS} and ndvi_median is not null""",
    )
    compared = query(
        offsets_warehouse,
        """select offset_id from marts.fct_offset_surroundings
           where comparison_class <> 'not_compared'""",
    )
    site = site[site["offset_id"].isin(compared["offset_id"])]
    ring = query(
        offsets_warehouse,
        f"""select offset_id, year, ndvi_median as ring from marts.fct_offset_ring_trend
            where observation_count >= {MIN_OBSERVATIONS} and ndvi_median is not null""",
    )
    paired = site.merge(ring, on=["offset_id", "year"])
    expected: dict[str, tuple[int, float]] = {}
    for offset_id, group in paired.groupby("offset_id"):
        if len(group) >= MIN_PAIRED_YEARS:
            expected[str(offset_id)] = (
                len(group),
                float(np.corrcoef(group["site"], group["ring"])[0, 1]),
            )
    assert expected
    assert "900002" not in set(written["offset_id"])
    assert set(written["offset_id"]) == set(expected)
    for _, row in written.iterrows():
        count, r = expected[row["offset_id"]]
        assert row["paired_years"] == count
        assert row["pearson_r"] == pytest.approx(r, abs=1e-9)
    assert (written["paired_years"] >= MIN_PAIRED_YEARS).all()


def test_markdown_names_the_crs_the_ring_and_the_methods() -> None:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    # Whitespace is collapsed so a needle may span a wrapped markdown line.
    text = " ".join(" ".join(c.source for c in nb.cells if c.cell_type == "markdown").split())
    for needle in (
        "V4",
        "EPSG:7844",
        "EPSG:3577",
        "500 m",
        "Mann-Kendall",
        "Theil-Sen",
        "st-b15f",
        "st-405f",
        "st-4c92",
        "CC BY-NC 4.0",
        "Creative Commons Attribution 4.0",
        "https://doi.org/10.1016/j.jag.2017.02.016",
        "Remote sensing monitoring of land restoration interventions in semi-arid environments"
        " with a before-after control-impact statistical design",
        "International Journal of Applied Earth Observation and Geoinformation 59, 42-52",
    ):
        assert needle in text, needle


def test_sides_csv_counts_offsets_by_comparison_site_and_ring_class(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    written = read_csv(outputs / "v4-sides.csv")
    assert list(written.columns) == SIDES_COLUMNS
    counts = {
        (row.comparison_class, row.site_trend_class, row.ring_trend_class): int(row.offsets)
        for row in written.itertuples(index=False)
    }
    assert len(counts) == len(written)
    assert counts == FIXTURE_SIDES
    expected = query(
        offsets_warehouse,
        """
        select s.comparison_class, v.trend_class, coalesce(s.ring_trend_class, '') as ring,
               count(*) as n
        from marts.fct_offset_surroundings s
        join marts.fct_offset_vegetation_summary v using (offset_id)
        group by 1, 2, 3
        """,
    )
    assert counts == {(a, b, c): int(n) for a, b, c, n in expected.itertuples(index=False)}
    current = query(
        offsets_warehouse, "select count(*) as n from marts.dim_offset where is_current"
    )
    assert sum(counts.values()) == int(current["n"].iloc[0])


def test_markdown_explains_the_sides_output() -> None:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    text = " ".join(" ".join(c.source for c in nb.cells if c.cell_type == "markdown").split())
    for needle in (
        "st-5a0c",
        "v4-sides.csv",
        "ring_trend_class",
        "which side moved",
        "not why a change happened",
        "EPSG:7844",
        "EPSG:3577",
    ):
        assert needle in text, needle
    assert "held steady" not in text
