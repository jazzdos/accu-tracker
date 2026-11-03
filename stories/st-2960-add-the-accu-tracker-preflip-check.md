---
id: st-2960
title: Add the accu-tracker preflip check
type: feature
epic: st-cc44
priority: P3
depends_on: [st-9b9f, st-f195]
touches: [AGENTS.md, data/SOURCES.md, site/README.md, src/accu_tracker/boundaries.py, src/accu_tracker/cli.py, src/accu_tracker/preflip.py, stories/st-236f-add-the-dea-sentinel-2-ard-row-to-data-s.md, stories/st-2960-add-the-accu-tracker-preflip-check.md, stories/st-5596-carry-a-stable-parcel-id-through-curated.md, stories/st-e821-retry-downloads-on-5xx-and-timeouts.md, tests/test_boundaries.py, tests/test_preflip.py, tests/test_sources_notes.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-02
parked_complexity: routine
---
## Description

Design section 4: before `var.public = true` is applied, a pre-flip script must pass. Add `accu-tracker preflip --site site/ --export <export dir>` that checks:

1. Every table and file in the export's `manifest.json` has only sources with `redistribute_public` `true` in `data/SOURCES.md`.
2. The site bundle carries the CER, DEA and Esri attributions (the strings the site story established).
3. No file in the site bundle or the export's JSON and GeoJSON contains a home path (`/Users/`, `/home/`), the owner's user name, an email address, or a local hostname from a configurable deny list.

It prints each failed check with the file and match and exits non-zero on any failure; exit 0 prints a one-line pass.

## Acceptance Criteria

- [ ] On a clean fixture site and export, `accu-tracker preflip` exits 0 (pytest).
- [ ] A fixture export whose manifest names a table from a non-public source fails naming the table (pytest).
- [ ] A fixture site missing the DEA attribution fails naming the missing attribution (pytest).
- [ ] A fixture JSON containing `/Users/` or an email address fails naming the file (pytest).
- [ ] Each failure case exits non-zero (pytest).

## Questions

- 2026-11-02T15:44:27.281Z: st-2960 needs src/accu_tracker/cli.py for the 'accu-tracker preflip' subcommand (touches: src/accu_tracker/preflip.py, src/accu_tracker/cli.py, tests/test_preflip.py). The cloud run treats cli.py, ingest.py, cea.py and load_units.py as off-limits while your local session works on st-ea98 and st-db11. Options: (a) allow this story to edit cli.py (one parser entry and one dispatch branch; a small merge conflict with st-ea98's cli.py changes is likely); (b) keep it for the local session; (c) split it: preflip.py with a 'python -m accu_tracker.preflip' entry now and the cli.py subcommand later, which changes the acceptance criteria. Which?

## Implementation Notes

- 2026-11-02T15:45:41.896Z: Jarrod (2026-11-02), answering the park question: 'Just run what you can in this session.' The cloud run may edit src/accu_tracker/cli.py for this story only (option a); conflicts with the local st-ea98 changes to cli.py are resolved at merge.

## Implementation Plan

## Findings from the worktree (/home/user/accu-tracker/.worktrees/st-2960)

- Dependencies st-9b9f (export) and st-f195 (site) are merged. `src/accu_tracker/export.py` provides `TABLE_SOURCES` (table -> source names), `check_redistributable(sources_md, tables)` (raises `ExportRefused`, one line per table/source, naming the table) and writes `manifest.json` with `{"format_version", "generated_at", "as_of", "files": {logical: {"file","sha256",...}}}`. Logical names: trend.parquet, issuance.parquet, projects.parquet, changes.parquet, summary.json, trend-by-project.json, changes.json, issuance.json, project-areas.geojson. Note `trend-by-project` is not a `TABLE_SOURCES` key; it maps to table `trend`.
- `src/accu_tracker/sources.py` has `read_rows`, `upsert`, `SourceRow` (used by tests to build a fixture SOURCES.md).
- `site/index.html` footer `#credits` already carries the strings: "Based on Clean Energy Regulator material", "Digital Earth Australia", "Powered by Esri". No `/Users/`, `/home/` or email in `site/` today. `site/README.md` (Attribution section) already says the preflip check (st-2960) looks for these strings.
- `src/accu_tracker/cli.py`: `build_parser()` adds groups; `main()` dispatches by `args.group` with a final fall-through to `_s2`; `ValueError`/`FileNotFoundError` map to exit 1. `tests/test_cli.py` shows the `main([...])` + `capsys` pattern.
- `data/SOURCES.md` has no DEA row yet (st-236f), so on real data check 1 will correctly fail for `trend` until that story lands; tests must use fixture SOURCES files only.
- Jarrod answered the park question: this story may edit `cli.py` (one parser entry, one dispatch branch).

## Design

New module `src/accu_tracker/preflip.py`, no network, no new dependencies:
- `Failure(check, file, detail)` frozen dataclass with `render()` -> `"FAIL <check>: <file>: <detail>"`.
- `check_sources(export_dir, sources_md)`: reads `manifest.json` (missing or invalid JSON or no `files` is a failure), maps each logical name to a table (`TABLE_ALIASES = {"trend-by-project": "trend"}`, else the part before the first `.`), and for each table calls `export.check_redistributable(sources_md, {table: TABLE_SOURCES[table]})`, converting `ExportRefused` lines into failures naming the table and the manifest file. A table not in `TABLE_SOURCES` is a failure ("no source mapping, cannot verify redistribute_public").
- `check_attributions(site)`: reads `site/index.html`, strips tags, unescapes entities, collapses whitespace, and requires `ATTRIBUTIONS = {"CER": "Based on Clean Energy Regulator material", "DEA": "Digital Earth Australia", "Esri": "Powered by Esri"}`. Each missing one is a failure whose detail names the label (CER/DEA/Esri) and the string. Missing index.html is one failure.
- `check_leaks(site, export_dir, deny)`: scans every readable UTF-8 file under `site/` (skip `.git`, `node_modules`, `__pycache__`; skip files that fail UTF-8 decode) and every `*.json` / `*.geojson` directly in the export dir (including `manifest.json`). Per line it looks for `/Users/`, `/home/`, an email regex, and each deny term (case-insensitive, alphanumeric word boundaries). Failures name the file (relative to the scanned root), line number and the matched text; duplicates per file+match are collapsed.
- `parse_deny(cli_terms, env_value)`: terms from repeated `--deny` plus comma-separated env `ACCU_TRACKER_PREFLIP_DENY`; blanks dropped. This is the configurable deny list for the owner's user name and local hostnames (nothing is auto-detected, because the cloud user is `root`, which would false-positive).
- `run_preflip(site, export_dir, sources_md, deny) -> list[Failure]` runs the three checks.

CLI: `accu-tracker preflip --site site/ --export <dir> [--sources data/SOURCES.md] [--deny TERM ...]`. Failures go to stderr one per line, exit 1; a pass prints one line to stdout (`preflip: pass (...)`) and exits 0.

## Steps

1. Batch 1, task t1 (TDD): create `tests/test_preflip.py` library-level tests first, watch them fail, then write `src/accu_tracker/preflip.py`.
2. Batch 2, task t2 (TDD): add CLI tests (exit codes, stderr/stdout content), then the parser entry and dispatch branch in `src/accu_tracker/cli.py`; update `AGENTS.md` layout line and `site/README.md` with the usage; run the full gate; run the command against the real `site/` to confirm the real attribution check passes.

## What each test proves (tests/test_preflip.py; fixtures are built by hand in tmp_path, no warehouse, fast)

- `test_clean_fixture_passes`: clean site (index.html with the three strings), clean export (manifest naming all logical files + small JSON/GeoJSON files with no leaks), SOURCES with all three sources `true` -> `run_preflip` returns `[]`; via the CLI exit 0 and the pass line (AC1).
- `test_non_public_source_fails_naming_table`: DEA row `false` -> failure whose text contains `trend` and the source name; CLI exit non-zero (AC2). Also a variant with a missing row.
- `test_unknown_manifest_table_fails` and `test_missing_or_invalid_manifest_fails`: unverifiable inputs fail rather than pass silently.
- `test_missing_dea_attribution_fails_naming_it`: index.html with "Digital Earth Australia" removed -> failure mentioning `DEA`; CER-only and Esri-only variants for the other two labels; tags split across elements still match (AC3).
- `test_real_site_index_carries_attributions`: `check_attributions(<repo>/site)` returns `[]`, tying the check to the strings the site story shipped.
- `test_users_path_and_email_fail_naming_file`: JSON in the export containing `/Users/x/data` fails naming that file; another containing `a@b.example` fails naming that file; `/home/` too; a site file with a home path fails (AC4). GeoJSON suffix is scanned; `.parquet` is not.
- `test_deny_list_hit_fails_and_env_var_is_read`: `--deny` term and `ACCU_TRACKER_PREFLIP_DENY` both cause a failure; a term only appearing as part of a longer word does not.
- `test_each_failure_case_exits_non_zero` (parametrised over the failure cases through `cli.main`): exit code 1, failure text on stderr naming file/match (AC5); the pass case prints nothing on stderr.

## Verification (AGENTS.md order, one command per line)

```
conda activate accu-tracker
ruff check src tests notebooks
ruff format --check src tests notebooks
mypy src
pytest -q
```
No network, no installs. Commit per the kit chain; do not push.
