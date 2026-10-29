"""Build the committed test fixture from the preserved raw files.

Run once by hand against the real register CSV and project-areas zip (local
files, no network); never from a test. Keeps 20 WA planting and plantation
projects, writes a second register snapshot with known edits, five simplified
boundaries, and a synthetic vegetation trend table.

    python -I tests/fixtures/make_fixture.py --register <csv> --boundaries <zip> --out <dir>
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio

REGISTER_IDS = [
    "EOP100636", "EOP100638", "EOP100644", "EOP100646", "EOP100702", "EOP100754", "EOP100974",
    "EOP101137", "EOP101138", "EOP101139", "EOP101147", "EOP101162", "ERF101267", "ERF101288",
    "ERF101309", "ERF101339", "ERF101365", "ERF101367", "ERF101373", "ERF101383",
]  # fmt: skip
BOUNDARY_IDS = ["EOP100754", "ERF101309", "ERF101339", "ERF101365", "ERF101373"]
NEW_PROJECT_ID = "ERF101385"  # real WA project (revoked) that joins in the second snapshot
FIRST_AS_OF = "2026-10-20"
SECOND_AS_OF = "2026-11-20"
BOUNDARIES_AS_OF = "2026-09-17"
LAYER = "ACCU_ProjectAreas"
SIMPLIFY_TOLERANCE_DEG = 0.0005
AREA_EPSG = 3577
TREND_SLOPES = {
    "ERF101365": 0.010,
    "ERF101373": -0.005,
    "ERF101309": 0.0,
    "EOP100754": 0.02,
    "ERF101339": 0.004,
}
TREND_FIRST_YEAR = {"EOP100754": 2013}  # registered 2014, so one pre-registration year
DEFAULT_FIRST_YEAR = 2017
TREND_LAST_YEAR = 2026
# Departures from the straight lines, so Theil-Sen (median of pairwise slopes) differs from a
# mean of slopes, an ordinary least-squares fit and a fit that includes pre-registration years.
OUTLIERS = {("ERF101365", 2022): 0.50}  # one post-registration spike
PRE_REGISTRATION_YEAR = {"EOP100754": 2013}  # kept at the base value, below the post line
POST_STEP = 0.05  # post-registration values sit this far above the extrapolated pre line
LOW_OBS = ("ERF101309", 2020)  # one year with too few clear observations for a trend


def _add(cell: str, amount: int) -> str:
    """Add ``amount`` to a register count cell that may hold thousands commas or n/a."""
    digits = cell.strip().replace(",", "")
    current = int(digits) if digits.isdigit() else 0
    return f"{current + amount:,}"


def register_snapshots(register: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(register, dtype=str, keep_default_na=False)
    first = df[df["Project ID"].isin(REGISTER_IDS)].sort_values("Project ID").reset_index(drop=True)
    if len(first) != len(REGISTER_IDS):
        raise SystemExit(f"expected {len(REGISTER_IDS)} fixture rows, found {len(first)}")
    second = first.copy()

    def row(project_id: str) -> int:
        return int(second.index[second["Project ID"] == project_id][0])

    if second.loc[row("ERF101339"), "Project revoked"] != "No":
        raise SystemExit("ERF101339 is already revoked; choose another project for that edit")
    # Tracked by the snapshot: proponent rename and a revocation.
    second.loc[row("EOP100702"), "Project Proponent"] = "Fasera Estates Pty Ltd (fixture rename)"
    second.loc[row("ERF101339"), "Project revoked"] = "Yes"
    # Tracked method change: EOP100974 is the only project on the Farm Forestry method, so that
    # method is absent from the latest register but still referenced by the project's history.
    donor = second.loc[row("EOP100702")]
    for column in ("Method", "Method URL", "Method Type"):
        second.loc[row("EOP100974"), column] = donor[column]
    # Issuance only: +1000 KACCUs in FY 2026/27, totals kept consistent.
    for column in (
        "KACCUs Units Issued in Financial Year 2026/27",
        "KACCUs Total units issued",
        "ACCUs Total units issued",
    ):
        second.loc[row("EOP100754"), column] = _add(second.loc[row("EOP100754"), column], 1000)
    # Untracked attribute: must not open a new history row.
    second.loc[row("EOP100636"), "Notes"] = "Fixture note: untracked edit to Notes only."
    new_row = df[df["Project ID"] == NEW_PROJECT_ID]
    if len(new_row) != 1:
        raise SystemExit(f"{NEW_PROJECT_ID} not found exactly once in the register")
    second = pd.concat([second, new_row], ignore_index=True)
    second = second.sort_values("Project ID").reset_index(drop=True)
    return first, second


def boundaries(zip_path: Path) -> gpd.GeoDataFrame:
    ids = ", ".join(f"'{pid}'" for pid in BOUNDARY_IDS)
    gdf = pyogrio.read_dataframe(f"zip://{zip_path}", layer=LAYER, where=f"PROJ_ID IN ({ids})")
    if len(gdf) != len(BOUNDARY_IDS):
        raise SystemExit(f"expected {len(BOUNDARY_IDS)} boundaries, found {len(gdf)}")
    gdf = gdf.sort_values("PROJ_ID").reset_index(drop=True)
    gdf["geometry"] = gdf.geometry.simplify(SIMPLIFY_TOLERANCE_DEG, preserve_topology=True)
    # AREA_HA is recomputed from the simplified shapes so the 1% area test holds.
    gdf["AREA_HA"] = (gdf.to_crs(epsg=AREA_EPSG).area / 10_000).round(4)
    gdf["Shape_Leng"] = gdf.geometry.length
    gdf["Shape_Area"] = gdf.geometry.area
    gdf["Date_Proje"] = pd.to_datetime(gdf["Date_Proje"]).dt.strftime("%Y-%m-%d")
    return gdf


def vegetation_trend() -> pd.DataFrame:
    rows = []
    for project_id, slope in TREND_SLOPES.items():
        first_year = TREND_FIRST_YEAR.get(project_id, DEFAULT_FIRST_YEAR)
        for year in range(first_year, TREND_LAST_YEAR + 1):
            median = 0.30 + slope * (year - first_year)
            if project_id in PRE_REGISTRATION_YEAR and year > PRE_REGISTRATION_YEAR[project_id]:
                median += POST_STEP
            median = round(OUTLIERS.get((project_id, year), median), 6)
            rows.append(
                {
                    "project_id": project_id,
                    "year": year,
                    "ndvi_median": median,
                    "ndvi_mean": round(median + 0.01, 6),
                    "valid_fraction": 0.9,
                    "pixel_count": 12_000,
                    "observation_count": 1 if (project_id, year) == LOW_OBS else 8,
                    "item_ids": "fixture",
                    "crs": f"EPSG:{AREA_EPSG}",
                    "resolution_m": 10,
                    "window_start": f"{year}-08-01",
                    "window_end": f"{year}-10-31",
                    "run_at": "2026-10-29T00:00:00",
                }
            )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, required=True)
    parser.add_argument("--boundaries", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    first, second = register_snapshots(args.register)
    first.to_csv(args.out / f"register_{FIRST_AS_OF}.csv", index=False)
    second.to_csv(args.out / f"register_{SECOND_AS_OF}.csv", index=False)
    gdf = boundaries(args.boundaries)
    table = pd.DataFrame(gdf.drop(columns="geometry"))
    table["wkt"] = gdf.geometry.to_wkt()
    table.to_csv(args.out / f"boundaries_{BOUNDARIES_AS_OF}.csv", index=False)
    vegetation_trend().to_csv(args.out / "vegetation_trend.csv", index=False)
    print(f"fixture ok: {len(first)} register rows, {len(gdf)} boundaries")


if __name__ == "__main__":
    main()
