# dbt model documentation on the site

Date: 2026-12-07. Story: st-542c. Approved by Jarrod on 2026-12-07: "on site under docs", then option A.

## Purpose

`docs/method.md` and `docs/data-reference.md` describe the method and the published files. The dbt
project holds about 170 descriptions of models and columns in `schema.yml`, the SQL of every model
and the lineage between them, but nothing renders them. This change serves the dbt docs as one
static page at `/docs/index.html` on the site, behind the same access as the rest of the site.

## Decisions

- Built in the site deploy (`.github/workflows/site.yml`), not committed: `site/docs/` is gitignored.
- `dbt docs generate --static --empty-catalog` against an empty DuckDB file. A trial on 2026-12-07
  wrote one 3.2 MB file in about 9 seconds with no data rows. The empty catalog means a column shows
  a type only where `schema.yml` gives one; the published fields' types are in `docs/data-reference.md`.
- `DBT_SEND_ANONYMOUS_USAGE_STATS=false` at generate time. With the default (true) the page starts
  dbt Labs' Snowplow tracking in each reader's browser; with false the manifest carries
  `"send_anonymous_usage_stats": false` and the page does not track.
- The build runs from a relative project path, so the page holds no absolute local path
  (`compiled_path` is `target/compiled/...`).
- One script, `scripts/build_dbt_docs.sh`, holds the command, so the deploy and the test run the
  same thing.
- The deploy installs `dbt-core~=1.12.0` and `dbt-duckdb~=1.11.0` (the project environment has
  dbt-core 1.12.6 and dbt-duckdb 1.11.1) and also runs on changes under `dbt/**` and to the script.
- CloudFront has no index rewrite for sub-folders, so links name `docs/index.html` and the
  invalidation names `/docs/index.html` (no wildcard, as the workflow tests require).

## Alternatives not taken

- Catalog from the fixture pipeline: column types everywhere, but every deploy would need the conda
  environment and a fixture build.
- Built from the real warehouse on luminosity: real types and row counts, but under `/data/docs`, a
  new upload path and refreshed only by hand.

## Components

1. `scripts/build_dbt_docs.sh OUT [PROJECT_DIR]` and `tests/test_dbt_docs.py`.
2. `site.yml` steps (setup-python, pinned install, build before the sync), triggers, invalidation;
   `tests/test_site_workflow.py`; `.gitignore`.
3. Links in the Data and coordinate systems sections of `site/index.html` and `site/offsets.html`,
   with tests.
4. Mentions in `README.md`, `site/README.md`, `docs/method.md`, `docs/data-reference.md`; `AGENTS.md`
   layout gains `scripts/`; a framework-findings row.

## Error handling

If the docs build fails, the deploy step fails before the sync and the site is left as it was.

## Go-live

After story done: an ops-log entry, then push main (needs Jarrod's ask). site.yml deploys; check
`/docs/index.html` through CloudFront with the site's access, and that it carries
`"send_anonymous_usage_stats": false`.
