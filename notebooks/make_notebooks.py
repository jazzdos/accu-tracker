"""Generate the stage-1 notebooks with nbformat so their structure is reproducible.

Run from the repo root: ``python notebooks/make_notebooks.py``. Cell ids are fixed so
the output is byte-identical between runs; notebooks are committed without outputs.
"""

from __future__ import annotations

import sys
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

HERE = Path(__file__).resolve().parent

ATTRIBUTION = (
    "Based on Clean Energy Regulator material licensed under a "
    "Creative Commons Attribution 4.0 licence."
)

SOURCES = f"""## Sources

- Clean Energy Regulator, ACCU Scheme project register (CSV), CC BY 4.0. {ATTRIBUTION}
- data.gov.au, ACCU Scheme project areas (`accu_projectareas.zip`), CC BY 4.0, published by the
  Clean Energy Regulator.
- Digital Earth Australia, Sentinel-2 ARD collections `ga_s2am_ard_3`, `ga_s2bm_ard_3` and
  `ga_s2cm_ard_3`, CC BY 4.0, read by `accu-tracker s2 run`.
- Rows in this repo's `data/SOURCES.md` carry the URL, fetch date, checksum and CRS of each file.
"""

SETUP_MD = """## Setup and data download

Nothing in this notebook downloads. Build the warehouse first; with the raw snapshots on disk
every step below is local:

```
accu-tracker curate boundaries
accu-tracker load
accu-tracker dbt snapshot-all
accu-tracker dbt build
```

CRS record: polygons are stored as published in EPSG:7844 (GDA2020 geographic, degrees);
areas and maps use EPSG:3577 (GDA94 Australian Albers, metres), the project-fixed pair in
`AGENTS.md`.
"""

# Each notebook imports only what it uses, so ruff (which lints .ipynb) stays clean.
EXPLORE_SETUP = """import duckdb
import geopandas as gpd
import matplotlib.pyplot as plt

from accu_tracker.config import Paths

paths = Paths.from_env()
con = duckdb.connect(str(paths.duckdb), read_only=True)
print(paths.duckdb)"""

REPORT_SETUP = """import duckdb
import matplotlib.pyplot as plt

from accu_tracker.config import Paths

paths = Paths.from_env()
con = duckdb.connect(str(paths.duckdb), read_only=True)
print(paths.duckdb)"""

EXPLORE_INTRO = """# ACCU tracker: explore the warehouse

## Introduction

The Clean Energy Regulator republishes the whole ACCU Scheme project register every month.
`accu-tracker` keeps each snapshot, replays them into a type-2 history (`marts.dim_project`),
joins the published project areas and measures area on an equal-area grid. This notebook reads
that warehouse read-only.
"""

EXPLORE_OVERVIEW = """## Overview of the task

1. Count projects and measured area by method family.
2. List the register changes the history captured between snapshots.
3. Chart units issued per financial year.
4. Map the project areas on the EPSG:3577 grid.
"""

FAMILY_SQL = '''con.sql("""
select method_family, count(*) as projects, round(sum(area_ha_3577)) as area_ha_3577
from marts.fct_project_area
group by 1
order by 2 desc
""").df()'''

CHANGES_SQL = '''con.sql("""
select project_id, valid_from, valid_to, is_revoked, proponent
from marts.dim_project
where project_id in (select project_id from marts.dim_project group by 1 having count(*) > 1)
order by project_id, valid_from
""").df()'''

# Palette: dataviz categorical slots 1 and 2 (#2a78d6, #eb6834), validated on the light surface.
ISSUANCE_CHART = '''issuance = (
    con.sql("""
    select fy_start_year, unit_type, sum(units_issued) as units
    from marts.fct_issuance
    group by 1, 2
    order by 1, 2
    """)
    .df()
    .pivot(index="fy_start_year", columns="unit_type", values="units")
    .fillna(0)
)
fig, ax = plt.subplots(figsize=(8, 4))
issuance.plot.bar(
    ax=ax,
    stacked=True,
    width=0.7,
    color={"KACCU": "#2a78d6", "NKACCU": "#eb6834"},
    edgecolor="white",
    linewidth=1,
)
ax.set_xlabel("Financial year starting (1 July)")
ax.set_ylabel("Units issued (ACCUs)")
ax.set_title("ACCUs issued per financial year, projects in this warehouse")
ax.spines[["top", "right"]].set_visible(False)
ax.grid(axis="y", color="#e1e0d9", linewidth=0.6)
ax.set_axisbelow(True)
ax.legend(title="Unit type", frameon=False)
plt.tight_layout()'''

