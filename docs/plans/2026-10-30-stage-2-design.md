# Design: ACCU tracker stage 2 (scheduled ingest, per-parcel vegetation, AWS publishing)

- Date: 2026-10-30
- Status: approved by Jarrod 2026-10-30, section by section (sections 1 to 5 below). Amended by Jarrod 2026-11-14: the done conditions of milestones 2 and 3 in section 1. The brainstorm started in Claude session `2dcbef7d` on 2026-10-29 and was resumed in session `fa13cebd`; the state between them is in `docs/handoffs/2026-10-30-stage-2-brainstorm.md`.
- Branch: written on `feature/stage-2` (worktree `.worktrees/stage-2`), committed to `main` in 33f933b; branch and worktree removed
- Base: `main` at `93ce0fc`, gate green (99 passed)
- Inputs: `docs/plans/2026-10-29-stage-2-epic.md`, `docs/plans/2026-10-29-design.md` section 9, and the job-skill note in geospatial-framework `docs/research/2026-10-30-wa-gis-job-skills.md` (ca6a205)

## Goal

Turn the stage-1 pipeline into a running system and choose its scope by what WA and Australian GIS and spatial-data employers ask for. Every section names the skills it evidences, with counts from the job-skill note (52 ads, unverified, indicative only).

## Decisions taken in the design session

| Question | Decision |
| --- | --- |
| Scope | Vegetation at scale (1 TB cap), hosting and dashboard, CEA geometries, monthly ingest and backfill |
| Host for ingest and heavy runs | luminosity for all |
| Vegetation | Per-parcel Sentinel-2 at 10 m |
| CEA | Tighten plantings statistics with the 47 CEA zips for the 191-project subset |
| Visibility | Private first, public later |
| Hosting | AWS: S3 and CloudFront, managed by Terraform. Replaced Cloudflare R2 and Pages after the job-ad sweep (Terraform 2 of 52 ads, Cloudflare 0) |
| Map library | ArcGIS Maps SDK for JavaScript, chosen on the condition that Esri's free plan does not limit the project (checked, see section 4); MapLibre GL JS with FlatGeobuf was the fallback |
| Dashboard form | A web map first (web mapping 15 ads) rather than SQL report pages (Power BI or Tableau 6) |

## Skills basis

| Skill (ads of 52) | Where stage 2 evidences it |
| --- | --- |
| Esri (37) | Section 4, ArcGIS Maps SDK map |
| Python (28) | All sections |
| Web mapping (15) | Section 4 dashboard |
| Remote sensing (15) | Section 3 |
| SQL or geodatabase (14) | Sections 2 and 4 (dbt models, type-2 history, export) |
| CEA, ERF methods (5) | Section 3 |
| GDAL/OGR (4) | Sections 3 and 4 (CEA read, GeoJSON export) |
| Cloud (4) | Section 4 (AWS) |
| Terraform (2) | Section 4 |
| STAC/COG (1) | Section 3 |

Not evidenced by stage 2: FME (24), QGIS (8), field apps (4), LiDAR (4). The missing competencies (Esri, FME, field apps, LiDAR) go into the framework's competency map as a separate change.

## Design

### 1. Milestones

| Milestone | What ships | Done when |
| --- | --- | --- |
| 1. Monthly ingest and backfill on luminosity | systemd timer, `accu-tracker monthly --yes`, 15 Wayback captures replayed as type-2 history | The timer has run once unattended, the uptime-kuma monitor reports it, and `snap_project` starts in 2024-04 with dbt tests passing |
| 2. Per-parcel Sentinel-2 and CEAs | Per-parcel loads under 1 TB, the 47 plantings CEA zips, an `extent` column | Jarrod has approved the printed pilot estimate, the 2017 to 2026 run has finished on luminosity for 190 of the 191 projects (ERF103442 is left out), and single-parcel projects match the stage-1 path |
| 3. Publishing on AWS, private | Parquet and GeoJSON in S3, the dashboard on CloudFront, all Terraform-managed | `terraform apply` from lux creates the buckets, distribution and IAM, a start of the monthly unit installed with `--publish` exports, uploads and invalidates with no other manual step, and an anonymous request gets an auth challenge |
| 4. Public flip, Jarrod's call | Pre-flip checks, then one variable | The pre-flip script passes and `var.public = true` is applied |

