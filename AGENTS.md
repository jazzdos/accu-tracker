# accu-tracker

Tracks changes in the Clean Energy Regulator's ACCU Scheme project register (monthly CSV) as a type-2 history, joins the area-based project boundaries from data.gov.au, and measures Sentinel-2 NDVI trends inside WA environmental planting, plantation forestry and other vegetation project areas.
Design: `docs/plans/2026-10-29-design.md`. Stage 1 plan: `docs/plans/2026-10-29-stage-1.md`. Framework findings: `docs/research/framework-findings.md`. Method: `docs/method.md`. Published files and fields: `docs/data-reference.md`.

## Verification

Run in this order, one command per line, so a failure names its step:

```
conda activate accu-tracker
ruff check src tests notebooks
ruff format --check src tests notebooks
mypy src
pytest -q
```

A deliberately red test is marked `xfail(strict=True)` so it fails the gate once it starts passing. `pytest -q` builds the whole pipeline on `tests/fixtures/` (20 projects, 2 register snapshots, 5 boundaries) in a temporary data root; it never touches the network or `~/data`.

dbt by hand: `ACCU_TRACKER_DUCKDB=~/data/accu-tracker/curated/accu.duckdb dbt build --project-dir dbt --profiles-dir dbt`.

## Layout

```text
CLAUDE.md  AGENTS.md  README.md  geospatial-practices.md
environment.yml  pyproject.toml
src/accu_tracker/     # ingest, boundaries, offsets, abs_states, offsets_gpkg, load, snapshots (dbt driver), budget, s2_trend, export, upload, preflip, preview, cli
dbt/                  # dbt project: models/{staging,marts}, seeds, snapshots, tests, macros, profiles.yml
notebooks/  tests/  tests/fixtures/  data/SOURCES.md  outputs/
docs/{plans,decisions,handoffs,research}/  docs/ops-log.md
system/               # systemd user units and install.sh for the monthly run on luminosity
scripts/              # build_dbt_docs.sh (site deploy)
.github/workflows/ci.yml
```

Data root is `~/data/accu-tracker/{raw,external,interim,curated,reports}` plus `manifest/fetches.jsonl` (override with `ACCU_TRACKER_DATA`). Only `data/SOURCES.md` is tracked under `data/`. The DuckDB file is `curated/accu.duckdb` (override with `ACCU_TRACKER_DUCKDB`).

## Rules

- Every dataset gets a row in `data/SOURCES.md` (URL, licence, fetch date, checksum, CRS, redistribute_public) in the commit that first uses it. Per-fetch facts live in the manifest, not in git: every fetch appends one JSON line (`dataset`, `as_of`, `fetched_on`, `url`, `checksum`, `path` relative to the data root, `created`) to `<data root>/manifest/fetches.jsonl`, which is append-only, so a monthly fetch of unchanged terms makes no git writes. The boundaries row always holds the dataset page URL; the CKAN resource URL actually downloaded goes in the manifest line only. `accu-tracker ingest` changes `data/SOURCES.md` only when the dataset has no row yet or when its URL, licence, CRS or `redistribute_public` differ from the existing row; the fetch date and checksum in that row therefore mean the first fetch or the last change of terms. For the CEA and offsets datasets, once a row exists its `redistribute_public` and licence are kept as written; `data/SOURCES.md` is the only authority for them after the first fetch. Never export or publish a dataset whose `redistribute_public` is not true.
- Raw snapshots under `raw/register/<as_of>/`, `raw/boundaries/<as_of>/` and `raw/offsets/<as_of>/` are append-only: a snapshot folder is never rewritten, and a re-download whose checksum matches an existing snapshot is discarded. An offsets snapshot is a folder of page files plus `snapshot.json`; different content for an existing `as_of` is refused. `raw/abs-states/<as_of>/` (the ABS ASGS 2021 Western Australia boundary, one `wa-boundary.json` per snapshot) is append-only like the other raw folders, and `accu-tracker ingest abs-states --yes` is run by hand, not by `monthly`.
- Fixed CRS pair: vectors are stored in EPSG:7844 (GDA2020 geographic, the source CRS); every area and the Sentinel-2 grid use EPSG:3577 (GDA94 / Australian Albers, DEA's grid). Code asserts both with `geoframe.crs.expect_epsg`; nothing infers a CRS from coordinates.
- Record the source CRS, operation CRS and units with every output.
- Notebooks follow the geospatial-framework module skeleton: setup and data download first, outputs to `outputs/`.
- `accu-tracker` commands that download need `--yes`. Agents never install packages.
- `accu-tracker monthly --offsets` (off by default on the command line; `system/accu-tracker.service` passes it since 2026-11-18, ops-log entry of that date, and any change to its `--offsets` on luminosity, removal included, needs Jarrod's approval with an ops-log entry written first) runs ingest offsets, curate offsets, load offsets, dbt snapshot-offsets, dbt build offsets after every ACCU step, after export and upload, and after the ACCU build marker, also when the ACCU side has no change. The monthly ACCU load reads no offsets file and its dbt build runs with `--exclude tag:offsets`, so offsets cannot hold the ACCU publish. An offsets failure skips the remaining offsets steps and exits 4; an ACCU step failure exits 1.

## Locked decisions

Each has a record in `docs/decisions/` (0001 to 0004, in this order).

- conda with `environment.yml`, not uv; one environment per project (geospatial-framework ADR 0001).
- dbt-duckdb owns transforms, history and data tests; Python owns ingest, curation and rasters (design 2026-10-29).
- Stage 1 subset for rasters: WA environmental plantings and plantation forestry projects with a polygon (the selection code, `s2_trend.FAMILIES`, also accepts other vegetation; no WA project was in it at the 2026-10-20 register); tables hold every project (design 2026-10-29).
- Format-only changes in method, proponent, agent and method_type open no history row in history rebuilt by `accu-tracker dbt snapshot-all`, which the monthly run does (Option 2, st-2b96, decided 2026-11-05); a history row shows the last spelling of its run. A plain `dbt build` on a new capture opens a row until the next rebuild. Compilation-number changes and source corrections still open rows.
