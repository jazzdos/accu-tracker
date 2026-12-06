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
allowed (downloads; see the `--yes` rule in `AGENTS.md`).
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

The method is the `geospatial:accuracy-and-area` skill: the Stehman (2014) stratified
estimators through `geoframe.accuracy.stehman`, with the strata equal to the trend classes and
the strata weights N_h taken from the key's class counts. The point estimates equal those of
Olofsson et al. (2014). Stehman applies the finite population correction 1 - n_h / N_h, so a
class sampled in full (`falling` at 2026-11-15, 20 of 20 sites) has no sampling error. User's
accuracy gets a Wilson (1927) 95% interval on the effective sample size, because a normal
interval under-covers at 20 to 25 units per class; the other intervals are normal from the
Stehman standard error, clipped to the valid range, and the `interval` column says which. The
estimate is per site, not per hectare.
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
from statistics import NormalDist

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely
from geoframe.accuracy import confidence_interval, error_matrix, olofsson, stehman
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
- Window: compare August to October imagery from the later of the decision year and 2017
  (2017 when `decision_year` is blank) to 2026, the years the NDVI trend is fitted over.
  Sentinel-2 data start in 2017, so change before the window start is outside the map and does
  not count.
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

This section follows the `geospatial:accuracy-and-area` skill: the Stehman (2014) stratified
estimators through `geoframe.accuracy.stehman`. The point estimates equal the Olofsson et al.
(2014) estimates; each stratum variance term is multiplied by the finite population correction
f_h = 1 - n_h / N_h. The strata equal the trend classes and the weights W_h = N_h / N come from
the key's class counts (tested sites at the sample's `as_of`).

- User's accuracy is the share of sites of a class whose label agrees with the class.
- Overall and producer's accuracy and the site counts are reported with standard errors and 95%
  normal intervals, clipped to 0 to 1 (0 to the total site count for site counts). User's
  accuracy gets a Wilson (1927) 95% interval on the effective sample size n_eff = n_h / f_h,
  because a normal interval under-covers at 20 to 25 units per class; the `interval` column of
  `v5-accuracy.csv` names the method of each row.
- The implementation is checked against Olofsson Table 8 first, with both the Olofsson and the
  Stehman estimators.
- A class sampled in full, as `falling` was at 2026-11-15 (20 sites), has f_h = 0, so its user's
  accuracy standard error is 0 and its interval has zero width.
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
print(f"Olofsson Table 8: overall {table8.overall:.4f}, SE {table8.overall_se:.4f}")