# Sequential magnitude: one hue (Blues), light to dark.
AREA_MAP = """row = con.sql("select max(boundary_as_of) from marts.fct_project_area").fetchone()
as_of = row[0]
areas = gpd.read_parquet(paths.boundaries_parquet(as_of.isoformat()))
assert areas.crs.to_epsg() == 7844, areas.crs  # source CRS as published
albers = areas.to_crs(epsg=3577)  # operation CRS: metres, equal-area
fig, ax = plt.subplots(figsize=(7, 7))
albers.plot(
    ax=ax,
    column="area_ha_3577",
    cmap="Blues",
    legend=True,
    legend_kwds={"label": "Area (ha, measured in EPSG:3577)"},
    edgecolor="#52514e",
    linewidth=0.2,
)
ax.set_title("ACCU project areas, EPSG:3577 (metres)")
ax.set_axis_off()
plt.tight_layout()"""

REPORT_INTRO = """# ACCU tracker: vegetation trend report

## Introduction

For the Western Australian plantings and plantation projects, `accu-tracker s2 run` computes an
annual NDVI median inside each project area from Digital Earth Australia Sentinel-2 ARD on the
EPSG:3577 grid at 10 m (August to October window), and dbt summarises it with a Theil-Sen slope
over the years at or after registration. Polygons stay in EPSG:7844 and are projected onto the
raster grid, never the raster onto the polygons.
"""

REPORT_OVERVIEW = """## Overview of the task

1. Read the per-project trend summary and its coverage flags.
2. Chart the slope per project, coloured by method family.
3. Plot the annual NDVI series behind the slopes.

The tables are empty until `accu-tracker s2 estimate` has been read and `s2 run --yes` has been
allowed (downloads; see the metered-connection rule in `AGENTS.md`).
"""

SUMMARY_SQL = '''summary = con.sql("""
select s.project_id, a.method_family, s.registration_year, s.pre_years, s.post_years,
       s.ndvi_pre_mean, s.ndvi_post_mean, s.ndvi_slope_per_year, s.has_trend_coverage
from marts.fct_vegetation_summary s
left join marts.fct_project_area a using (project_id)
order by s.ndvi_slope_per_year desc nulls last
""").df()
summary'''

# Palette: dataviz categorical slots 1 to 3 (#2a78d6, #eb6834, #1baf7a), validated on the
# light surface. Project ids label each bar, which covers the aqua contrast warning.
SLOPE_CHART = """has_slope = summary["has_trend_coverage"] & summary["ndvi_slope_per_year"].notna()
covered = summary[has_slope]
if covered.empty:
    print("No trend rows yet: run `accu-tracker s2 estimate`, then `s2 run --yes` if approved.")
else:
    colours = {
        "environmental plantings": "#2a78d6",
        "plantation forestry": "#eb6834",
        "other vegetation": "#1baf7a",
    }
    fig, ax = plt.subplots(figsize=(8, 0.35 * len(covered) + 1.5))
    for family, group in covered.groupby("method_family"):
        ax.barh(
            group["project_id"],
            group["ndvi_slope_per_year"],
            color=colours.get(family, "#898781"),
            edgecolor="white",
            linewidth=1,
            label=family,
        )
    ax.axvline(0, color="#c3c2b7", linewidth=0.8)
    ax.invert_yaxis()
    ax.set_xlabel("Theil-Sen slope of annual NDVI median (NDVI units per year), post-registration")
    ax.set_title("Vegetation trend inside project areas (EPSG:3577, 10 m, Aug to Oct)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(title="Method family", frameon=False)
    plt.tight_layout()"""

