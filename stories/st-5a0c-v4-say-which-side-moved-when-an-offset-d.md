---
id: st-5a0c
title: "V4: say which side moved when an offset differs from its surroundings"
type: feature
priority: P2
depends_on: []
touches: [README.md, dbt/models/marts/fct_offset_surroundings.sql, dbt/models/marts/schema.yml, dbt/tests/assert_offset_ring_trend_only_when_compared.sql, docs/plans/2026-12-05-v4-sides-design.md, docs/plans/2026-12-05-v4-sides.md, docs/research/framework-findings.md, notebooks/06-v4-surroundings.ipynb, notebooks/make_notebooks.py, site/README.md, site/offsets.html, site/offsets.js, src/accu_tracker/export.py, tests/fixtures/offset_ring_land_fraction.csv, tests/fixtures/offset_ring_vegetation_trend.csv, tests/test_export.py, tests/test_notebook_v4_surroundings.py, tests/test_offset_surroundings_mart.py, tests/test_offsets_docs.py, tests/test_offsets_site.py]
exclusive: false
created: 2026-12-05
updated: 2026-12-06
---

## Description

Follow-up to st-4069, approved by Jarrod on 2026-12-05 (design approach: in the database, like V4). 'Greener than its surroundings' can mean the site rose or the surroundings fell (offset 117: the ring fell from about 0.53 to 0.29 after 2020). marts.fct_offset_surroundings also classes the ring's own NDVI trend over the compared years with the site trend rule; the export carries it; the offsets page appends a clause to the surroundings line for greener and browner offsets, built from the site's page trend class and the ring class (site rose / fell / shows no clear trend; surroundings rose / fell / show no clear trend; both rose or fell with which faster; neither shows a clear trend on its own, but the difference between them does). The method section says the clause describes direction only, not cause, and gives the counts. Read-only sizing on luminosity 2026-12-05: greener 66 = site rose, surroundings no clear trend 26; both rose 5; site rose, surroundings fell 3 (117, 186, 3516); site no clear trend, surroundings fell 7; neither 25. Browner 14 = surroundings rose, site no clear trend 5; neither 9. Design: docs/plans/2026-12-05-v4-sides-design.md.

## Acceptance Criteria

- [ ] marts.fct_offset_surroundings has ring_trend_class (rising
- [ ] falling
- [ ] no_clear_trend)
- [ ] ring_slope_per_year and ring_mk_p_value for every compared offset over its compared years
- [ ] from mann_kendall_p_values with offset_mann_kendall_null and offset_trend_class with offset_trend_alpha and offset_trend_min_years; all three are null when the offset is not compared; tests check p and slope against scipy kendalltau and a Theil-Sen median
- [ ] The offsets export carries surroundings_ring_class; the field tuples
- [ ] manifest and export tests are updated
- [ ] The offsets detail panel appends the side clause after Greener or Browner than its surroundings
- [ ] built from the offset's trend_class and surroundings_ring_class with the design's wording (never 'held steady'); no clause for no clear difference or not compared; a site test covers every site class by ring class combination for greener and for browner
- [ ] The method section says the clause describes the direction of each side only
- [ ] not why a change happened
- [ ] and lists the counts by side for greener and browner
- [ ] notebooks/06-v4-surroundings.ipynb writes outputs/v4-sides.csv (comparison class by site class by ring class counts)
- [ ] built by make_notebooks.py
- [ ] with its test
- [ ] docs/research/framework-findings.md has a row for this story; the full gate passes

## Implementation Plan

# V4 follow-up: say which side moved Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use kit:build-flow to execute this plan.

**Goal:** For each greener or browner offset, say which side moved: class the 500 m ring's own NDVI trend over the compared years in the warehouse, export it, append a direction clause to the offsets page's surroundings line, count the clauses in the method section, and write the counts from the V4 notebook.

**Architecture:** `marts.fct_offset_surroundings` gains `ring_trend_class`, `ring_slope_per_year` and `ring_mk_p_value`, computed from the ring's yearly NDVI over the same compared years as the gap, with the site trend rule (the `mann_kendall_p_values` macro a second time in the model, the Theil-Sen median pairwise slope, `offset_trend_class`), null when the offset is not compared. The export carries the class as `surroundings_ring_class`. `site/offsets.js` builds the clause from the offset's own `trend_class` (the site side) and `surroundings_ring_class` (the ring side). `notebooks/06-v4-surroundings.ipynb` writes `outputs/v4-sides.csv`.

**Tech Stack:** Python 3.12 (conda env `accu-tracker`), DuckDB 1.5, dbt-duckdb 1.11, plain JavaScript (site, tested under node), nbformat, scipy, pytest, ruff, mypy.

Design: `docs/plans/2026-12-05-v4-sides-design.md` (already in the worktree). Story st-5a0c, follow-up to st-4069 (plan `docs/plans/2026-12-04-v4-surroundings.md`).

Conventions for every task:
- Activate the env first: `source "$(conda info --base)/etc/profile.d/conda.sh" && conda activate accu-tracker`, or prefix commands with `conda run -n accu-tracker`.
- Test first (kit:tdd): write the failing test, run it, see the expected failure, then implement.
- A targeted pytest file that uses `offsets_warehouse` takes about 3.5 minutes (it builds the fixture pipeline once per session). Run only the files named in the task; the full suite runs once, in Final verification.
- Node tests skip when `node` is not on PATH. A pass here means passed, not skipped: check the summary line.
- Fixed CRS pair: vectors EPSG:7844, areas and the Sentinel-2 grid EPSG:3577. Nothing here reprojects or touches geometry.
- Never publish or export a dataset whose `redistribute_public` is not true; the offsets rows in `data/SOURCES.md` already govern the offsets files and nothing here changes them.
- Page wording: "no clear trend", never "held steady".
- No commits, no push, no luminosity.

Tasks, files and batches (no two tasks in one batch edit the same file):

