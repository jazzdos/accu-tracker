# Handoff: ACCU tracker stage 2 brainstorm

## State (2026-10-30)

- The stage-2 brainstorm (kit:brainstorming) ran in Claude session `2dcbef7d` from the
  geospatial-framework repo and stopped on a spend limit. This note recovers its state; nothing
  else was written to disk. No design doc, worktree or story board exists yet.
- Section 1 is approved. Section 2 was presented but not approved: the reply asked where the
  design came from and said stage 2 should lead into WA/Australian GIS job skills. A job-ad
  sweep followed (below). It weakens the hosting answer, which is the only thing that brings
  Terraform into scope.

## Answers given

| Question | Answer |
| --- | --- |
| Scope | Vegetation at scale (1 TB cap), hosting and dashboard, CEA geometries, monthly ingest and backfill |
| Host for ingest and heavy runs | luminosity for all |
| Vegetation | Per-parcel Sentinel-2 at 10 m (estimate 0.46 to 0.70 TB for 2017 to 2026; 32 projects registered 2013 to 2016 get no Sentinel-2 baseline) |
| Hosting | Cloudflare R2 and Pages, Terraform for bucket, Pages project and tokens (reopened, see below) |
| CEA | Tighten plantings stats: the 47 CEA zips for the 191-project subset |
| Visibility | Private first (Cloudflare Access), public later |
| Architecture | A: luminosity uploads Parquet to private R2 and calls a Pages deploy hook; Pages builds the dashboard from the private repo |

## Section 1 (approved): four milestones

1. Monthly ingest and backfill on luminosity. Done when the timer has run once unattended, the
   uptime-kuma monitor reports it, and `snap_project` starts in 2024-04 from 15 Wayback captures.
2. Per-parcel Sentinel-2 and CEAs. Estimate counts COG blocks touched; default cap 1 TB; an
   `extent` column records CEA or parcel. Done when the full run has finished on luminosity and
   single-parcel projects match stage 1.
3. Publishing, private. Marts as Parquet in R2, Terraform-managed, Evidence dashboard behind
   Access. Done when `terraform apply` from lux builds it and a monthly run refreshes it.
4. Public flip, later and Jarrod's call, after a `redistribute_public` and identity check.

Out of scope: HIR and savanna rasters, CEA boundary history, national coverage, any claim about
whether credits are justified.

## Section 2 (presented, not approved): ingest on luminosity

- Runtime: user-level micromamba builds the env from `environment.yml`; repos in `~/projects/`;
  data root `/mnt/data/accu-tracker`, seeded once from lux. Installing needs Jarrod's go-ahead.
- `accu-tracker monthly --yes` runs ingest, curate, load, `dbt snapshot-all`, `dbt build`;
  unchanged sources are a no-op.
- `accu-tracker.service` and `.timer` on the 2nd at 04:30 UTC, using luminosity's
  `timer_guard.sh`, `Persistent=true`, Discord `OnFailure` and an uptime-kuma push. Units in
  `system/` with `install.sh`.
- The timer makes no git writes: fetch dates and checksums go to a manifest in the data root.
- Backfill: `accu-tracker ingest wayback --yes`, about 7.5 MB; staging maps known old headers
  and fails on unknown ones.

## Job-ad sweep (2026-10-30, unverified)

The reference list is now geospatial-framework `docs/research/2026-10-30-wa-gis-job-skills.md`
(ca6a205): 52 ads, with SQL 14, web mapping 15, field apps 4 and Power BI or Tableau 6. The
table below is the first count from the brainstorm session.

50 WA GIS ads after dedupe (13 government, 12 carbon and small consultancy, 25 resources and
large consultancy), mostly closed ads from 2024 to 2026 read from search snippets. Not run
through claim-verifier; treat counts as a rough guide.

| Skill | Ads (of 50) | Competency |
| --- | --- | --- |
| Esri (Pro, Online, Enterprise) | 37 | none |
| Python | 28 | C-12, C-10 |
| FME | 24 | none |
| Remote sensing | 15 | C-02, C-04, C-05 |
| SQL or enterprise geodatabase | 13 | C-14 in part |
| Web mapping, Enterprise admin, Geocortex | 13 | C-13 in part |
| QGIS | 8 | C-12 |
| Field Maps, Survey123 | 5 | none |
| Power BI or Tableau | 5 | C-13 in part |
| CEA, ERF methods, FullCAM | 5 (all carbon firms) | none |
| LiDAR | 4 | none |
| GDAL/OGR | 4 | C-01, C-02 |
| Cloud, any | 4 | C-04 |
| PostGIS | 3 | C-14 |
| Terraform | 2 (EY Perth, Cibo Labs) | none |
| dbt, Airflow, Fabric, DuckDB, Cloudflare | 0 | C-15, C-16, C-17 |

Reading: per-parcel Sentinel-2 and CEA work match the carbon-firm ads (Select Carbon's Perth
HIR analyst ad lists CEA delineation). Cloudflare R2, Pages and Terraform came from Claude's
recommendation, not from demand.

## Open questions, in order

1. Hosting and orchestration re-scope. This decides whether Terraform is in stage 2.
2. Who builds stage 2. The career repo says portfolio projects are hand-built with Claude as
   reference only; stage 1 was agent-built.
3. Section 2 approval, then sections 3 (per-parcel Sentinel-2 and CEA), 4 (export, hosting,
   dashboard) and 5 (testing and error handling).

## After the design

Design doc in a worktree, then `stories:setup` and `stories:plan` in this repo, then
`stories:work`. Also pending: framework branch `feature/spike-accu-tracker` (b29c10c) awaits a
merge decision; the sweep write-up goes to the framework as
`docs/research/2026-10-30-wa-gis-job-skills.md` once the design settles.