SERIES_CHART = '''series = con.sql("""
select project_id, year, ndvi_median
from marts.fct_vegetation_trend
where observation_count >= 3 and ndvi_median is not null
order by project_id, year
""").df()
if series.empty:
    print("No annual NDVI rows yet.")
else:
    fig, ax = plt.subplots(figsize=(8, 4))
    for project_id, group in series.groupby("project_id"):
        ax.plot(group["year"], group["ndvi_median"], marker="o", linewidth=1, label=project_id)
    ax.set_xlabel("Year (Aug to Oct window)")
    ax.set_ylabel("Annual NDVI median inside the project area (unitless)")
    ax.set_title("Annual NDVI medians, years with at least 3 clear observations")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e1e0d9", linewidth=0.6)
    if series["project_id"].nunique() <= 12:
        ax.legend(frameon=False, fontsize=8, ncol=2)
    plt.tight_layout()'''

V5_INTRO = """# WA offsets: trend class accuracy (V5)

## Introduction

V5 of design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6 estimates how often the
trend class of a WA offset site agrees with what imagery shows.

The class rule is Mann-Kendall two-sided p below 0.10 with at least 4 fitted years. A site
that passes is `rising` or `falling` by the sign of its Theil-Sen slope; every other site is
`no_clear_trend`. The population is the tested sites only (`rising`, `falling` and
`no_clear_trend`); `not_tested` sites have no class to check.

The method is the `geospatial:accuracy-and-area` skill: the Olofsson et al. (2014) stratified
estimators, with the strata equal to the trend classes and the strata weights taken from the
class counts, computed with `geoframe.accuracy.olofsson`. The estimate is per site, not per
hectare.
"""

V5_OVERVIEW = """## Overview of the task

1. Draw a seeded stratified random sample of min(25, class count) sites per tested class. Write
   the sample GeoPackage without the class, and the class key beside it.
2. The project owner labels the sample in QGIS against imagery, blind to the class.
3. Estimate overall and per-class accuracy with standard errors and 95% intervals. The analysis
   writes `v5-units.csv`, `v5-error-matrix.csv` (sample counts), `v5-error-matrix-proportions.csv`
   (estimated site proportions) and `v5-accuracy.csv` to the outputs folder.

The design's 25 sites per class is below the skill's 50 per stratum, so the intervals are wide.
"""

V5_SETUP_MD = """## Setup and data download

Nothing in this notebook downloads. Build the warehouse first; with the raw snapshots on disk
every step below is local:

```
accu-tracker curate offsets
accu-tracker load
accu-tracker dbt snapshot-offsets
accu-tracker dbt build
```

CRS record: polygons are stored and written in EPSG:7844 (GDA2020 geographic, degrees). This
notebook computes no area. Any area, such as `computed_area_ha` in `marts.fct_offset_area`, is
measured in EPSG:3577 (GDA94 Australian Albers, metres).

Outputs go to `outputs/` at the repo root, or to the folder in the environment variable
`ACCU_TRACKER_OUTPUTS`. They stay local: the offsets register is CC BY-NC 4.0, and `outputs/`
and `*.gpkg` are gitignored. Never publish them.
"""

V5_SETUP = """import json
import os
from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely
from geoframe.accuracy import confidence_interval, error_matrix, olofsson
from geoframe.crs import expect_epsg

from accu_tracker.config import Paths
from accu_tracker.offsets_gpkg import TREND_ALPHA, TREND_MIN_YEARS

paths = Paths.from_env()
here = Path.cwd().resolve()
repo = next((p for p in (here, *here.parents) if (p / "pyproject.toml").is_file()), here)
outputs = Path(os.environ.get("ACCU_TRACKER_OUTPUTS", repo / "outputs"))
outputs.mkdir(parents=True, exist_ok=True)
SAMPLE_GPKG = outputs / "v5-sample.gpkg"
SAMPLE_KEY = outputs / "v5-sample-key.json"
SEED = 20261119
PER_CLASS = 25
CLASSES = ("rising", "falling", "no_clear_trend")
SOURCE_EPSG = 7844
print(paths.duckdb)
print(outputs)"""