| Task | Depends on | Files | Batch |
| --- | --- | --- | --- |
| T1 Model, schema, singular test, fixtures, mart tests | none | `dbt/models/marts/fct_offset_surroundings.sql`, `dbt/models/marts/schema.yml`, `dbt/tests/assert_offset_ring_trend_only_when_compared.sql` (new), `tests/fixtures/offset_ring_vegetation_trend.csv`, `tests/fixtures/offset_ring_land_fraction.csv`, `tests/test_offset_surroundings_mart.py` | 1 |
| T2 Export field | T1 (column `ring_trend_class`, constant `RING_EXPECTED`) | `src/accu_tracker/export.py`, `tests/test_export.py`, `tests/test_offsets_site.py` (stub rows only) | 2 |
| T4 Notebook `v4-sides.csv` | T1 (column `ring_trend_class`) | `notebooks/make_notebooks.py`, `notebooks/06-v4-surroundings.ipynb` (generated), `tests/test_notebook_v4_surroundings.py` | 2 |
| T3 Page clause and method counts | T2 (field name and the stub rows' `surroundings_ring_class`; same test file) | `site/offsets.js`, `site/offsets.html`, `site/README.md`, `tests/test_offsets_site.py` | 3 |
| T5 Records | T1 to T4 for content only | `docs/research/framework-findings.md`, `README.md`, `tests/test_offsets_docs.py` | 3 |

---

### Fixture design (used by T1, T2, T4)

Only five fixture offsets have at least 4 usable site years (900001, 900002, 900005, 900006, 900011); 900006 must stay the no-clear-difference case and 900002 the water-by-land-fraction case (the V4 notebook test checks that a water ring with 5 paired years is left out of the correlation). Adding site rows to other offsets would move many site-mart expectations, so the site file is not touched. The change is ring rows and one land fraction:

- 900011 becomes a compared case: its ring falls by 0.002 a year over its four compared years.
- The too-few-years case moves from 900011 to 900010, which gets three ring rows (the old 900011 values) and a land fraction of 1.0. Its site has one usable year (2022: 5 observations; 2023 has 2; 2024 failed), so it has 1 compared year.
- The no-ring constant moves from 900010 to 900008 (no ring rows, no land fraction). 900003 and 900009 also stay `no_ring`.
- 900001, 900002, 900004, 900005, 900006 keep their ring rows and land fractions.

`tests/fixtures/offset_ring_vegetation_trend.csv`: replace the three `900011` lines with these four, and append the three `900010` lines at the end:

```
900011,2022,offset_ring,1,0.25,0.25,0.9,20000,18000,6,fixture,EPSG:3577,10,2022-08-01,2022-10-31,2026-11-15T00:00:00,ok,
900011,2023,offset_ring,1,0.248,0.248,0.9,20000,18000,6,fixture,EPSG:3577,10,2023-08-01,2023-10-31,2026-11-15T00:00:00,ok,
900011,2024,offset_ring,1,0.246,0.246,0.9,20000,18000,6,fixture,EPSG:3577,10,2024-08-01,2024-10-31,2026-11-15T00:00:00,ok,
900011,2025,offset_ring,1,0.244,0.244,0.9,20000,18000,6,fixture,EPSG:3577,10,2025-08-01,2025-10-31,2026-11-15T00:00:00,ok,
900010,2022,offset_ring,1,0.25,0.25,0.9,20000,18000,6,fixture,EPSG:3577,10,2022-08-01,2022-10-31,2026-11-15T00:00:00,ok,
900010,2023,offset_ring,1,0.252,0.252,0.9,20000,18000,6,fixture,EPSG:3577,10,2023-08-01,2023-10-31,2026-11-15T00:00:00,ok,
900010,2024,offset_ring,1,0.252,0.252,0.9,20000,18000,6,fixture,EPSG:3577,10,2024-08-01,2024-10-31,2026-11-15T00:00:00,ok,
```

`tests/fixtures/offset_ring_land_fraction.csv`: append

```
900010,120.0,120.0,1.0,1.0,2026-09-17,EPSG:7844,EPSG:3577,ha
```

`tests/fixture_root.py` needs no change: its writers read every row of both files.

Classes these values give, computed with scipy (`kendalltau`, `theilslopes`, alpha 0.10, at least 4 years) over the compared years (site and ring both ok with at least 3 observations, from the decision year on):

| Offset | Compared years | Gap (comparison) | Site `trend_class` | Ring trend | Clause on the page |
| --- | --- | --- | --- | --- | --- |
| 900001 | 2019-2024 (6) | greener, p 0.0027778, slope +0.02 | rising | no_clear_trend, p 0.1266305 (ties), slope -0.002 | the site rose; its surroundings show no clear trend |
| 900011 | 2022-2025 (4) | greener, p 1/12 (0.0833333), slope +0.004 | rising (p 0.0709515, ties) | falling, p 1/12, slope -0.002 | the site rose and its surroundings fell |
| 900005 | 2018-2022 (5) | browner, p 1/60 (0.0166667), slope -0.02 | rising | rising, p 1/60, slope +0.03 | both rose, the surroundings faster |
| 900006 | 2019-2023 (5) | no_clear_difference, p 1.0, slope 0 | no_clear_trend | no_clear_trend, p 0.2962699 (ties), slope +0.0075 | none (no clear difference) |
| 900002 | 2019-2023 (5) | not_compared, ring_mostly_water (land fraction 0.5) | falling | null | none |
| 900004 | 2020-2022 (3) | not_compared, ring_mostly_water (NDVI -0.3) | not_tested | null | none |
| 900010 | 2022 (1) | not_compared, too_few_years | not_tested | null | none |
| 900003, 900008, 900009 | 0 | not_compared, no_ring | not_tested | null | none |

The site class over the compared years equals `trend_class` for every compared fixture offset. Ring classes under greener and browner: no_clear_trend (900001), falling (900011), rising (900005). The page test in T3 covers all 18 site-class by ring-class combinations for greener and browner with stub rows.

Existing expectations that move: in `tests/test_offset_surroundings_mart.py`, `TOO_FEW_YEARS` becomes 900010, `NO_RING` becomes 900008, `EXPECTED` gains 900011 as greener, and the column list gains three columns (T1). `tests/test_export.py` and `tests/test_notebook_v4_surroundings.py` read those constants or recompute from the marts, so no number in them changes; 900011 now appears in `v4-year-correlation.csv` (4 paired years), which that test recomputes. In `tests/test_offsets_site.py` the detail-panel texts of stub offsets 12 and 100 change (T3). No site-mart or V5 expectation moves: the site file is unchanged.

---

### Task 1: Ring trend columns in `marts.fct_offset_surroundings`

**Files:**
- Modify: `tests/fixtures/offset_ring_vegetation_trend.csv`, `tests/fixtures/offset_ring_land_fraction.csv` (as in Fixture design)
- Modify: `tests/test_offset_surroundings_mart.py` (whole file below)
- Modify: `dbt/models/marts/fct_offset_surroundings.sql` (whole file below)
- Modify: `dbt/models/marts/schema.yml` (the `fct_offset_surroundings` entry, lines 616-668)
- Create: `dbt/tests/assert_offset_ring_trend_only_when_compared.sql`

**Step 1: Fixtures.** Apply the two CSV changes in Fixture design exactly.

**Step 2: Failing tests.** Replace `tests/test_offset_surroundings_mart.py` with:

```python
"""Marts fct_offset_ring_trend and fct_offset_surroundings (V4, st-5a0c) on the offsets fixture."""

import json

import duckdb
import pandas as pd
import yaml
from scipy.stats import kendalltau, theilslopes

from accu_tracker import s2_trend
from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, run_dbt
from tests.fixture_root import OFFSET_RING_VEGETATION_CSV, OFFSET_VEGETATION_CSV

SURROUNDINGS = "fct_offset_surroundings"
RING_TREND = "fct_offset_ring_trend"
DBT_PROJECT = PROJECT_DIR / "dbt_project.yml"
SCHEMA = PROJECT_DIR / "models" / "marts" / "schema.yml"
RING_SINGULAR_TEST = "assert_offset_ring_trend_only_when_compared"
SURROUNDINGS_COLUMNS = [
    "offset_id",
    "comparison_class",
    "not_compared_reason",
    "gap_slope_per_year",
    "gap_mk_p_value",
    "compared_years",
    "ring_land_fraction",
    "ring_trend_class",
    "ring_slope_per_year",
    "ring_mk_p_value",
]
RING_COLUMNS = ["offset_id", "year", "ndvi_median", "observation_count"]

# Fixture cases. Site series: tests/fixtures/offsets/offset_vegetation_trend.csv. Ring series:
# tests/fixtures/offset_ring_vegetation_trend.csv. Land fractions:
# tests/fixtures/offset_ring_land_fraction.csv.
GREENER = "900001"  # site rising; ring has ties, p 0.1266: no clear trend
GREENER_RING_FALLING = "900011"  # site rising; ring -0.002 a year over 2022-2025, p 1/12
BROWNER = "900005"  # site rising; ring +0.03 a year, p 1/60
NO_CLEAR_DIFFERENCE = "900006"  # ring has ties, p 0.2963: no clear trend
WATER_BY_LAND_FRACTION = "900002"
WATER_BY_NDVI = "900004"
TOO_FEW_YEARS = "900010"  # 1 paired year: the site's 2023 has 2 observations, its 2024 failed
NO_RING = "900008"
EXPECTED = {
    GREENER: ("greener", None),
    GREENER_RING_FALLING: ("greener", None),
    BROWNER: ("browner", None),
    NO_CLEAR_DIFFERENCE: ("no_clear_difference", None),
    WATER_BY_LAND_FRACTION: ("not_compared", "ring_mostly_water"),
    WATER_BY_NDVI: ("not_compared", "ring_mostly_water"),
    TOO_FEW_YEARS: ("not_compared", "too_few_years"),
    NO_RING: ("not_compared", "no_ring"),
}
RING_EXPECTED = {
    GREENER: "no_clear_trend",
    GREENER_RING_FALLING: "falling",
    BROWNER: "rising",
    NO_CLEAR_DIFFERENCE: "no_clear_trend",
}
GREENER_DECISION_YEAR = 2019
EPSILON = 1e-9
# The macro's tie-corrected normal p uses an erfc approximation with absolute error below 1.5e-7.
TIED_P_TOLERANCE = 1e-6
MIN_OBSERVATIONS = 3


def _rows(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, object]]:
    cursor = con.execute(f"select * from marts.{SURROUNDINGS}")
    names = [column[0] for column in cursor.description]
    return {str(row[0]): dict(zip(names, row, strict=True)) for row in cursor.fetchall()}


def _hand_gap(offset_id: str, from_year: int) -> tuple[list[int], list[float]]:
    site = pd.read_csv(OFFSET_VEGETATION_CSV, dtype={"project_id": str})
    ring = pd.read_csv(OFFSET_RING_VEGETATION_CSV, dtype={"project_id": str})
    merged = site[site.project_id == offset_id].merge(
        ring[ring.project_id == offset_id], on="year", suffixes=("_site", "_ring")
    )
    merged = merged[merged.year >= from_year].sort_values("year")
    return list(merged.year), list(merged.ndvi_median_site - merged.ndvi_median_ring)


def _decision_years(con: duckdb.DuckDBPyConnection) -> dict[str, int | None]:
    rows = con.execute(
        "select offset_id, year(decision_date) from marts.dim_offset where is_current"
    ).fetchall()
    return {str(offset_id): year for offset_id, year in rows}


def _hand_ring(offset_id: str, from_year: int | None) -> tuple[list[int], list[float]]:
    """The ring's NDVI over the compared years: site and ring ok with enough observations."""
    sides = []
    for path in (OFFSET_VEGETATION_CSV, OFFSET_RING_VEGETATION_CSV):
        table = pd.read_csv(path, dtype={"project_id": str})
        kept = table[
            (table.project_id == offset_id)
            & (table.status == "ok")
            & (table.observation_count >= MIN_OBSERVATIONS)
            & table.ndvi_median.notna()
        ]
        sides.append(kept[["year", "ndvi_median"]])
    merged = sides[0].merge(sides[1], on="year", suffixes=("_site", "_ring")).sort_values("year")
    if from_year is not None:
        merged = merged[merged.year >= from_year]
    return [int(year) for year in merged.year], [float(v) for v in merged.ndvi_median_ring]


def test_surroundings_columns_and_one_row_per_current_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    cursor = offsets_query.execute(f"select * from marts.{SURROUNDINGS}")
    assert [column[0] for column in cursor.description] == SURROUNDINGS_COLUMNS
    ids = sorted(str(row[0]) for row in cursor.fetchall())
    current = offsets_query.execute(
        "select offset_id from marts.dim_offset where is_current order by offset_id"
    ).fetchall()
    assert ids == [str(row[0]) for row in current]


def test_each_case_has_its_class_and_reason(offsets_query: duckdb.DuckDBPyConnection) -> None:
    rows = _rows(offsets_query)
    for offset_id, row in rows.items():
        expected = EXPECTED.get(offset_id, ("not_compared", "no_ring"))
        assert (row["comparison_class"], row["not_compared_reason"]) == expected, offset_id
    assert set(EXPECTED) <= set(rows)


def test_greener_gap_slope_and_p_match_scipy(offsets_query: duckdb.DuckDBPyConnection) -> None:
    row = _rows(offsets_query)[GREENER]
    years, gap = _hand_gap(GREENER, GREENER_DECISION_YEAR)
    assert row["compared_years"] == len(years)
    assert abs(float(str(row["gap_slope_per_year"])) - theilslopes(gap, years)[0]) < EPSILON
    assert abs(float(str(row["gap_mk_p_value"])) - kendalltau(years, gap).pvalue) < EPSILON
    assert row["ring_land_fraction"] == 1.0


def test_not_compared_rows_have_no_slope_or_p(offsets_query: duckdb.DuckDBPyConnection) -> None:
    for offset_id, row in _rows(offsets_query).items():
        if row["comparison_class"] == "not_compared":
            assert row["gap_slope_per_year"] is None, offset_id
            assert row["gap_mk_p_value"] is None, offset_id


def test_ring_trend_columns_and_ok_rows_only(offsets_query: duckdb.DuckDBPyConnection) -> None:
    cursor = offsets_query.execute(f"select * from marts.{RING_TREND}")
    assert [column[0] for column in cursor.description] == RING_COLUMNS
    ring = pd.read_csv(OFFSET_RING_VEGETATION_CSV)
    assert len(cursor.fetchall()) == int((ring.status == "ok").sum())


def test_ring_thresholds_match_python() -> None:
    variables = yaml.safe_load(DBT_PROJECT.read_text())["vars"]
    assert variables["offset_ring_land_fraction_min"] == s2_trend.LAND_FRACTION_THRESHOLD
    assert variables["offset_ring_water_ndvi_cutoff"] == s2_trend.WATER_NDVI_CUTOFF
    assert variables["offset_ring_water_year_share"] == s2_trend.WATER_YEAR_SHARE


def test_ring_trend_class_for_each_compared_case(offsets_query: duckdb.DuckDBPyConnection) -> None:
    rows = _rows(offsets_query)
    compared = {o for o, row in rows.items() if row["comparison_class"] != "not_compared"}
    assert compared == set(RING_EXPECTED)
    for offset_id, ring_class in RING_EXPECTED.items():
        assert rows[offset_id]["ring_trend_class"] == ring_class, offset_id
    under_a_difference = {
        rows[o]["ring_trend_class"]
        for o in compared
        if rows[o]["comparison_class"] in {"greener", "browner"}
    }
    assert under_a_difference == {"rising", "falling", "no_clear_trend"}


def test_ring_slope_and_p_match_scipy_for_every_compared_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    decision_years = _decision_years(offsets_query)
    rows = _rows(offsets_query)
    tied = 0
    for offset_id in RING_EXPECTED:
        row = rows[offset_id]
        years, ring = _hand_ring(offset_id, decision_years[offset_id])
        assert row["compared_years"] == len(years), offset_id
        assert len(years) >= 4, offset_id
        has_ties = len(set(ring)) < len(ring)
        tolerance = TIED_P_TOLERANCE if has_ties else EPSILON
        slope = float(str(row["ring_slope_per_year"]))
        p_value = float(str(row["ring_mk_p_value"]))
        assert abs(slope - theilslopes(ring, years)[0]) < EPSILON, offset_id
        assert abs(p_value - kendalltau(years, ring).pvalue) < tolerance, offset_id
        tied += has_ties
    assert tied == 2


def test_greener_offset_with_a_falling_ring_has_the_hand_values(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    row = _rows(offsets_query)[GREENER_RING_FALLING]
    assert (row["comparison_class"], row["compared_years"]) == ("greener", 4)
    assert abs(float(str(row["gap_slope_per_year"])) - 0.004) < EPSILON
    assert abs(float(str(row["gap_mk_p_value"])) - 1 / 12) < EPSILON
    assert row["ring_trend_class"] == "falling"
    assert abs(float(str(row["ring_slope_per_year"])) + 0.002) < EPSILON
    assert abs(float(str(row["ring_mk_p_value"])) - 1 / 12) < EPSILON


def test_ring_trend_class_follows_the_site_rule(offsets_query: duckdb.DuckDBPyConnection) -> None:
    alpha = yaml.safe_load(DBT_PROJECT.read_text())["vars"]["offset_trend_alpha"]
    for offset_id, row in _rows(offsets_query).items():
        if row["comparison_class"] == "not_compared":
            continue
        p_value = float(str(row["ring_mk_p_value"]))
        slope = float(str(row["ring_slope_per_year"]))
        if p_value < alpha and slope > 0:
            expected = "rising"
        elif p_value < alpha and slope < 0:
            expected = "falling"
        else:
            expected = "no_clear_trend"
        assert row["ring_trend_class"] == expected, offset_id


def test_not_compared_rows_have_no_ring_trend(offsets_query: duckdb.DuckDBPyConnection) -> None:
    checked = set()
    for offset_id, row in _rows(offsets_query).items():
        if row["comparison_class"] != "not_compared":
            continue
        assert row["ring_trend_class"] is None, offset_id
        assert row["ring_slope_per_year"] is None, offset_id
        assert row["ring_mk_p_value"] is None, offset_id
        checked.add(offset_id)
    # 900002 has 5 paired years, so the model computes a ring p and slope before nulling them.
    assert {WATER_BY_LAND_FRACTION, WATER_BY_NDVI, TOO_FEW_YEARS, NO_RING} <= checked


def test_schema_documents_and_tests_the_ring_trend_columns() -> None:
    schema = yaml.safe_load(SCHEMA.read_text())
    model = next(m for m in schema["models"] if m["name"] == SURROUNDINGS)
    columns = {c["name"]: c for c in model["columns"]}
    for name in SURROUNDINGS_COLUMNS:
        assert str(columns.get(name, {}).get("description", "")).strip(), name
    accepted = [
        test["accepted_values"]["arguments"]["values"]
        for test in columns["ring_trend_class"].get("tests", [])
        if isinstance(test, dict) and "accepted_values" in test
    ]
    assert accepted == [["rising", "falling", "no_clear_trend"]]


def test_ring_trend_singular_test_is_selected_by_the_offsets_tag(
    offsets_warehouse: Paths,
) -> None:
    assert (PROJECT_DIR / "tests" / f"{RING_SINGULAR_TEST}.sql").is_file()
    result = run_dbt(
        ["ls", "--select", "tag:offsets", "--output", "json", "--output-keys", "name"],
        paths=offsets_warehouse,
    )
    names = {
        json.loads(line)["name"] for line in result.stdout.splitlines() if line.startswith("{")
    }
    assert RING_SINGULAR_TEST in names
```

**Step 3: Run.** `conda run -n accu-tracker pytest -q tests/test_offset_surroundings_mart.py`. Expected FAIL: `test_surroundings_columns_and_one_row_per_current_offset` (three columns missing), the ring tests with `KeyError: 'ring_trend_class'` (or `'ring_slope_per_year'`), `test_schema_documents_and_tests_the_ring_trend_columns` (no description for `ring_trend_class`), `test_ring_trend_singular_test_is_selected_by_the_offsets_tag` (file missing). `test_each_case_has_its_class_and_reason` and `test_greener_gap_slope_and_p_match_scipy` already PASS on the new fixture: the existing model classes 900011 greener and 900010 too_few_years.

**Step 4: Model.** Replace `dbt/models/marts/fct_offset_surroundings.sql` with (the existing CTEs are unchanged except `paired`, which also carries the ring value, and `joined`):

```sql
{{ config(tags=['offsets']) }}

-- V4: one row per current offset comparing its NDVI trend with its 500 m ring. The gap is site
-- ndvi_median minus ring ndvi_median over the years where both have at least
-- var('min_observations') clear observations, from the decision year on (all years without one),
-- the fitted-year rule of fct_offset_vegetation_summary. The gap is tested with the same
-- Mann-Kendall macro, alpha and minimum years as the site trend: greener when p < alpha and the
-- Theil-Sen gap slope > 0, browner when < 0, no_clear_difference otherwise. not_compared reasons,
-- in order: no_ring (no ring result or land fraction), ring_mostly_water (land fraction under
-- var('offset_ring_land_fraction_min'), or ring yearly median NDVI below
-- var('offset_ring_water_ndvi_cutoff') in at least var('offset_ring_water_year_share') of its ok
-- years; s2_trend.water_dominated_rings uses the same rule), too_few_years.
-- The ring's own trend over the same compared years (st-5a0c) follows the site trend rule: the
-- same macro on the ring's yearly ndvi_median, the Theil-Sen slope as the median pairwise slope,
-- and offset_trend_class at the same alpha and minimum years. ring_trend_class,
-- ring_slope_per_year and ring_mk_p_value are null when the offset is not compared.
{% set min_obs = var('min_observations', 3) %}
{% set alpha = var('offset_trend_alpha', 0.10) %}
{% set min_years = var('offset_trend_min_years', 4) %}
{% set land_min = var('offset_ring_land_fraction_min', 0.9) %}
{% set water_cutoff = var('offset_ring_water_ndvi_cutoff', 0.0) %}
{% set water_share = var('offset_ring_water_year_share', 0.5) %}

with current_offsets as (

    select offset_id, year(decision_date) as decision_year
    from {{ ref('dim_offset') }}
    where is_current

),

site as (

    select offset_id, year, ndvi_median
    from {{ ref('fct_offset_vegetation_trend') }}
    where observation_count >= {{ min_obs }}
      and ndvi_median is not null

),

ring as (

    select offset_id, year, ndvi_median, observation_count
    from {{ ref('fct_offset_ring_trend') }}
    where ndvi_median is not null

),

ring_water as (

    select
        offset_id,
        count(*) as ring_years,
        count(*) filter (where ndvi_median < {{ water_cutoff }}) as low_years
    from ring
    group by 1

),

land as (

    select offset_id, land_fraction
    from {{ source('raw', 'offset_ring_land_fraction') }}

),

paired as (

    select
        s.offset_id,
        s.year,
        s.ndvi_median - r.ndvi_median as ndvi_median,
        r.ndvi_median as ring_ndvi_median
    from site s
    join ring r on r.offset_id = s.offset_id and r.year = s.year
    join current_offsets c on c.offset_id = s.offset_id
    where r.observation_count >= {{ min_obs }}
      and (c.decision_year is null or s.year >= c.decision_year)

),

gap_pairs as (

    select a.offset_id, (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from paired a
    join paired b on a.offset_id = b.offset_id and b.year > a.year

),

gap_slopes as (

    select offset_id, median(slope) as gap_slope_per_year
    from gap_pairs
    group by 1

),

gap_years as (

    select offset_id, count(*) as compared_years
    from paired
    group by 1

),

gap_p as (

    {{ mann_kendall_p_values('paired', 'offset_id', ref('offset_mann_kendall_null'), min_years) }}

),

ring_series as (

    -- the ring's own yearly NDVI over the compared years
    select offset_id, year, ring_ndvi_median as ndvi_median
    from paired

),

ring_pairs as (

    select a.offset_id, (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from ring_series a
    join ring_series b on a.offset_id = b.offset_id and b.year > a.year

),

ring_slopes as (

    select offset_id, median(slope) as ring_slope_per_year
    from ring_pairs
    group by 1

),

ring_p as (

    {{ mann_kendall_p_values('ring_series', 'offset_id', ref('offset_mann_kendall_null'), min_years) }}

),

joined as (

    select
        c.offset_id,
        l.land_fraction as ring_land_fraction,
        coalesce(w.ring_years, 0) as ring_years,
        coalesce(w.low_years, 0) as low_years,
        coalesce(y.compared_years, 0) as compared_years,
        g.gap_slope_per_year,
        p.mk_p_value as gap_mk_p_value,
        rs.ring_slope_per_year,
        rp.mk_p_value as ring_mk_p_value,
        rp.fitted_years as ring_fitted_years
    from current_offsets c
    left join land l using (offset_id)
    left join ring_water w using (offset_id)
    left join gap_years y using (offset_id)
    left join gap_slopes g using (offset_id)
    left join gap_p p using (offset_id)
    left join ring_slopes rs using (offset_id)
    left join ring_p rp using (offset_id)

),

reasoned as (

    select
        *,
        case
            when ring_years = 0 or ring_land_fraction is null then 'no_ring'
            when ring_land_fraction < {{ land_min }}
                or low_years >= {{ water_share }} * ring_years then 'ring_mostly_water'
            when compared_years < {{ min_years }} or gap_mk_p_value is null then 'too_few_years'
        end as not_compared_reason
    from joined

)

select
    offset_id,
    case
        when not_compared_reason is not null then 'not_compared'
        when gap_mk_p_value < {{ alpha }} and gap_slope_per_year > 0 then 'greener'
        when gap_mk_p_value < {{ alpha }} and gap_slope_per_year < 0 then 'browner'
        else 'no_clear_difference'
    end as comparison_class,
    not_compared_reason,
    case when not_compared_reason is null then gap_slope_per_year end as gap_slope_per_year,
    case when not_compared_reason is null then gap_mk_p_value end as gap_mk_p_value,
    compared_years,
    ring_land_fraction,
    case
        when not_compared_reason is null
            then {{ offset_trend_class('ring_mk_p_value', 'ring_slope_per_year', 'ring_fitted_years', alpha, min_years) }}
    end as ring_trend_class,
    case when not_compared_reason is null then ring_slope_per_year end as ring_slope_per_year,
    case when not_compared_reason is null then ring_mk_p_value end as ring_mk_p_value
from reasoned
```

Notes: the macro returns a `with mk_... select ...` statement; calling it twice puts one nested WITH block in each of `gap_p` and `ring_p`. Their `mk_` names are scoped to each block, and DuckDB 1.5.6 accepts two sibling CTEs that each hold a nested WITH with the same inner names (checked on 2026-12-05). The extra `ring_ndvi_median` column in `paired` is ignored by the macro, which reads only `offset_id`, `year` and `ndvi_median`. A compared offset has at least `min_years` compared years, so `ring_p` always has its row and `ring_trend_class` cannot be `not_tested`; the accepted-values test below would fail if it were.

**Step 5: Schema.** In `dbt/models/marts/schema.yml`, `fct_offset_surroundings` entry: append to the model `description` (after "NDVI is unitless; the gap slope is NDVI per year."):

```yaml
      The ring's own trend over the same compared years is classed with the site trend rule
      (ring_trend_class, ring_slope_per_year, ring_mk_p_value; st-5a0c), null when not compared.
```

and append after the `ring_land_fraction` column:

```yaml
      - name: ring_trend_class
        description: >-
          The ring's own NDVI trend over the compared years (st-5a0c): rising or falling when the
          Mann-Kendall p is below var offset_trend_alpha and the Theil-Sen slope is positive or
          negative, no_clear_trend otherwise, as the site trend class. Null when not compared.
        tests:
          - accepted_values:
              arguments:
                values: ['rising', 'falling', 'no_clear_trend']
              config: {tags: [offsets]}
      - name: ring_slope_per_year
        description: >-
          Theil-Sen slope of the ring's annual median NDVI over the compared years, NDVI per year;
          null when not compared.
      - name: ring_mk_p_value
        description: >-
          Two-sided Mann-Kendall p of the ring's annual median NDVI over the compared years; null
          when not compared.
```

**Step 6: Singular test.** Create `dbt/tests/assert_offset_ring_trend_only_when_compared.sql`:

```sql
{{ config(tags=['offsets']) }}

-- The ring trend columns of fct_offset_surroundings (st-5a0c) are all filled for every compared
-- offset and all null for every offset that is not compared.
select offset_id, comparison_class, ring_trend_class, ring_slope_per_year, ring_mk_p_value
from {{ ref('fct_offset_surroundings') }}
where (
        comparison_class = 'not_compared'
        and (
            ring_trend_class is not null
            or ring_slope_per_year is not null
            or ring_mk_p_value is not null
        )
    )
    or (
        comparison_class <> 'not_compared'
        and (ring_trend_class is null or ring_slope_per_year is null or ring_mk_p_value is null)
    )
```

The `offsets_warehouse` fixture runs `build(paths)`, which runs this test and the accepted-values test; a failure there fails the fixture.

**Step 7: Run.** `conda run -n accu-tracker pytest -q tests/test_offset_surroundings_mart.py tests/test_notebook_v4_surroundings.py tests/test_offsets_vegetation_mart.py tests/test_export.py::test_offsets_features_carry_the_surroundings_cases tests/test_export.py::test_offset_trend_rows_carry_the_ring_series tests/test_offsets_site.py::test_chart_draws_fitted_and_left_out_years_for_real_offsets`. Expected PASS: the new mart tests, and the existing tests that read the moved fixture cases (the export test now checks 900010, which has site and ring rows for 2022 and 2023, and still gets null `ring_ndvi_median` because it is not compared). Then `conda run -n accu-tracker ruff check tests` and `conda run -n accu-tracker ruff format --check tests`: clean.

---

### Task 2: Export `surroundings_ring_class`

Depends on T1. Runs in batch 2 beside T4 (no shared files).

**Files:**
- Modify: `src/accu_tracker/export.py` (`OFFSET_FEATURE_FIELDS` at line 202, `OFFSETS_FEATURES_QUERY` at line 283)
- Modify: `tests/test_export.py` (import at line 51, `test_offsets_constants` at line 1027, the test copy of `OFFSETS_FEATURES_QUERY` at about line 951, `test_offsets_features_carry_only_the_allowlist_and_match_the_marts` at about line 1161, new test after `test_offsets_features_carry_the_surroundings_cases` at about line 1199)
- Modify: `tests/test_offsets_site.py` (the four stub rows in `_stub_features`, lines 155-238, only)

The manifest has no per-field list (each offsets entry records `as_of`, rows, CRS pair, area CRS and unit, licence and attribution), so no manifest code changes; the existing manifest row-count test covers the file, and T5 adds the field to the README's offsets file contract.

**Step 1: Failing tests.** In `tests/test_export.py`:

Import (replace the block at line 51):

```python
from tests.test_offset_surroundings_mart import (
    GREENER,
    NO_RING,
    RING_EXPECTED,
    TOO_FEW_YEARS,
    WATER_BY_LAND_FRACTION,
    WATER_BY_NDVI,
)
```

In `test_offsets_constants`, the `OFFSET_FEATURE_FIELDS` tuple ends:

```python
        "surroundings_class",
        "surroundings_reason",
        "surroundings_slope",
        "surroundings_p",
        "surroundings_ring_class",
    )
```

The test copy of the query:

```python
OFFSETS_FEATURES_QUERY = (
    "select s.offset_id, s.offset_type, s.statutory_part, s.offset_bioregions, "
    "a.stated_area_ha, a.computed_area_ha, s.decision_year, s.trend_class, "
    "s.slope_per_year, s.mk_p_value, s.fitted_years, s.is_small_site, "
    "v.comparison_class, v.not_compared_reason, v.gap_slope_per_year, v.gap_mk_p_value, "
    "v.ring_trend_class "
    "from marts.fct_offset_vegetation_summary s "
    "left join marts.fct_offset_area a on a.offset_id = s.offset_id and a.as_of = ? "
    "left join marts.fct_offset_surroundings v on v.offset_id = s.offset_id"
)
```

In `test_offsets_features_carry_only_the_allowlist_and_match_the_marts`, after the `surroundings_reason` assertion:

```python
        assert feature["properties"]["surroundings_ring_class"] == want["surroundings_ring_class"]
```

New test after `test_offsets_features_carry_the_surroundings_cases`:

```python
def test_offsets_features_carry_the_ring_class(offsets_paths: Paths, tmp_path: Path) -> None:
    manifest = export_offsets(offsets_paths, tmp_path)
    features = exported_json(offsets_paths, manifest, "offsets")["features"]
    props = {f["properties"]["offset_id"]: f["properties"] for f in features}
    for offset_id, ring_class in RING_EXPECTED.items():
        assert props[offset_id]["surroundings_ring_class"] == ring_class, offset_id
    not_compared = [p for p in props.values() if p["surroundings_class"] == "not_compared"]
    assert not_compared
    assert all(p["surroundings_ring_class"] is None for p in not_compared)
    assert props[WATER_BY_LAND_FRACTION]["surroundings_ring_class"] is None
```

In `tests/test_offsets_site.py` `_stub_features`, add one key after `"surroundings_p"` in each stub row (the loop asserts `tuple(properties) == OFFSET_FEATURE_FIELDS`, so order matters):
- offset "12" (rising, greener): `"surroundings_ring_class": "falling",`
- offset "3" (not_tested, not_compared): `"surroundings_ring_class": None,`
- offset "100" (falling, browner): `"surroundings_ring_class": "rising",`
- offset "7" (no_clear_trend, no_clear_difference): `"surroundings_ring_class": "no_clear_trend",`

**Step 2: Run.** `conda run -n accu-tracker pytest -q tests/test_export.py`. Expected FAIL: `test_offsets_constants` (tuple differs), `test_offsets_features_carry_only_the_allowlist_and_match_the_marts` (`ValueError` from `zip(..., strict=True)`: 17 query columns, 16 fields), `test_offsets_features_carry_the_ring_class` (`KeyError: 'surroundings_ring_class'`).

**Step 3: Implement.** In `src/accu_tracker/export.py`:

```python
OFFSET_FEATURE_FIELDS = (
    "offset_id",
    "offset_type",
    "statutory_part",
    "offset_bioregions",
    "stated_area_ha",
    "computed_area_ha",
    "decision_year",
    "trend_class",
    "slope_per_year",
    "mk_p_value",
    "fitted_years",
    "is_small_site",
    "surroundings_class",
    "surroundings_reason",
    "surroundings_slope",
    "surroundings_p",
    "surroundings_ring_class",
)
```

```python
OFFSETS_FEATURES_QUERY = (
    "select s.offset_id, s.offset_type, s.statutory_part, s.offset_bioregions, "
    "a.stated_area_ha, a.computed_area_ha, s.decision_year, s.trend_class, "
    "s.slope_per_year, s.mk_p_value, s.fitted_years, s.is_small_site, "
    "v.comparison_class as surroundings_class, v.not_compared_reason as surroundings_reason, "
    "v.gap_slope_per_year as surroundings_slope, v.gap_mk_p_value as surroundings_p, "
    "v.ring_trend_class as surroundings_ring_class "
    "from marts.fct_offset_vegetation_summary s "
    "left join marts.fct_offset_area a on a.offset_id = s.offset_id and a.as_of = ? "
    "left join marts.fct_offset_surroundings v on v.offset_id = s.offset_id"
)
```

The mart already nulls `ring_trend_class` for offsets that are not compared, and the points file keeps only `offset_id` and `trend_class`. `notebooks/05-v1-register-check.ipynb` imports `OFFSET_FEATURE_FIELDS` and `OFFSETS_FEATURES_QUERY` at run time, so `tests/test_notebook_v1_check.py` follows without an edit.

**Step 4: Run.** `conda run -n accu-tracker pytest -q tests/test_export.py tests/test_notebook_v1_check.py tests/test_offsets_site.py`. Expected PASS. Then `conda run -n accu-tracker mypy src`, `conda run -n accu-tracker ruff check src tests`, `conda run -n accu-tracker ruff format --check src tests`: clean.

---

### Task 3: Offsets page: side clause and method counts

Depends on T2 (the stub rows carry `surroundings_ring_class`, and both tasks edit `tests/test_offsets_site.py`). Runs in batch 3 beside T5.

**Files:**
- Modify: `site/offsets.js` (constants after `SURROUNDINGS_REASONS` at line 56-60; helpers before `surroundingsText` at line 228; `sideCounts` after `surroundingsCounts` at line 527-535; `renderSideCounts` after `renderSurroundingsCounts` at line 588-605; call in `renderPage` after line 1431; exports at line 2090-2092 and 2137-2138)
- Modify: `site/offsets.html` (method section, after `<ul id="surroundings-counts"></ul>` at line 72)
- Modify: `site/README.md` (end of the "Chart:" paragraph, line 60)
- Modify: `tests/test_offsets_site.py`

**Step 1: Failing tests.** In `tests/test_offsets_site.py`:

`OFFSET_PAGE_IDS` (line 46): after `"surroundings-counts",` add

```python
    "surroundings-sides-method",
    "surroundings-sides",
```

In `test_detail_panel_compares_the_offset_with_its_surroundings` (line 2010), replace the `byClass` expectation:

```python
    assert result["byClass"] == {
        "12": "Greener than its surroundings: the site rose and its surroundings fell",
        "100": "Browner than its surroundings: the site fell and its surroundings rose",
        "7": "No clear difference from its surroundings",
        "3": "Not compared: no ring was measured",
    }
```

Add after the "Ring line on the chart, method paragraph and counts (V4 surroundings)" block, at the end of the file:

```python
# Which side moved (st-5a0c): the clause after the surroundings label, by site and ring class.

SIDE_LABELS = {
    "greener": "Greener than its surroundings",
    "browner": "Browner than its surroundings",
}
SIDE_CLAUSES = {
    ("rising", "no_clear_trend"): "the site rose; its surroundings show no clear trend",
    ("falling", "no_clear_trend"): "the site fell; its surroundings show no clear trend",
    ("no_clear_trend", "rising"): "its surroundings rose; the site shows no clear trend",
    ("no_clear_trend", "falling"): "its surroundings fell; the site shows no clear trend",
    ("rising", "falling"): "the site rose and its surroundings fell",
    ("falling", "rising"): "the site fell and its surroundings rose",
    ("no_clear_trend", "no_clear_trend"): (
        "neither shows a clear trend on its own, but the difference between them does"
    ),
}
SIDE_BOTH_CLAUSES = {
    "greener": {
        ("rising", "rising"): "both rose, the site faster",
        ("falling", "falling"): "both fell, the surroundings faster",
    },
    "browner": {
        ("rising", "rising"): "both rose, the surroundings faster",
        ("falling", "falling"): "both fell, the site faster",
    },
}
SIDE_SITE_CLASSES = ("rising", "falling", "no_clear_trend", "not_tested")
SIDE_RING_CLASSES = ("rising", "falling", "no_clear_trend", None)


def test_surroundings_text_says_which_side_moved_for_every_class_pair(
    node: str, tmp_path: Path
) -> None:
    body = r"""
const SITES = ["rising", "falling", "no_clear_trend", "not_tested"];
const RINGS = ["rising", "falling", "no_clear_trend", null];
const texts = {};
for (const comparison of ["greener", "browner", "no_clear_difference", "not_compared"]) {
  for (const site of SITES) {
    for (const ring of RINGS) {
      texts[comparison + "|" + site + "|" + String(ring)] = O.surroundingsText({
        surroundings_class: comparison,
        surroundings_reason: comparison === "not_compared" ? "too_few_years" : null,
        trend_class: site,
        surroundings_ring_class: ring,
      });
    }
  }
}
out({
  texts,
  absent: O.surroundingsText({ surroundings_class: "greener", trend_class: "rising" }),
  inherited: O.surroundingsText({
    surroundings_class: "greener",
    trend_class: "rising",
    surroundings_ring_class: "toString",
  }),
});
"""
    result = run_js(node, tmp_path, body)
    texts = result["texts"]
    with_clause = 0
    for comparison, label in SIDE_LABELS.items():
        for site in SIDE_SITE_CLASSES:
            for ring in SIDE_RING_CLASSES:
                key = f"{comparison}|{site}|{'null' if ring is None else ring}"
                clause = SIDE_BOTH_CLAUSES[comparison].get((site, ring)) or SIDE_CLAUSES.get(
                    (site, ring)
                )
                assert texts[key] == (f"{label}: {clause}" if clause else label), key
                with_clause += clause is not None
    assert with_clause == 18
    for site in SIDE_SITE_CLASSES:
        for ring in SIDE_RING_CLASSES:
            suffix = f"{site}|{'null' if ring is None else ring}"
            assert texts[f"no_clear_difference|{suffix}"] == (
                "No clear difference from its surroundings"
            )
            assert texts[f"not_compared|{suffix}"] == (
                "Not compared: fewer than 4 years with both measured"
            )
    assert result["absent"] == "Greener than its surroundings"
    assert result["inherited"] == "Greener than its surroundings"
    assert not any("steady" in text for text in texts.values())


def test_side_counts_fill_from_the_features(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        LOAD
        + r"""
const doc = offsetsDocument(PAGE_IDS);
O.renderPage(doc, data);
const items = doc.elements["surroundings-sides"].children.map((li) => textOf(li).trim());
const f = (surroundings_class, trend_class, surroundings_ring_class) => ({
  properties: { surroundings_class, trend_class, surroundings_ring_class },
});
const mixed = {
  features: [
    f("browner", "no_clear_trend", "rising"),
    f("greener", "rising", "no_clear_trend"),
    f("greener", "rising", "no_clear_trend"),
    f("greener", "no_clear_trend", "falling"),
    f("greener", "not_tested", "falling"),
    f("greener", "rising", null),
    f("no_clear_difference", "rising", "rising"),
    f("not_compared", "rising", null),
    { properties: {} },
  ],
};
out({
  items,
  stub: O.sideCounts(data.offsets),
  mixed: O.sideCounts(mixed),
  empty: O.sideCounts({ features: [] }),
  missing: O.renderSideCounts({ getElementById: () => null }, []),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["items"] == [
        "Greener than its surroundings: the site rose and its surroundings fell (1 offset)",
        "Browner than its surroundings: the site fell and its surroundings rose (1 offset)",
    ]
    assert result["stub"] == [
        {"comparison": "greener", "clause": "the site rose and its surroundings fell", "count": 1},
        {"comparison": "browner", "clause": "the site fell and its surroundings rose", "count": 1},
    ]
    assert result["mixed"] == [
        {
            "comparison": "greener",
            "clause": "the site rose; its surroundings show no clear trend",
            "count": 2,
        },
        {
            "comparison": "greener",
            "clause": "its surroundings fell; the site shows no clear trend",
            "count": 1,
        },
        {
            "comparison": "browner",
            "clause": "its surroundings rose; the site shows no clear trend",
            "count": 1,
        },
    ]
    assert result["empty"] == []
    assert result["missing"] is False


def test_method_section_says_the_side_clause_gives_direction_only() -> None:
    html = site_text("offsets.html")
    paragraph = re.search(r'<p id="surroundings-sides-method">(.*?)</p>', html, re.S)
    assert paragraph is not None
    text = " ".join(paragraph.group(1).split())
    for needle in (
        "greener and browner",
        "direction of each side",
        "compared years",
        "does not show why",
    ):
        assert needle in text, needle
    by_id = {attrs["id"]: tag for tag, attrs in parse("offsets.html").tags if attrs.get("id")}
    assert by_id["surroundings-sides"] == "ul"
    order = [
        html.index('id="surroundings-counts"'),
        html.index('id="surroundings-sides-method"'),
        html.index('id="surroundings-sides"'),
        html.index("Data and coordinate systems"),
    ]
    assert order == sorted(order)
    for name in ("offsets.html", "offsets.js"):
        assert "held steady" not in site_text(name), name
```

**Step 2: Run.** `conda run -n accu-tracker pytest -q tests/test_offsets_site.py`. Expected FAIL: `test_offsets_page_has_every_element_the_script_fills` (no `surroundings-sides-method`), the updated detail test (no clause yet), `test_surroundings_text_says_which_side_moved_for_every_class_pair` (label without clause), `test_side_counts_fill_from_the_features` (node exits 1: `O.sideCounts is not a function`), `test_method_section_says_the_side_clause_gives_direction_only` (no paragraph).

**Step 3: Implement `site/offsets.js`.**

After `SURROUNDINGS_REASONS` (line 60):

```javascript
  // Which side moved (st-5a0c), for greener and browner offsets only. The site part comes from
  // the offset's own trend_class and the ring part from surroundings_ring_class, keyed
  // "site/ring" in the order of the design table. No clear trend is not evidence of no change.
  const SIDE_PAIRS = Object.freeze([
    "rising/no_clear_trend",
    "falling/no_clear_trend",
    "no_clear_trend/rising",
    "no_clear_trend/falling",
    "rising/falling",
    "falling/rising",
    "rising/rising",
    "falling/falling",
    "no_clear_trend/no_clear_trend",
  ]);
  const SIDE_CLAUSES = Object.freeze({
    "rising/no_clear_trend": "the site rose; its surroundings show no clear trend",
    "falling/no_clear_trend": "the site fell; its surroundings show no clear trend",
    "no_clear_trend/rising": "its surroundings rose; the site shows no clear trend",
    "no_clear_trend/falling": "its surroundings fell; the site shows no clear trend",
    "rising/falling": "the site rose and its surroundings fell",
    "falling/rising": "the site fell and its surroundings rose",
    "no_clear_trend/no_clear_trend":
      "neither shows a clear trend on its own, but the difference between them does",
  });
  // When both sides moved the same way, the comparison class says which moved faster.
  const SIDE_BOTH_CLAUSES = Object.freeze({
    greener: Object.freeze({
      "rising/rising": "both rose, the site faster",
      "falling/falling": "both fell, the surroundings faster",
    }),
    browner: Object.freeze({
      "rising/rising": "both rose, the surroundings faster",
      "falling/falling": "both fell, the site faster",
    }),
  });
```

Replace `surroundingsText` (lines 228-234) with:

```javascript
  function ownEntry(table, key) {
    return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : null;
  }

  // The clause for a greener or browner offset, or null: a site class of not_tested, a missing
  // ring class, or any other comparison class gives no clause.
  function sideClause(row) {
    const both = ownEntry(SIDE_BOTH_CLAUSES, row.surroundings_class);
    if (!both) {
      return null;
    }
    const pair = row.trend_class + "/" + row.surroundings_ring_class;
    return ownEntry(both, pair) || ownEntry(SIDE_CLAUSES, pair);
  }

  function surroundingsText(row) {
    const label = SURROUNDINGS_LABELS[row.surroundings_class];
    if (label) {
      const clause = sideClause(row);
      return clause ? label + ": " + clause : label;
    }
    return SURROUNDINGS_REASONS[row.surroundings_reason] || SURROUNDINGS_REASONS.no_ring;
  }
```

After `surroundingsCounts`:

```javascript
  // Offsets per clause, greener first then browner, each in SIDE_PAIRS order; only clauses
  // with at least one offset. Offsets with no clause are counted only in surroundingsCounts.
  function sideCounts(collection) {
    const tally = new Map();
    for (const feature of collection.features) {
      const row = feature.properties || {};
      if (sideClause(row)) {
        const key = row.surroundings_class + "|" + row.trend_class + "/" + row.surroundings_ring_class;
        tally.set(key, (tally.get(key) || 0) + 1);
      }
    }
    const items = [];
    for (const comparison of ["greener", "browner"]) {
      for (const pair of SIDE_PAIRS) {
        const count = tally.get(comparison + "|" + pair) || 0;
        if (count > 0) {
          const [site, ring] = pair.split("/");
          const clause = sideClause({
            surroundings_class: comparison,
            trend_class: site,
            surroundings_ring_class: ring,
          });
          items.push({ comparison, clause, count });
        }
      }
    }
    return items;
  }
```

After `renderSurroundingsCounts`:

```javascript
  function renderSideCounts(doc, items) {
    const list = doc.getElementById("surroundings-sides");
    if (!list) {
      return false;
    }
    const lis = (items || []).map((item) => {
      const li = doc.createElement("li");
      li.textContent =
        SURROUNDINGS_LABELS[item.comparison] + ": " + item.clause + " (" + offsetCount(item.count) + ")";
      return li;
    });
    list.replaceChildren(...lis);
    return true;
  }
```

In `renderPage`, after `renderSurroundingsCounts(doc, surroundingsCounts(data.offsets));`:

```javascript
    renderSideCounts(doc, sideCounts(data.offsets));
```

In the returned API object, after `surroundingsText,` add `SIDE_PAIRS, SIDE_CLAUSES, SIDE_BOTH_CLAUSES, sideClause,` and after `renderSurroundingsCounts,` add `sideCounts, renderSideCounts,` (one name per line, as the object is written).

**Step 4: Implement `site/offsets.html`.** After `        <ul id="surroundings-counts"></ul>` insert:

```html
        <p id="surroundings-sides-method">For greener and browner offsets, the detail panel adds a clause that gives the direction of each side, the site and its ring, over the compared years; it does not show why a change happened.</p>
        <ul id="surroundings-sides"></ul>
```

**Step 5: `site/README.md`.** Append to the end of the "Chart:" paragraph (line 60), after "filled from the features file.":

```
For a greener or browner offset the detail panel's surroundings line adds which side moved, built by `sideClause` in `offsets.js` from the offset's own `trend_class` and the exported `surroundings_ring_class` (for example "Greener than its surroundings: the site rose and its surroundings fell"); a site class of not tested or a missing ring class gives the label alone, and no clear difference or not compared gives no clause. The Method section then says the clause gives the direction of each side over the compared years, not why a change happened, and lists the offsets per clause (`#surroundings-sides-method`, `#surroundings-sides`).
```

**Step 6: Run.** `conda run -n accu-tracker pytest -q tests/test_offsets_site.py tests/test_offsets_docs.py::test_site_readme_documents_the_offsets_page`. Expected PASS (node tests passed, not skipped).

---

### Task 4: V4 notebook writes `v4-sides.csv`

Depends on T1. Runs in batch 2 beside T2 (no shared files).

**Files:**
- Modify: `notebooks/make_notebooks.py` (`V4_INTRO` at line 1039, `V4_OVERVIEW` at about line 1061, new `V4_SIDES_MD` and `V4_SIDES` after `V4_CORRELATION`, `v4_surroundings()` at line 1314)
- Generate: `notebooks/06-v4-surroundings.ipynb`
- Modify: `tests/test_notebook_v4_surroundings.py`

**Step 1: Failing tests.** In `tests/test_notebook_v4_surroundings.py`, after `MIN_OBSERVATIONS = 3` add:

```python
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
```

and at the end of the file:

```python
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
```

**Step 2: Run.** `conda run -n accu-tracker pytest -q tests/test_notebook_v4_surroundings.py`. Expected FAIL: `FileNotFoundError` for `v4-sides.csv`, and the markdown needle `st-5a0c` missing.

**Step 3: Implement.** In `notebooks/make_notebooks.py`:

Append to `V4_INTRO` (a new paragraph after the "Two rules leave a ring out" paragraph, before the closing `"""`):

```
The follow-up st-5a0c (design `docs/plans/2026-12-05-v4-sides-design.md`) also classes the
ring's own NDVI trend over the compared years with the same rule (`ring_trend_class`), so for a
greener or browner offset the notebook says which side moved.
```

Append to `V4_OVERVIEW` (after item 3):

```
4. Count the current offsets by comparison class, site trend class and ring trend class and
   write `v4-sides.csv`. For a greener or browner offset this says which side moved.
```

After `V4_CORRELATION`:

```python
V4_SIDES_MD = """### Which side moved

The offsets are counted by comparison class, by the site's own trend class
(`site_trend_class`, from `marts.fct_offset_vegetation_summary`) and by the ring's own trend
class over the compared years (`ring_trend_class`, from `marts.fct_offset_surroundings`: the same
Mann-Kendall test at alpha 0.10 on at least 4 years, with the Theil-Sen slope for the direction).
For a greener or browner offset this says which side moved. It gives the direction of each side
only, not why a change happened, and a `no_clear_trend` class is not evidence of no change.
`ring_trend_class` is empty for offsets that were not compared. Counts are numbers of offsets;
the trends come from NDVI (unitless) read on the EPSG:3577 grid, and the polygons are stored in
EPSG:7844.
"""

V4_SIDES = """sides = con.execute(
    \"\"\"
    select
        s.comparison_class,
        v.trend_class as site_trend_class,
        s.ring_trend_class,
        count(*) as offsets
    from marts.fct_offset_surroundings s
    left join marts.fct_offset_vegetation_summary v using (offset_id)
    group by 1, 2, 3
    order by 1, 2, 3 nulls last
    \"\"\"
).df()
sides.to_csv(outputs / "v4-sides.csv", index=False)
print(sides.to_string(index=False))"""
```

In `v4_surroundings()`, insert before `new_markdown_cell(V4_SOURCES),`:

```python
            new_markdown_cell(V4_SIDES_MD),
            new_code_cell(V4_SIDES),
```

Generate: `conda run -n accu-tracker python notebooks/make_notebooks.py`. Only `notebooks/06-v4-surroundings.ipynb` should change (`git status --short notebooks`); the others are regenerated byte-identical.

**Step 4: Run.** `conda run -n accu-tracker pytest -q tests/test_notebook_v4_surroundings.py tests/test_notebooks.py`. Expected PASS. Then `conda run -n accu-tracker ruff check notebooks tests` and `conda run -n accu-tracker ruff format --check notebooks tests`: clean (the new code cell is format-clean as written).

---

### Task 5: Records

Depends on T1 to T4 for content only (no shared files with T3). Runs in batch 3.

**Files:**
- Modify: `docs/research/framework-findings.md` (new row after the st-4069 row at line 144, the last row of the table)
- Modify: `README.md` (ring paragraph at lines 183-190; offsets file contract at lines 290-293)
- Modify: `tests/test_offsets_docs.py`

**Step 1: Failing tests.** Append to `tests/test_offsets_docs.py`:

```python
def test_findings_has_one_st_5a0c_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-5a0c |")
    ]
    assert len(rows) == 1
    assert len(rows[0].split(" | ")) == 7
    for name in ("mann_kendall_p_values", "ring_trend_class", "v4-sides.csv"):
        assert name in rows[0], name
    assert EM_DASH not in rows[0]


def test_readme_names_the_ring_trend_and_the_side_clause() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "ring_trend_class",
        "ring_slope_per_year",
        "ring_mk_p_value",
        "surroundings_ring_class",
        "which side moved",
    ):
        assert name in text, name
    assert "The four `surroundings_*` properties" not in text
```

**Step 2: Run.** `conda run -n accu-tracker pytest -q tests/test_offsets_docs.py`. Expected FAIL: both new tests.

**Step 3: Findings row.** Insert directly after the `| st-4069 |` row (line 144), with exactly seven cells and no ` | ` inside a cell:

```
| st-5a0c | The geospatial-framework module skeleton (setup and data download first, outputs to `outputs/`) | `notebooks/06-v4-surroundings.ipynb` gained a "Which side moved" cell that writes `v4-sides.csv` inside the existing Procedure section, with no change to the skeleton. The project's Mann-Kendall macro (`mann_kendall_p_values`) was called a second time in `fct_offset_surroundings`, on the ring's own NDVI over the compared years, and `offset_trend_class` classes it as `ring_trend_class`; DuckDB accepts the macro's WITH block inside two sibling CTEs, so the second call needed no macro change. No framework code or skill was used | note | missing or unclear practice | Extend the control-difference note proposed under st-4069: when a site-minus-reference trend is reported, also report each side's own trend in direction words, because a difference can come from the reference moving (offset 117's ring fell from about 0.53 to 0.29 after 2020) | `dbt/models/marts/fct_offset_surroundings.sql`, `site/offsets.js`, `notebooks/make_notebooks.py` |
```

**Step 4: README.** In the ring paragraph, replace

```
series (`ring_ndvi_median`), and the offsets page shows them. The ring results are not refreshed by the
```

with

```
series (`ring_ndvi_median`), and the offsets page shows them. `marts.fct_offset_surroundings` also
classes the ring's own trend over the compared years with the site trend rule (`ring_trend_class`,
`ring_slope_per_year` and `ring_mk_p_value`, null when the offset is not compared; st-5a0c); the
export carries the class as `surroundings_ring_class`, and for greener and browner offsets the page
adds a clause saying which side moved, which gives the direction of each side, not the cause. The
ring results are not refreshed by the
```

In the offsets file contract, replace

```
`is_small_site`, `surroundings_class`, `surroundings_reason`, `surroundings_slope` and
`surroundings_p`. The four `surroundings_*` properties come from `marts.fct_offset_surroundings`
(site minus ring NDVI gap); they are null or `not_compared` when no ring is loaded. The
```

with

```
`is_small_site`, `surroundings_class`, `surroundings_reason`, `surroundings_slope`,
`surroundings_p` and `surroundings_ring_class`. The five `surroundings_*` properties come from
`marts.fct_offset_surroundings` (site minus ring NDVI gap, and the ring's own trend class); they
are null or `not_compared` when no ring is loaded. The
```

**Step 5: Run.** `conda run -n accu-tracker pytest -q tests/test_offsets_docs.py`. Expected PASS, including `test_no_new_em_dashes` for README.md and the findings file.

---

### Final verification

After all tasks, run the gate in this order, one command per line, so a failure names its step:

```
conda activate accu-tracker
ruff check src tests notebooks
ruff format --check src tests notebooks
mypy src
pytest -q
```

All four must pass (the full suite takes about 24 minutes). Also check `git status --short`: the changed files are exactly those named in the tasks, plus the design file `docs/plans/2026-12-05-v4-sides-design.md` and this plan, and `notebooks/` shows only `06-v4-surroundings.ipynb` changed.

## Implementation Notes

- 2026-12-05T06:47:53.219Z: 2026-12-05: plan docs/plans/2026-12-05-v4-sides.md (in the worktree, with the design doc). Batches: 1 = T1 model, schema, singular test, fixtures, mart tests; 2 = T2 export field, T4 notebook v4-sides.csv; 3 = T3 page clause and method counts, T5 records. Fixture: 900011 ring falls (greener, site rising, ring falling); 900010 becomes too_few_years; 900008 is the no_ring case. All 18 page clause combinations are covered by stub rows in tests/test_offsets_site.py. The export manifest has no field list, so the AC's manifest update is the README's offsets-file description. Build waits for Jarrod's go.
- 2026-12-06T03:12:54.189Z: 2026-12-06: Jarrod said go. build-flow launched in .worktrees/st-5a0c (run wf_1efff968-b17), batches [T1], [T2, T4], [T3, T5] from docs/plans/2026-12-05-v4-sides.md.

## Questions