Amended by Jarrod on 2026-11-14:

- Milestone 2 read "the 2017 to 2026 run for all 191 projects has finished on luminosity". ERF103442 is left out. Its download estimate is 385 GB (decimal) and each of its three load units is too large to load unchunked in 4 GiB. The two projects with chunked units in the 2026-11-12 run measured 2.4 times their estimate, so its real download could pass 1 TB.
- Milestone 3 read "a monthly run refreshes the dashboard with no manual step". `--publish` was removed from the monthly unit on 2026-11-06 after Jarrod chose no publish on 2026-11-05, so the timer run does not export or upload and the clause could not be met. The amended clause was met by the unit start of 2026-11-03, which uploaded 0 files, skipped 9 unchanged and invalidated `/data/*` (entry of that date in `docs/ops-log.md`, result in the notes of story `st-b8dc`). Publishing comes back by re-running `system/install.sh` with `--upload-bucket` and `--distribution-id`.

Milestone 1 comes first because history only accumulates from the first scheduled run. Milestones 2 and 3 can overlap, since the Sentinel-2 run is unattended.

### 2. Monthly ingest and backfill on luminosity

Skills: Python (28), SQL (14). No ad names a scheduler or orchestrator, so scheduling stays on luminosity's existing systemd pattern and adds no new tools.

- Runtime. A user-level micromamba (no root) builds the `accu-tracker` env from `environment.yml`, as CI does. Clones of both repos go in `~/projects/` with editable installs. The data root is `/mnt/data/accu-tracker`, seeded once from lux by rsync (233 MB), after which luminosity holds the primary copy. Installing micromamba needs Jarrod's go-ahead.
- Monthly command. `accu-tracker monthly --yes` runs ingest register, ingest boundaries only if CKAN's `last_modified` changed, curate, load, `dbt snapshot-all`, `dbt build`, then (from milestone 3) export and upload. An unchanged source is a no-op and any failing step stops the run.
- Unit files. `accu-tracker.service` and `accu-tracker.timer` fire on the 2nd at 04:30 UTC (clear of the existing 03:00 and 03:40 jobs), with `timer_guard.sh -n accu-tracker`, `Persistent=true`, the Discord `OnFailure` alert and an uptime-kuma push on success. The units live in the repo under `system/` with an `install.sh`. The luminosity inventory and ops log get entries (standards `profiles/ops.md`).
- No git writes from the timer. Fetch dates and checksums go to a manifest in the data root. `data/SOURCES.md` keeps one row per dataset and changes only when a dataset or its terms change.
- Backfill. A one-off `accu-tracker ingest wayback --yes` lists the CDX captures and fetches each `id_` URL (about 7.5 MB) as dated snapshots through the existing checksum dedupe. Staging maps known historical headers and fails on unknown ones. `dbt snapshot-all` replays every snapshot in `as_of` order.

### 3. Per-parcel Sentinel-2 and CEAs

Skills: remote sensing (15), CEA/ERF methods (5), GDAL/OGR (4), STAC/COG (1), Python (28).

- Load units. The 4,588 parcels of the 191 projects are grouped into load units: a single parcel, or adjacent parcels merged where their bounding boxes overlap after a small buffer. Each unit-year runs the stage-1 chain (search, `geoframe.dea.load_ard` on the EPSG:3577 10 m grid, NDVI, August to October annual median). Only the bounding box changes, from project to unit.
- Project statistics. Valid pixels from all of a project's units are pooled, then the median and mean are computed. `fct_vegetation_trend` keeps its (project, year) grain and gains `extent` (`cea` or `project_area`), `load_units`, `valid_pixels` and `baseline_available` (false for the 32 projects registered before 2017).
- Estimate and cap. `s2 estimate` sums unit bounding boxes rounded up to whole COG blocks. The default cap becomes 1 TB. The DEA block size is confirmed on the first item before the full run. The 0.46 to 0.70 TB figure is approximate (EPSG:3577 estimate grid, UTM-tiled files).
- Pilot, then full run. The 20-project stratified sample runs first on luminosity and prints measured bytes beside the estimate. The full run (`s2 run --full --yes`) needs Jarrod's approval of that printout. Each finished project-year is appended to a results file, so a rerun skips completed rows.
- CEAs. `accu-tracker ingest cea --yes` fetches the 47 plantings CEA zips as checksummed raw snapshots with a `data/SOURCES.md` row. Curate reads them with pyogrio, stores EPSG:7844, validates geometry, and writes CEAs outside their project area to a named output with a dbt test (the `missing_boundaries` pattern). Vegetation uses the CEA where one exists and the project area otherwise.
- Cross-check. For single-parcel projects the per-parcel path and stage-1 `project_year` give identical statistics, tested on a fixture and checked on the pilot. Stage 1 fetched no real Sentinel-2 data, so there are no real stage-1 rows to compare.
- Findings log. Each framework touchpoint goes in `docs/research/framework-findings.md` (CLAUDE.md).
- Unverified: the file format inside the CEA zips and the CEA licence. The plan checks both on one zip before ingest is written.