# Stehman (2014) on the same table: one entry per sample unit, strata = map labels, stratum
# sizes = map area in whole 30 m cells (0.09 ha each), so 18000 ha is 200000 cells.
table8_units = [
    (m, r) for m, row in table8_counts.items() for r, count in row.items() for _ in range(count)
]
table8_cells = {c: round(area / 0.09) for c, area in table8_areas.items()}
table8_map = [m for m, _ in table8_units]
table8_st = stehman(
    table8_map,
    map_labels=table8_map,
    reference_labels=[r for _, r in table8_units],
    stratum_sizes=table8_cells,
    classes=T8,
)
assert round(table8_st.overall, 4) == 0.9465, table8_st.overall
assert round(table8_st.overall_se, 4) == 0.0094, table8_st.overall_se
print(f"Stehman Table 8: overall {table8_st.overall:.4f}, SE {table8_st.overall_se:.4f}")"""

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

V5_WILSON = """def wilson_interval(share, n_eff, level):
    \"\"\"Wilson score interval for a share on an effective sample size n_eff = n_h / f_h.

    f_h = 1 - n_h / N_h is the finite population correction of the stratum. A stratum sampled in
    full has f_h = 0 and an infinite n_eff, and its interval has zero width.
    \"\"\"
    if np.isinf(n_eff):
        return share, share
    z = NormalDist().inv_cdf(0.5 + level / 2)
    denominator = 1 + z**2 / n_eff
    centre = (share + z**2 / (2 * n_eff)) / denominator
    half = z / denominator * np.sqrt(share * (1 - share) / n_eff + z**2 / (4 * n_eff**2))
    return centre - half, centre + half"""

V5_ESTIMATE = """if labels_ready:
    map_labels = [key["units"][i] for i in labelled.offset_id]
    matrix = error_matrix(map_labels=map_labels, reference_labels=list(reference), classes=CLASSES)
    class_counts = {c: key["class_counts"][c] for c in CLASSES}
    estimate = stehman(
        map_labels,
        map_labels=map_labels,
        reference_labels=list(reference),
        stratum_sizes=class_counts,
        classes=CLASSES,
    )
    sample_counts = pd.Series(map_labels).value_counts().to_dict()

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

    total_sites = sum(class_counts.values())
    rows = [("overall", "all", estimate.overall, estimate.overall_se)]
    for measure, values, errors in (
        ("users", estimate.users, estimate.users_se),
        ("producers", estimate.producers, estimate.producers_se),
        ("site_count", estimate.area, estimate.area_se),
    ):
        rows += [(measure, c, values[c], errors[c]) for c in CLASSES]
    table = []
    for measure, name, value, se in rows:
        if measure == "users":
            n_h, big_n_h = sample_counts[name], class_counts[name]
            f_h = 1 - n_h / big_n_h
            low, high = wilson_interval(value, n_h / f_h if f_h > 0 else np.inf, 0.95)
            interval = "wilson"
        else:
            low, high = confidence_interval(value, se, 0.95)
            upper = total_sites if measure == "site_count" else 1.0
            low, high = max(low, 0.0), min(high, upper)
            interval = "normal"
        table.append((estimate.method, measure, name, value, se, low, high, interval))
    accuracy = pd.DataFrame(
        table,
        columns=[
            "estimator",
            "measure",
            "class",
            "estimate",
            "se",
            "low_95",
            "high_95",
            "interval",
        ],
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
- Stehman, S. V. (2014), Estimating area and map accuracy for stratified random sampling when
  the strata are different from the map classes, International Journal of Remote Sensing 35(13),
  4923-4939, https://doi.org/10.1080/01431161.2014.930207 (cited only).
- Wilson, E. B. (1927), Probable inference, the law of succession, and statistical inference,
  Journal of the American Statistical Association 22(158), 209-212,
  https://doi.org/10.1080/01621459.1927.10502953 (cited only).
- Rows in this repo's `data/SOURCES.md` carry the URL, licence, fetch date, checksum and CRS of
  each file.
"""


V1_INTRO = """# WA offsets: register check (V1)

## Introduction

V1 of design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6 checks the published WA
offsets against the latest raw offsets register snapshot, so a reader can tell whether the map
shows what the register holds.

The check has two parts. The first is automatic: it reconciles the offset counts and ids,
explains every id that is on one side only, and lists offsets whose stated and computed areas
disagree. The second is a hand check: the notebook draws a seeded sample of 20 offset ids and
writes an empty checklist, and the project owner compares each sampled offset with the register's
own viewer (the WA Offsets Register map).
"""

V1_OVERVIEW = """## Overview of the task

1. Read the latest raw register snapshot and count its distinct offset ids.
2. Read the published offsets: the local export copy when there is one, otherwise the warehouse
   marts. Print which source was used and the three snapshot dates (register snapshot,
   warehouse, export). A date mismatch is printed as a finding, not raised.
3. Reconcile: counts, ids on one side only with a reason for each, the published trend class
   breakdown, and the offsets whose computed area is under half or over twice the stated area.
   The notebook writes `v1-reconciliation.csv`, `v1-id-differences.csv` and
   `v1-area-outliers.csv` to the outputs folder.
4. Draw a seeded sample of min(20, published count) offset ids into `v1-hand-check.csv`, with
   empty columns for the hand check. The project owner fills them in.
"""

V1_SETUP_MD = """## Setup and data download

Nothing in this notebook downloads. Build the warehouse and the export first; with the raw
snapshots on disk every step below is local:

```
accu-tracker curate offsets
accu-tracker load
accu-tracker dbt snapshot-offsets
accu-tracker dbt build
accu-tracker export
```

The export step is optional. The notebook reads the export folder given by the environment
variable `ACCU_TRACKER_EXPORT` (default `reports/export` under the data root) and falls back to
the warehouse marts when that folder has no offsets file.

CRS record: polygons are stored in EPSG:7844 (GDA2020 geographic, degrees) and are not used in
any computation here. The areas compared are in hectares, measured in EPSG:3577 (GDA94
Australian Albers, metres) when the warehouse was built.

Outputs go to `outputs/` at the repo root, or to the folder in the environment variable
`ACCU_TRACKER_OUTPUTS`. They stay local: the offsets register is CC BY-NC 4.0, and `outputs/`
is gitignored. Only published fields are written. Never publish them.
"""

V1_SETUP = """import datetime
import json
import os
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from accu_tracker.config import Paths
from accu_tracker.export import (
    OFFSET_FEATURE_FIELDS,
    OFFSET_WITHHELD_FIELDS,
    OFFSETS_FEATURES_QUERY,
)
from accu_tracker.offsets import page_files

paths = Paths.from_env()
here = Path.cwd().resolve()
repo = next((p for p in (here, *here.parents) if (p / "pyproject.toml").is_file()), here)
outputs = Path(os.environ.get("ACCU_TRACKER_OUTPUTS", repo / "outputs"))
outputs.mkdir(parents=True, exist_ok=True)
SEED = 20261120
SAMPLE_SIZE = 20
RATIO_LOW = 0.5
RATIO_HIGH = 2.0
EXPORT_ENV = "ACCU_TRACKER_EXPORT"
export_dir = Path(os.environ.get(EXPORT_ENV, paths.export_dir))
print(paths.root)
print(export_dir)
print(outputs)"""

V1_FUNCTIONS_MD = """## Procedure

### Helper functions

`id_order` sorts offset ids numerically when they are all digits, then as text. The sample draw
sorts the ids first, so the sample depends on the seed and the set of ids, not on row order.
`reconcile` lists the ids on one side only, and `explain_differences` gives each one its
reason. `area_outliers` flags offsets whose computed area divided by the stated area is below
0.5 or above 2.0; offsets with no stated area, no computed area or a stated area of zero have
no ratio and are listed apart.
"""

V1_FUNCTIONS = """def id_order(ids):
    def key(offset_id):
        return (0, int(offset_id), offset_id) if offset_id.isdigit() else (1, 0, offset_id)

    return sorted(ids, key=key)


def draw_check_sample(offset_ids, n, seed):
    ordered = id_order(list(offset_ids))
    rng = np.random.default_rng(seed)
    chosen = rng.choice(len(ordered), size=min(n, len(ordered)), replace=False)
    return id_order([ordered[i] for i in chosen])


def reconcile(register_ids, export_ids, reasons):
    register_set, export_set = set(register_ids), set(export_ids)
    rows = [
        {
            "offset_id": offset_id,
            "in_register": offset_id in register_set,
            "in_export": offset_id in export_set,
            "reason": reasons.get(offset_id, ""),
        }
        for offset_id in id_order(register_set ^ export_set)
    ]
    return pd.DataFrame(rows, columns=["offset_id", "in_register", "in_export", "reason"])


def explain_differences(
    register_ids, published_ids, trend_reasons, no_polygon_ids, warehouse_as_of, snapshot_as_of
):
    reasons = {}
    for offset_id in set(register_ids) - set(published_ids):
        if offset_id in trend_reasons:
            reasons[offset_id] = trend_reasons[offset_id]
        elif offset_id in no_polygon_ids:
            reasons[offset_id] = "no polygon in snapshot"
        elif warehouse_as_of != snapshot_as_of:
            reasons[offset_id] = (
                f"not in the warehouse build (warehouse as_of {warehouse_as_of}, "
                f"snapshot as_of {snapshot_as_of})"
            )
        else:
            reasons[offset_id] = "no curated geometry"
    for offset_id in set(published_ids) - set(register_ids):
        reasons[offset_id] = (
            "not in the latest register snapshot (removed, or export older than the snapshot)"
        )
    return reasons


def area_outliers(frame, low, high):
    stated = pd.to_numeric(frame["stated_area_ha"], errors="coerce").astype(float)
    computed = pd.to_numeric(frame["computed_area_ha"], errors="coerce").astype(float)
    columns = ["offset_id", "stated_area_ha", "computed_area_ha"]
    areas = pd.DataFrame(
        {"offset_id": frame["offset_id"], "stated_area_ha": stated, "computed_area_ha": computed}
    )
    has_ratio = stated.notna() & computed.notna() & (stated > 0)
    no_ratio = areas.loc[~has_ratio, columns].reset_index(drop=True)
    rated = areas.loc[has_ratio].assign(ratio=computed[has_ratio] / stated[has_ratio])
    flagged = rated[(rated["ratio"] < low) | (rated["ratio"] > high)]
    return flagged.reset_index(drop=True), no_ratio"""

V1_REGISTER_MD = """### Latest raw register snapshot

The offset count is the number of distinct `o_id` values over all page files of the latest
`raw/offsets/<as_of>/` folder. A register offset can have several polygon rows, or none, so the
row count differs from the offset count; the row count is compared with `count` in
`snapshot.json`.
"""

V1_REGISTER = """snapshots = paths.offsets_snapshots()
if not snapshots:
    raise FileNotFoundError(
        f"No raw offsets snapshot under {paths.offsets_dir}. Run accu-tracker ingest offsets first."
    )
snapshot_as_of, sidecar = snapshots[-1]
folder = sidecar.parent
snapshot_count = json.loads(sidecar.read_text(encoding="utf-8")).get("count")
register_rows = []
for page in page_files(folder):
    for feature in json.loads(page.read_text(encoding="utf-8"))["features"]:
        offset_id = str(feature["attributes"]["o_id"]).strip()
        has_polygon = bool((feature.get("geometry") or {}).get("rings"))
        register_rows.append({"offset_id": offset_id, "has_polygon": has_polygon})
register = pd.DataFrame(register_rows, columns=["offset_id", "has_polygon"])
register_ids = id_order(set(register["offset_id"]))
no_polygon_ids = set(register_ids) - set(register.loc[register["has_polygon"], "offset_id"])
print("register snapshot", snapshot_as_of, folder)
print("offsets (distinct o_id):", len(register_ids))
print("feature rows:", len(register), "with a polygon:", int(register["has_polygon"].sum()))
print("snapshot.json count:", snapshot_count)
if snapshot_count != len(register):
    print("FINDING: snapshot.json count differs from the feature rows read")"""

V1_PUBLISHED_MD = """### Published offsets

The published offsets come from the export folder when its `manifest.json` lists an offsets
file (format version 1); the notebook reads that GeoJSON's feature properties. Without one it
reads the warehouse marts with the same query the export uses, and keeps only offsets that have a
curated geometry, as the export does. The warehouse is also read, when present, for the reason an
offset has no trend.
"""

V1_PUBLISHED = """SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
FIELDS = list(OFFSET_FEATURE_FIELDS)
manifest_path = export_dir / "manifest.json"
export_entry = None
if manifest_path.is_file():
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    export_entry = manifest.get("files", {}).get("offsets")

warehouse_as_of = None
trend_reasons = {}
con = duckdb.connect(str(paths.duckdb), read_only=True) if paths.duckdb.is_file() else None
try:
    if con is not None:
        warehouse_as_of = str(con.sql("select max(as_of) from marts.fct_offset_area").fetchone()[0])
        reasons_frame = con.sql(
            "select offset_id, no_trend_reason from marts.fct_offset_vegetation_summary"
        ).df()
        reasons_frame = reasons_frame[reasons_frame["no_trend_reason"].notna()]
        trend_reasons = dict(
            zip(
                reasons_frame["offset_id"].astype(str),
                reasons_frame["no_trend_reason"],
                strict=True,
            )
        )
    if export_entry:
        if manifest.get("format_version") != 1:
            raise ValueError(
                f"Unsupported export format_version {manifest.get('format_version')!r}"
            )
        file_name = export_entry["file"]
        if not SAFE_NAME.fullmatch(file_name) or ".." in file_name:
            raise ValueError(f"Unsafe export file name {file_name!r}")
        collection = json.loads((export_dir / file_name).read_text(encoding="utf-8"))
        published = pd.DataFrame(
            [{name: f["properties"].get(name) for name in FIELDS} for f in collection["features"]],
            columns=FIELDS,
        )
        published_source = f"export {file_name}"
        export_as_of = export_entry["offsets_as_of"]
    else:
        if con is None:
            raise FileNotFoundError(
                f"No offsets export under {export_dir} and no warehouse at {paths.duckdb}."
            )
        published = con.execute(
            OFFSETS_FEATURES_QUERY, [datetime.date.fromisoformat(warehouse_as_of)]
        ).df()
        geometry_ids = set(
            pd.read_parquet(paths.offsets_geometry_parquet(warehouse_as_of), columns=["offset_id"])[
                "offset_id"
            ].astype(str)
        )
        published = published[published["offset_id"].astype(str).isin(geometry_ids)]
        published_source = "DuckDB marts"
        export_as_of = None
finally:
    if con is not None:
        con.close()
published = published.astype({"offset_id": str}).reset_index(drop=True)
published_ids = id_order(set(published["offset_id"]))
print("published source:", published_source)
print("as_of: snapshot", snapshot_as_of, "warehouse", warehouse_as_of, "export", export_as_of)
dates = {"snapshot": snapshot_as_of, "warehouse": warehouse_as_of, "export": export_as_of}
if len({d for d in dates.values() if d is not None}) > 1:
    print("FINDING: the as_of dates differ:", dates)
print("published offsets:", len(published_ids))"""

V1_RECONCILE_MD = """### Reconciliation

An id only in the register gets, in order: the warehouse `no_trend_reason` when the warehouse
has the offset; `no polygon in snapshot` when every raw feature of the id lacks a polygon;
`not in the warehouse build` when the warehouse as_of differs from the snapshot as_of;
otherwise `no curated geometry`. An id only in the export is not in the latest snapshot.

The area check compares `computed_area_ha` (measured in EPSG:3577, hectares) with the register's
`stated_area_ha`.
"""

V1_RECONCILE = """reasons = explain_differences(
    register_ids, published_ids, trend_reasons, no_polygon_ids, warehouse_as_of, snapshot_as_of
)
id_differences = reconcile(register_ids, published_ids, reasons)
outliers, no_ratio = area_outliers(published, RATIO_LOW, RATIO_HIGH)
only_register = int(id_differences["in_register"].sum())
only_export = int(id_differences["in_export"].sum())
reconciliation = pd.DataFrame(
    [
        (
            "offset count",
            len(register_ids),
            len(published_ids),
            len(published_ids) - len(register_ids),
        ),
        ("ids only in register", only_register, 0, -only_register),
        ("ids only in export", 0, only_export, only_export),
        ("area outliers", None, len(outliers), None),
        ("offsets with no area ratio", None, len(no_ratio), None),
    ],
    columns=["check", "register_snapshot", "published", "difference"],
).astype({"register_snapshot": "Int64", "published": "Int64", "difference": "Int64"})
reconciliation.to_csv(outputs / "v1-reconciliation.csv", index=False)
id_differences.to_csv(outputs / "v1-id-differences.csv", index=False)
outliers.to_csv(outputs / "v1-area-outliers.csv", index=False)
print(reconciliation.to_string(index=False))
print(id_differences.to_string(index=False))
print(outliers.to_string(index=False))
print(no_ratio.to_string(index=False))
print(published["trend_class"].value_counts(dropna=False).to_string())
not_tested = published.loc[published["trend_class"] == "not_tested", "offset_id"]
print(not_tested.map(lambda i: trend_reasons.get(i, "unknown")).value_counts().to_string())"""

V1_SAMPLE_MD = """### Hand-check sample

The sample is a seeded random draw of min(20, published count) offset ids, sorted by id, drawn
without replacement from the ids sorted with `id_order`. The seed is 20261120. The CSV holds the
published columns of the sampled offsets and six empty columns for the hand check. It is written
once: a rerun keeps an existing `v1-hand-check.csv` so that filled-in work is never lost. Delete
the file to draw again.

### Hand-check protocol

1. Open the register's own viewer, the WA Offsets Register map.
2. For each row of `v1-hand-check.csv`, find the offset by its `offset_id`.
3. Fill `viewer_found` (yes or no), `viewer_area_ha`, `viewer_type` and `viewer_bioregion` from
   the viewer.
4. Set `area_agrees` to yes or no by comparing `viewer_area_ha` with `stated_area_ha` and
   `computed_area_ha`, and add a `note` for anything odd.
5. Do not use or record the withheld register fields (proponent, project name, project number
   and the like). The viewer shows them; the checklist has no column for them.
"""

V1_SAMPLE = """CHECK_COLUMNS = [
    "viewer_found",
    "viewer_area_ha",
    "viewer_type",
    "viewer_bioregion",
    "area_agrees",
    "note",
]
assert not set(CHECK_COLUMNS) & set(OFFSET_WITHHELD_FIELDS)
HAND_CHECK = outputs / "v1-hand-check.csv"
TMP_HAND_CHECK = outputs / ".v1-hand-check.tmp.csv"

if HAND_CHECK.exists():
    print("Existing hand-check kept (delete it to redraw):", HAND_CHECK)
else:
    sample_ids = draw_check_sample(published_ids, SAMPLE_SIZE, SEED)
    rows = published[published["offset_id"].isin(sample_ids)].copy()
    rows["offset_id"] = rows["offset_id"].astype(str)
    rows = rows.set_index("offset_id").loc[sample_ids].reset_index()
    checklist = rows[FIELDS].assign(**{name: "" for name in CHECK_COLUMNS})
    try:
        checklist.to_csv(TMP_HAND_CHECK, index=False)
        os.replace(TMP_HAND_CHECK, HAND_CHECK)
    finally:
        TMP_HAND_CHECK.unlink(missing_ok=True)
    print("seed", SEED, "sample size", len(checklist))
    print(HAND_CHECK)"""

V1_SOURCES = """## Sources

- WA Offsets Register (DWER-078), Department of Water and Environmental Regulation, CC BY-NC 4.0
  (Creative Commons Attribution-NonCommercial 4.0).
- Digital Earth Australia, Sentinel-2 ARD collections `ga_s2am_ard_3`, `ga_s2bm_ard_3` and
  `ga_s2cm_ard_3`, licensed under Creative Commons Attribution 4.0 (CC BY 4.0), behind the NDVI
  trend classes in the published offsets.
- Rows in this repo's `data/SOURCES.md` carry the URL, licence, fetch date, checksum and CRS of
  each file.
"""


V4_INTRO = """# WA offsets: comparison with surroundings (V4)

## Introduction

V4 of design `docs/plans/2026-12-04-v4-surroundings-design.md` checks whether the NDVI trend of
a WA offset site is a feature of the site or of its landscape. A site that greens while the land
around it greens as much has shown nothing the offset did. Each current offset is compared with
its ring: the offset polygon buffered by 500 m, minus every offset polygon, so the ring is
surrounding land that is not itself an offset (st-b15f).

The comparison is the yearly gap, site median NDVI minus ring median NDVI, over the years where
both have at least 3 clear observations, from the decision year on. The gap is tested with the
same Mann-Kendall two-sided p (alpha 0.10, at least 4 years) and Theil-Sen slope as the site
trend. The class is `greener` or `browner` when the gap trends significantly up or down, and
`no_clear_difference` otherwise.

Two rules leave a ring out as `not_compared`. A ring whose land fraction (the share of its area
inside the ABS Western Australia boundary) is under 0.9 is left out (st-405f). A ring whose yearly
median NDVI is below 0 in at least half its years is left out as water (st-4c92, which found it
at offset 7192). An offset with no ring result is `no_ring`, and one with fewer than 4 paired
years is `too_few_years`.

The follow-up st-5a0c (design `docs/plans/2026-12-05-v4-sides-design.md`) also classes the
ring's own NDVI trend over the compared years with the same rule (`ring_trend_class`), so for a
greener or browner offset the notebook says which side moved.
"""

V4_OVERVIEW = """## Overview of the task

1. Read the comparison per current offset from `marts.fct_offset_surroundings`, with the site
   trend class from `marts.fct_offset_vegetation_summary`. Write `v4-surroundings.csv`.
2. Cross the site trend class with the comparison class, print the table and write
   `v4-crosstab.csv`. It shows how often a rising site is also greener than its ring.
3. For each compared offset (not `not_compared`, so a water ring or an offset without a ring is
   left out) with at least 4 years where the site and the ring both have 3 or more clear
   observations, compute the Pearson correlation of the two yearly NDVI series and write
   `v4-year-correlation.csv`. A high correlation means site and ring move together from year to
   year, as rainfall and season would make them. This is context for the gap, not a test.
4. Count the current offsets by comparison class, site trend class and ring trend class and
   write `v4-sides.csv`. For a greener or browner offset this says which side moved.
"""

V4_SETUP_MD = """## Setup and data download

Nothing in this notebook downloads. The ring NDVI series came from a one-off run on EC2 on
2026-11-20 (`accu-tracker s2 run --subject offsets --ring`); that run is not repeated here. The
notebook reads the warehouse built by `accu-tracker load` and `dbt build`, with the raw snapshots
on disk:

```
accu-tracker curate offsets
accu-tracker load
accu-tracker dbt snapshot-offsets
accu-tracker dbt build
```

CRS record: polygons are stored in EPSG:7844 (GDA2020 geographic, degrees) and are not used in
any computation here. The 500 m ring was buffered and the Sentinel-2 pixels were read in
EPSG:3577 (GDA94 Australian Albers, metres, DEA's grid). NDVI is unitless; slopes are NDVI per
year; the land fraction is a share between 0 and 1.

Outputs go to `outputs/` at the repo root, or to the folder in the environment variable
`ACCU_TRACKER_OUTPUTS`. They stay local: the offsets register is CC BY-NC 4.0, and `outputs/`
is gitignored. Never publish them.
"""

V4_SETUP = """import os
from pathlib import Path

import duckdb
import pandas as pd

from accu_tracker.config import Paths
from accu_tracker.offsets_gpkg import MIN_OBSERVATIONS

paths = Paths.from_env()
here = Path.cwd().resolve()
repo = next((p for p in (here, *here.parents) if (p / "pyproject.toml").is_file()), here)
outputs = Path(os.environ.get("ACCU_TRACKER_OUTPUTS", repo / "outputs"))
outputs.mkdir(parents=True, exist_ok=True)
MIN_PAIRED_YEARS = 4
con = duckdb.connect(str(paths.duckdb), read_only=True)
print(paths.duckdb)
print(outputs)"""

V4_PROCEDURE_MD = """## Procedure

### Comparison per offset

One row per current offset. `gap_slope_per_year` is the Theil-Sen slope of the site minus ring
NDVI gap and `gap_mk_p_value` its Mann-Kendall two-sided p; both are empty when the offset was
not compared. `site_class` is the site's own trend class (`rising`, `falling`, `no_clear_trend`
or `not_tested`).
"""

V4_SURROUNDINGS = """surroundings = con.execute(
    \"\"\"
    select
        s.offset_id,
        v.trend_class as site_class,
        s.comparison_class,
        s.not_compared_reason,
        s.gap_slope_per_year,
        s.gap_mk_p_value,
        s.compared_years,
        s.ring_land_fraction
    from marts.fct_offset_surroundings s
    left join marts.fct_offset_vegetation_summary v using (offset_id)
    order by try_cast(s.offset_id as bigint), s.offset_id
    \"\"\"
).df()
surroundings.to_csv(outputs / "v4-surroundings.csv", index=False)
print(len(surroundings), "current offsets")
print(surroundings["not_compared_reason"].value_counts(dropna=True).to_string())"""

V4_CROSSTAB_MD = """### Site trend against comparison with surroundings

Rows are the site trend class, columns the comparison class. A `rising` site that is
`no_clear_difference` or `not_compared` has no evidence that the offset, rather than its
landscape, caused the rise.
"""

V4_CROSSTAB = """by = surroundings
crosstab = pd.crosstab(by["site_class"], by["comparison_class"])
crosstab.to_csv(outputs / "v4-crosstab.csv")
print(crosstab.to_string())"""

V4_CORRELATION_MD = """### Year-to-year correlation of site and ring

Only compared offsets are included: an offset whose comparison class is `not_compared` (no ring,
a ring mostly water, or too few years) is left out. The pairs are the years where the site and the
ring both have at least 3 clear observations. Unlike the gap test, the pairs are not cut at the
decision year. Offsets with fewer than 4 paired years are left out.
"""

V4_CORRELATION = """paired = con.execute(
    f\"\"\"
    select t.offset_id, t.year, t.ndvi_median as site_ndvi, r.ndvi_median as ring_ndvi
    from marts.fct_offset_vegetation_trend t
    join marts.fct_offset_ring_trend r using (offset_id, year)
    join marts.fct_offset_surroundings s using (offset_id)
    where s.comparison_class <> 'not_compared'
      and t.observation_count >= {MIN_OBSERVATIONS} and t.ndvi_median is not null
      and r.observation_count >= {MIN_OBSERVATIONS} and r.ndvi_median is not null
    \"\"\"
).df()
rows = []
for offset_id, group in paired.groupby("offset_id"):
    if len(group) >= MIN_PAIRED_YEARS:
        r = group["site_ndvi"].corr(group["ring_ndvi"])
        rows.append({"offset_id": offset_id, "paired_years": len(group), "pearson_r": r})
correlation = pd.DataFrame(rows, columns=["offset_id", "paired_years", "pearson_r"])
correlation = correlation.sort_values(
    "offset_id",
    key=lambda s: s.astype(str).map(lambda v: (0, int(v), "") if v.isdigit() else (1, 0, v)),
).reset_index(drop=True)
correlation.to_csv(outputs / "v4-year-correlation.csv", index=False)
print(len(correlation), "offsets with at least", MIN_PAIRED_YEARS, "paired years")
print(correlation["pearson_r"].describe().to_string())"""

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

V4_SOURCES = """## Sources

- WA Offsets Register (DWER-078), Department of Water and Environmental Regulation, CC BY-NC 4.0
  (Creative Commons Attribution-NonCommercial 4.0).
- Digital Earth Australia, Sentinel-2 ARD collections `ga_s2am_ard_3`, `ga_s2bm_ard_3` and
  `ga_s2cm_ard_3`, licensed under Creative Commons Attribution 4.0 (CC BY 4.0), behind the site
  and ring NDVI series.
- Australian Bureau of Statistics, ASGS Edition 3 (2021), States and Territories, licensed under
  Creative Commons Attribution 4.0 (CC BY 4.0), for the ring land fraction.
- Meroni, M., Schucknecht, A., Fasbender, D., Rembold, F., Fava, F., Mauclaire, M., Goffner, D.,
  Di Lucchio, L. M. and Leonardi, U. (2017), Remote sensing monitoring of land restoration
  interventions in semi-arid environments with a before-after control-impact statistical design,
  International Journal of Applied Earth Observation and Geoinformation 59, 42-52,
  https://doi.org/10.1016/j.jag.2017.02.016 (cited only): a before-after control-impact
  comparison of NDVI against nearby control areas, which the ring comparison follows in simpler
  form.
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
            new_code_cell(V5_WILSON),
            new_code_cell(V5_ESTIMATE),
            new_markdown_cell(V5_SOURCES),
        ]
    )