V5_DRAW_MD = """## Procedure

### Draw the sample

The sample is stratified random by trend class: min(25, class count) sites per class, drawn
without replacement. One seeded generator runs in class order over the sites sorted by
`offset_id`, so the draw does not depend on row order. The seed is recorded in the key.

The GeoPackage holds only `offset_id`, `decision_year` and the empty `label`, `confidence` and
`note` fields, in `offset_id` order, so it does not reveal the class. The class key
`v5-sample-key.json` holds each sampled site's class and the class counts. Do not open it
before labelling is done.

A rerun keeps an existing sample. Delete both files to draw a new one.
"""

V5_DRAW_FUNCTION = """def draw_sample(population, per_class, seed):
    def id_order(frame):
        key = pd.DataFrame(
            {
                "number": pd.to_numeric(frame["offset_id"], errors="coerce"),
                "text": frame["offset_id"].astype(str),
            },
            index=frame.index,
        )
        return key.sort_values(["number", "text"]).index

    ordered = population.loc[id_order(population)].reset_index(drop=True)
    rng = np.random.default_rng(seed)
    chosen = []
    for trend_class in CLASSES:
        stratum = ordered[ordered["trend_class"] == trend_class]
        size = min(per_class, len(stratum))
        chosen.append(stratum.iloc[rng.choice(len(stratum), size=size, replace=False)])
    sample = pd.concat(chosen)
    return sample.loc[id_order(sample)].reset_index(drop=True)"""

V5_DRAW_RUN = """FIELDS = ["offset_id", "decision_year", "label", "confidence", "note"]
TMP_GPKG = outputs / ".v5-sample.tmp.gpkg"
TMP_KEY = outputs / ".v5-sample-key.tmp.json"

if SAMPLE_GPKG.exists() and SAMPLE_KEY.exists():
    print("Existing sample kept:", SAMPLE_GPKG, SAMPLE_KEY)
elif SAMPLE_GPKG.exists() or SAMPLE_KEY.exists():
    raise FileExistsError(
        f"Only one of {SAMPLE_GPKG} and {SAMPLE_KEY} exists. "
        "Delete the other file, or restore it, before rerunning."
    )
else:
    geometry_files = sorted((paths.offsets_curated / "geometry").glob("*.parquet"))
    if not geometry_files:
        raise FileNotFoundError(
            "No curated offsets geometry. Run accu-tracker curate offsets, load, "
            "dbt snapshot-offsets and dbt build first."
        )
    geometry_path = geometry_files[-1]
    as_of = geometry_path.stem
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        warehouse_as_of = con.sql("select max(as_of) from marts.fct_offset_area").fetchone()[0]
        if str(warehouse_as_of) != as_of:
            raise ValueError(
                f"Warehouse snapshot {warehouse_as_of} differs from geometry snapshot {as_of}"
            )
        population = con.sql(
            "select offset_id, decision_year, trend_class "
            "from marts.fct_offset_vegetation_summary "
            "where trend_class in ('rising', 'falling', 'no_clear_trend')"
        ).df()
    finally:
        con.close()
    class_counts = {c: int((population.trend_class == c).sum()) for c in CLASSES}
    sample = draw_sample(population, PER_CLASS, SEED)

    geometry = gpd.read_parquet(geometry_path, columns=["offset_id", "geometry"])
    expect_epsg(geometry.crs, SOURCE_EPSG)
    merged = sample.merge(geometry, on="offset_id", how="left", validate="one_to_one")
    if merged["geometry"].isna().any():
        raise ValueError("A sampled site has no geometry")
    shapes = [
        shapely.MultiPolygon([g]) if g.geom_type == "Polygon" else g for g in merged["geometry"]
    ]
    n = len(merged)
    frame = gpd.GeoDataFrame(
        {
            "offset_id": merged["offset_id"].astype(str),
            "decision_year": merged["decision_year"].astype("Int64"),
            "label": pd.Series([None] * n, dtype="string"),
            "confidence": pd.Series([None] * n, dtype="string"),
            "note": pd.Series([None] * n, dtype="string"),
        },
        geometry=shapes,
        crs=f"EPSG:{SOURCE_EPSG}",
    )
    key = {
        "as_of": as_of,
        "seed": SEED,
        "per_class": PER_CLASS,
        "classes": list(CLASSES),
        "class_counts": class_counts,
        "sample_counts": {c: int((sample.trend_class == c).sum()) for c in CLASSES},
        "trend_rule": (
            f"Mann-Kendall two-sided p below {TREND_ALPHA:.2f} with at least "
            f"{TREND_MIN_YEARS} fitted years; marts.fct_offset_vegetation_summary"
        ),
        "source_crs": f"EPSG:{SOURCE_EPSG}",
        "units": dict(zip(sample["offset_id"], sample["trend_class"], strict=True)),
    }
    try:
        frame.to_file(TMP_GPKG, layer="sample", driver="GPKG", engine="pyogrio")
        TMP_KEY.write_text(json.dumps(key, indent=2) + "\\n")
        os.replace(TMP_GPKG, SAMPLE_GPKG)
        os.replace(TMP_KEY, SAMPLE_KEY)
    finally:
        TMP_GPKG.unlink(missing_ok=True)
        TMP_KEY.unlink(missing_ok=True)

    info = pyogrio.read_info(SAMPLE_GPKG, layer="sample")
    assert list(info["fields"]) == FIELDS, info["fields"]
    assert info["features"] == n, info["features"]
    assert info["crs"] == f"EPSG:{SOURCE_EPSG}", info["crs"]
    print(pd.DataFrame({"class_count": key["class_counts"], "sample_count": key["sample_counts"]}))
    print(SAMPLE_GPKG)
    print(SAMPLE_KEY)"""