### 4. Export, AWS hosting, Terraform and dashboard

Skills: Esri (37), web mapping (15), SQL (14), cloud (4), GDAL/OGR (4), Terraform (2).

- Export. `accu-tracker export` writes marts to Parquet (trend, issuance, projects, and this month's register changes from the type-2 history), JSON summaries for the page, and a simplified GeoJSON of WA project areas and CEAs reprojected from EPSG:7844 to EPSG:4326 with the transformation recorded. It refuses any table whose sources are not `redistribute_public` true (AGENTS.md:38).
- Upload. luminosity uploads to the data bucket and invalidates `/data/*`, using an IAM user limited to `PutObject` on that prefix and one invalidation permission. The key is in 1Password and reaches the service through systemd `LoadCredential=` (STANDARDS.md:179-182).
- Dashboard. One static page in `site/`: an ArcGIS Maps SDK for JavaScript map of parcels coloured by change flag with each project's NDVI trend in the popup, a table of this month's changes and an issuance table. The page fetches `/data/*` at runtime, so monthly data needs no rebuild. GitHub Actions builds it on push to `main` and deploys with an OIDC role, so no AWS keys are stored in GitHub.
- AWS via Terraform (`infra/`). Region ap-southeast-2. Private site and data buckets (versioning on data) behind one CloudFront distribution with Origin Access Control. A CloudFront Function applies basic auth while `var.public = false`. The luminosity IAM user, the GitHub OIDC provider and role, and an AWS Budgets alert at US$5 a month. State in S3 with native locking (`use_lockfile`), bootstrapped by a small local-state config.
- ArcGIS. A free ArcGIS Location Platform account with pay-as-you-go off and no payment method. The API key is limited to the Basemap Styles service and to the CloudFront domain as referrer. The default attribution widget shows "Powered by Esri" and data providers. Usage is checked on the Esri dashboard after the first month. Account created 2026-10-30: the portal reports subscription type Location Platform, state active, expiry 2026-11-29 (meaning not yet confirmed), and the API key loads a Basemap Styles style; its privilege scope is still to be checked on the dashboard. The key is in the 1Password `Dev` item `ArcGIS` (moved from `Personal` on 2026-11-01).
- Public flip. `var.public = true` removes the auth function. A pre-flip script checks `redistribute_public` on every exported table, the CER, DEA and Esri attributions, and the bundle for home paths and identity. The repo stays private.

Esri free-plan check (2026-10-30): 2M basemap tiles a month under the default tile metering (sessions, 1K free, are opt-in and not used). With pay-as-you-go off, an exceeded allowance blocks the service until the next billing cycle rather than charging. The project layer comes from S3, so it renders without the basemap. The 250 MB feature storage limit does not apply because no data is hosted on ArcGIS. The Location Platform terms of use were not read; the pages read state no non-commercial restriction.

Terraform on lux: Terraform 1.15.8 (Homebrew `hashicorp/tap`), AWS CLI 2.36.19 and the 1Password CLI are installed; nothing needs installing. Still needed:

1. AWS account and credential: done 2026-10-30. Root has passkey MFA and no access keys. IAM user `jarrod-admin` has AdministratorAccess, a console password and TOTP MFA, both in the 1Password `Dev` item `AWS IAM jarrod-admin`; no access keys exist. The CLI profile `accu-tracker` signs in with `aws login` (temporary credentials, refreshed for up to 12 hours). Terraform uses profile `accu-tracker-tf`, a `credential_process` wrapper over it, because hashicorp/aws 5.100.0 predates `aws login`. IAM Identity Center was dropped: enabling it needs the console and an AWS Organization, which add nothing for one account and one person.
2. The AWS provider without a large download on the metered link. `swan-wetland-change/infra` holds hashicorp/aws 5.100.0 unpacked (648 MB). Pin 5.100.0, copy swan's lock entry and seed a plugin cache from swan's copy, so `terraform init` fetches only registry metadata. The plan verifies this; if it fails, the provider download needs Jarrod's say-so.
3. The GitHub OIDC provider: one per AWS account, and swan's module (never applied) also creates one. Whichever repo applies second sets `create_oidc_provider=false`; accu-tracker reuses swan's pattern.
4. The state bucket bootstrap.

### 5. Testing and error handling

- pytest (offline fixtures): load-unit grouping; single-parcel pooled statistics equal stage-1 `project_year`; the estimate rounds to whole blocks; CEA curate on a fixture zip flags a CEA outside its project; Wayback staging maps a known old header and fails on an unknown one; the monthly run is a no-op on an unchanged `Last-Modified`; export refuses a table that is not `redistribute_public`; the GeoJSON is EPSG:4326.
- dbt tests: `stg_cea`, the CEAs-outside-project output, unique (project, year) on the trend, accepted values for `extent`.
- Terraform: CI runs `fmt -check`, `validate` with `-backend=false` and `terraform test` with a mock AWS provider, all offline.
- Site: the Actions build must pass and a check confirms the Esri, CER and DEA attributions are in the bundle. The pre-flip script has its own tests.
- Monthly run: any failing step exits non-zero, which fires the Discord `OnFailure` alert; the uptime-kuma push happens only on success, so a missed month also alerts. Downloads retry a bounded number of times on 5xx and timeouts, and a checksum mismatch fails the run.
- Sentinel-2 run: a failed unit-year (no items, load error) is written as a row with a status and null statistics and the run continues. Results are appended, so reruns resume, and `--retry-failed` reruns only failures. A summary prints failure counts.
- Upload consistency: data files go up under versioned names, then `manifest.json` last. The page reads the manifest first, so a half-finished upload is never visible. A failed invalidation alerts and leaves the data stale but consistent.
- Basemap blocked: the page shows a notice and the S3-hosted project layer still renders.

### 6. Out of scope

HIR and savanna rasters, CEA boundary history, national raster coverage, any claim about whether a project's credits are justified, FME and other Esri products beyond the Maps SDK.

## Approvals needed during implementation

- Installing micromamba and the env on luminosity.
- The Sentinel-2 pilot printout before the full run.
- Any provider or package download on the metered link.
- `terraform plan` review before `apply`.
- The public flip.

## Open items for the plan

- Who implements stage 2. The career plan's "Claude as reference only" rule is written for the env-health rebuild; if accu-tracker stage 2 is meant as owned job evidence, that changes who builds it, not this design.
- Story workflow: this repo has no story board yet. `stories:setup` then `stories:plan` would file the milestones as stories; otherwise `kit:writing-plans`.
- Accounts Jarrod creates: AWS, ArcGIS Location Platform.
- The framework branch `feature/spike-accu-tracker` (b29c10c) still awaits a merge decision.

## Sources checked

- Esri: [Location Platform pricing](https://location.arcgis.com/pricing/), [Maps SDK licensing](https://developers.arcgis.com/javascript/latest/licensing/), [billing help](https://location.arcgis.com/help/billing/), [developer FAQ](https://developers.arcgis.com/documentation/portal-and-data-services/faq/), [basemap sessions](https://www.esri.com/arcgis-blog/products/platform/announcements/basemap-sessions)
- Job ads: geospatial-framework `docs/research/2026-10-30-wa-gis-job-skills.md`
- luminosity timer pattern: unit files read on luminosity 2026-10-29 (session `2dcbef7d`)