def v1_register_check() -> nbformat.NotebookNode:
    return _notebook(
        [
            new_markdown_cell(V1_INTRO),
            new_markdown_cell(V1_OVERVIEW),
            new_markdown_cell(V1_SETUP_MD),
            new_code_cell(V1_SETUP),
            new_markdown_cell(V1_FUNCTIONS_MD),
            new_code_cell(V1_FUNCTIONS),
            new_markdown_cell(V1_REGISTER_MD),
            new_code_cell(V1_REGISTER),
            new_markdown_cell(V1_PUBLISHED_MD),
            new_code_cell(V1_PUBLISHED),
            new_markdown_cell(V1_RECONCILE_MD),
            new_code_cell(V1_RECONCILE),
            new_markdown_cell(V1_SAMPLE_MD),
            new_code_cell(V1_SAMPLE),
            new_markdown_cell(V1_SOURCES),
        ]
    )


def v4_surroundings() -> nbformat.NotebookNode:
    return _notebook(
        [
            new_markdown_cell(V4_INTRO),
            new_markdown_cell(V4_OVERVIEW),
            new_markdown_cell(V4_SETUP_MD),
            new_code_cell(V4_SETUP),
            new_markdown_cell(V4_PROCEDURE_MD),
            new_code_cell(V4_SURROUNDINGS),
            new_markdown_cell(V4_CROSSTAB_MD),
            new_code_cell(V4_CROSSTAB),
            new_markdown_cell(V4_CORRELATION_MD),
            new_code_cell(V4_CORRELATION),
            new_markdown_cell(V4_SIDES_MD),
            new_code_cell(V4_SIDES),
            new_markdown_cell(V4_SOURCES),
        ]
    )


def write_all(directory: Path = HERE) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, builder in (
        ("01-explore.ipynb", explore),
        ("02-report.ipynb", report),
        ("04-v5-trend-accuracy.ipynb", v5_accuracy),
        ("05-v1-register-check.ipynb", v1_register_check),
        ("06-v4-surroundings.ipynb", v4_surroundings),
    ):
        path = directory / name
        nbformat.write(builder(), str(path))
        written.append(path)
    return written


if __name__ == "__main__":
    for path in write_all(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE):
        print(path)