V5_LABEL_MD = """### Labelling protocol

- Unit: the whole offset polygon in `v5-sample.gpkg`, layer `sample`.
- Window: compare August to October imagery from the decision year (2017 when `decision_year`
  is blank) to 2026, the NDVI trend window.
- Reference: imagery finer than Sentinel-2's 10 m with dates in that window, where available.
  Write the imagery used in `note`.
- `label`: `rising` when vegetation cover visibly increased, `falling` when it visibly
  decreased (clearing, fire, dieback), `no_clear_trend` when no change can be seen. Case and
  spaces are normalised, so `No clear trend` is accepted.
- `confidence`: `high`, `medium` or `low`.
- Blind: do not open `v5-sample-key.json`, the offsets page or the offsets GeoPackage's trend
  fields until every unit has a label.
- Save the layer edits in QGIS to the same file, then rerun the notebook.

The labeller is the project owner.
"""

V5_ESTIMATE_MD = """### Estimate accuracy

This section follows the `geospatial:accuracy-and-area` skill: the Olofsson et al. (2014)
estimators through `geoframe.accuracy.olofsson`, with the strata equal to the trend classes and
the weights W_h = N_h / N taken from the key's class counts (tested sites at the sample's
`as_of`).

- User's accuracy is the share of sites of a class whose label agrees with the class.
- Overall, user's and producer's accuracy are reported with standard errors and 95% normal
  intervals, which are not clipped to 0 to 1.
- The implementation is checked against Olofsson Table 8 first.
- A class sampled in full, as `falling` was at 2026-11-15 (20 sites), still gets an Olofsson
  variance because the estimator has no finite population correction, so its interval is
  conservative.
- The section reads only the labelled GeoPackage and the key, never the warehouse, so a later
  monthly run cannot change the evaluation.
- It writes `v5-units.csv`, `v5-error-matrix.csv` (sample counts, map class by reference class),
  `v5-error-matrix-proportions.csv` (the error matrix in estimated site proportions, the skill's
  step 6, with the sampling unit a site so the proportions are site shares, not areas) and
  `v5-accuracy.csv` to the outputs folder, and skips until the sample is labelled.
"""

