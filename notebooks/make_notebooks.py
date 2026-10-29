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


def write_all(directory: Path = HERE) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, builder in (("01-explore.ipynb", explore), ("02-report.ipynb", report)):
        path = directory / name
        nbformat.write(builder(), str(path))
        written.append(path)
    return written


if __name__ == "__main__":
    for path in write_all(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE):
        print(path)