V5_TABLE8 = """T8 = ("deforestation", "forest gain", "stable forest", "stable non-forest")
table8_counts = {
    "deforestation": dict(zip(T8, (66, 0, 5, 4), strict=True)),
    "forest gain": dict(zip(T8, (0, 55, 8, 12), strict=True)),
    "stable forest": dict(zip(T8, (1, 0, 153, 11), strict=True)),
    "stable non-forest": dict(zip(T8, (2, 1, 9, 313), strict=True)),
}
table8_areas = dict(zip(T8, (18000, 13500, 288000, 580500), strict=True))
table8 = olofsson(table8_counts, table8_areas, classes=T8)
assert round(table8.overall, 4) == 0.9465, table8.overall
assert round(table8.overall_se, 4) == 0.0094, table8.overall_se
print(f"Olofsson Table 8: overall {table8.overall:.4f}, SE {table8.overall_se:.4f}")"""

V5_READ_LABELS = r"""labelled = gpd.read_file(SAMPLE_GPKG, layer="sample", engine="pyogrio")
expect_epsg(labelled.crs, SOURCE_EPSG)
key = json.loads(SAMPLE_KEY.read_text())

ids = list(labelled["offset_id"])
if len(set(ids)) != len(ids) or set(ids) != set(key["units"]):
    missing = sorted(set(key["units"]) - set(ids))
    extra = sorted(set(ids) - set(key["units"]))
    raise ValueError(f"v5-sample.gpkg and the key differ: missing {missing}, extra {extra}")

reference = (
    labelled["label"]
    .fillna("")
    .astype(str)
    .str.strip()
    .str.lower()
    .str.replace(r"[\s-]+", "_", regex=True)
)
empty = reference == ""
estimate = None
if empty.all():
    print(
        "No labels yet in v5-sample.gpkg: label the sample in QGIS by the protocol above, "
        "save, and rerun."
    )
    labels_ready = False
elif empty.any():
    raise ValueError(f"unlabelled offset_ids: {sorted(labelled.loc[empty, 'offset_id'])}")
else:
    unknown = ~reference.isin(CLASSES)
    if unknown.any():
        found = zip(labelled.loc[unknown, "offset_id"], reference[unknown], strict=True)
        bad = [f"{i}: {v!r}" for i, v in found]
        raise ValueError(f"labels not in {list(CLASSES)}: {bad}")
    labels_ready = True"""

V5_ESTIMATE = """if labels_ready:
    map_labels = [key["units"][i] for i in labelled.offset_id]
    matrix = error_matrix(map_labels=map_labels, reference_labels=list(reference), classes=CLASSES)
    class_counts = {c: key["class_counts"][c] for c in CLASSES}
    estimate = olofsson(matrix, class_counts, classes=CLASSES)

    units = pd.DataFrame(
        {
            "offset_id": labelled["offset_id"],
            "map_class": map_labels,
            "reference_class": reference,
            "confidence": labelled["confidence"],
            "note": labelled["note"],
        }
    )
    units.to_csv(outputs / "v5-units.csv", index=False)
    matrix_table = pd.DataFrame.from_dict(matrix, orient="index")
    matrix_table.index.name = "map_class"
    matrix_table.columns.name = "reference_class"
    matrix_table.to_csv(outputs / "v5-error-matrix.csv")
    proportions_table = pd.DataFrame.from_dict(estimate.proportions, orient="index")
    proportions_table.index.name = "map_class"
    proportions_table.columns.name = "reference_class"
    proportions_table.to_csv(outputs / "v5-error-matrix-proportions.csv")

    rows = [("overall", "all", estimate.overall, estimate.overall_se)]
    for measure, values, errors in (
        ("users", estimate.users, estimate.users_se),
        ("producers", estimate.producers, estimate.producers_se),
        ("site_count", estimate.area, estimate.area_se),
    ):
        rows += [(measure, c, values[c], errors[c]) for c in CLASSES]
    table = []
    for measure, name, value, se in rows:
        low, high = confidence_interval(value, se, 0.95)
        table.append((estimate.method, measure, name, value, se, low, high))
    accuracy = pd.DataFrame(
        table,
        columns=["estimator", "measure", "class", "estimate", "se", "low_95", "high_95"],
    )
    accuracy.to_csv(outputs / "v5-accuracy.csv", index=False)
    print(accuracy.to_string(index=False))
    print(units.loc[units["confidence"] == "low"].groupby("map_class").size().to_string())"""

V5_SOURCES = """## Sources

- WA Offsets Register (DWER-078), Department of Water and Environmental Regulation, CC BY-NC 4.0
  (Creative Commons Attribution-NonCommercial 4.0).
- Digital Earth Australia, Sentinel-2 ARD collections `ga_s2am_ard_3`, `ga_s2bm_ard_3` and
  `ga_s2cm_ard_3`, licensed under Creative Commons Attribution 4.0 (CC BY 4.0), behind the NDVI
  trend classes.
- Olofsson, P., Foody, G. M., Herold, M., Stehman, S. V., Woodcock, C. E. and Wulder, M. A.
  (2014), Good practices for estimating area and assessing accuracy of land change, Remote
  Sensing of Environment 148, 42-57, https://doi.org/10.1016/j.rse.2014.02.015 (cited only).
- Rows in this repo's `data/SOURCES.md` carry the URL, licence, fetch date, checksum and CRS of
  each file.
"""


def _notebook(cells: list[nbformat.NotebookNode]) -> nbformat.NotebookNode:
    for index, cell in enumerate(cells):
        cell["id"] = f"cell-{index:02d}"
    nb = new_notebook(cells=cells)
    nb.metadata["kernelspec"] = {
        "name": "python3",
        "display_name": "Python 3",
        "language": "python",
    }
    nb.metadata["language_info"] = {"name": "python"}
    return nb


def explore() -> nbformat.NotebookNode:
    return _notebook(
        [
            new_markdown_cell(EXPLORE_INTRO),
            new_markdown_cell(EXPLORE_OVERVIEW),
            new_markdown_cell(SETUP_MD),
            new_code_cell(EXPLORE_SETUP),
            new_markdown_cell("## Procedure\n\n### Projects and measured area by method family"),
            new_code_cell(FAMILY_SQL),
            new_markdown_cell(
                "### Changes between register snapshots\n\nOne row per tracked change; "
                "`valid_to` is null for the current state."
            ),
            new_code_cell(CHANGES_SQL),
            new_markdown_cell("### Units issued by financial year"),
            new_code_cell(ISSUANCE_CHART),
            new_markdown_cell(
                "### Project areas on the EPSG:3577 grid\n\nStored in EPSG:7844, projected to "
                "EPSG:3577 for the map, so the figure's units are metres."
            ),
            new_code_cell(AREA_MAP),
            new_markdown_cell(SOURCES),
        ]
    )


def report() -> nbformat.NotebookNode:
    return _notebook(
        [
            new_markdown_cell(REPORT_INTRO),
            new_markdown_cell(REPORT_OVERVIEW),
            new_markdown_cell(SETUP_MD),
            new_code_cell(REPORT_SETUP),
            new_markdown_cell("## Procedure\n\n### Trend summary per project"),
            new_code_cell(SUMMARY_SQL),
            new_markdown_cell("### Slope per project"),
            new_code_cell(SLOPE_CHART),
            new_markdown_cell("### Annual NDVI series"),
            new_code_cell(SERIES_CHART),
            new_markdown_cell(SOURCES),
        ]
    )


def v5_accuracy() -> nbformat.NotebookNode:
    return _notebook(
        [
            new_markdown_cell(V5_INTRO),
            new_markdown_cell(V5_OVERVIEW),
            new_markdown_cell(V5_SETUP_MD),
            new_code_cell(V5_SETUP),
            new_markdown_cell(V5_DRAW_MD),
            new_code_cell(V5_DRAW_FUNCTION),
            new_code_cell(V5_DRAW_RUN),
            new_markdown_cell(V5_LABEL_MD),
            new_markdown_cell(V5_ESTIMATE_MD),
            new_code_cell(V5_TABLE8),
            new_code_cell(V5_READ_LABELS),
            new_code_cell(V5_ESTIMATE),
            new_markdown_cell(V5_SOURCES),
        ]
    )


def write_all(directory: Path = HERE) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, builder in (
        ("01-explore.ipynb", explore),
        ("02-report.ipynb", report),
        ("04-v5-trend-accuracy.ipynb", v5_accuracy),
    ):
        path = directory / name
        nbformat.write(builder(), str(path))
        written.append(path)
    return written


if __name__ == "__main__":
    for path in write_all(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE):
        print(path)
