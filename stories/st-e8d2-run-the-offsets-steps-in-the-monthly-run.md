---
id: st-e8d2
title: "Run the offsets steps in the monthly run behind `--offsets`, after the ACCU publish"
type: feature
epic: st-64d0
priority: P2
complexity: hard
depends_on: [st-07f6]
touches: [AGENTS.md, README.md, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/load.py, src/accu_tracker/monthly.py, src/accu_tracker/snapshots.py, tests/test_load_split.py, tests/test_monthly.py, tests/test_monthly_offsets.py, tests/test_offsets_docs.py, tests/test_snapshots.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add the offsets register to `accu-tracker monthly` as an opt-in set of steps. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 7. Code: `src/accu_tracker/monthly.py` (`MonthlySteps`, `default_steps`, `publish_steps`, `run_monthly`), `src/accu_tracker/snapshots.py` (`build`, `snapshot_all`, `snapshot_offsets`), `tests/test_monthly.py`.

The public ACCU site depends on the monthly run on luminosity (`system/accu-tracker.service` runs `accu-tracker monthly --yes --publish`). The WA service or an offsets fault must never hold that publish. Two facts about `run_monthly` matter: it stops at the first failing step, and it returns early with "no change" when the register and boundaries are unchanged.

Behaviour to build:

- A flag `--offsets`, off by default. The unit file is not edited in this story, so the timer run is unchanged until Jarrod approves enabling it.
- With the flag, the offsets steps run after every ACCU step, after export and upload when `--publish` is given, and after the ACCU build marker is written. They also run when the ACCU side reports no change. Steps in order: ingest offsets, curate offsets, load offsets, replay the offset history, `dbt build` restricted to the tag `offsets`.
- A failure in an offsets step skips the remaining offsets steps, prints which step failed, and exits with a code different from an ACCU failure. The ACCU outputs of that run stand.
- The ACCU steps do not depend on offsets data: the ACCU load and the ACCU `dbt build` of the monthly run neither read the offsets files nor build the models tagged `offsets`, whether or not the flag is given. A broken offsets file from an earlier month must not stop the ACCU steps.
- When the ingest stores nothing new and the offsets tables are already built for the latest snapshot, the later offsets steps are skipped with one line saying so.

`--yes` covers the offsets download as it does the others. Standing rules: tests use no network and install nothing; docs and messages are flat factual prose with no em dashes.

## Acceptance Criteria

- [ ] `accu-tracker monthly --help` lists `--offsets`; without the flag a test with recording steps and a recording fetch shows no offsets step runs and no request goes to `public-services.slip.wa.gov.au`
- [ ] With the flag and `--publish`, a test with recording steps asserts the order: every ACCU step, export, upload, the build marker, then the five offsets steps
- [ ] With the flag and an unchanged register and boundaries, the offsets steps still run; a test asserts it
- [ ] When any offsets step raises, the later offsets steps do not run, the ACCU build marker has already been written, the output names the failed step, and the exit code is non-zero and different from the code of an ACCU step failure
- [ ] When the offsets ingest fails (the fetch raises, or the count does not match), no folder is added under `raw/offsets/` and the offsets tables in DuckDB are unchanged
- [ ] On a fixture data root holding a corrupt file under `curated/offsets/rows/`, the real ACCU load step and ACCU `dbt build` step from `default_steps` both succeed, with and without `--offsets`
- [ ] A second run with identical service content adds no snapshot folder and prints one line saying the offsets are unchanged
- [ ] `git diff` shows no change under `system/`
- [ ] `README.md` and `AGENTS.md` describe `--offsets`, the order of the steps and the exit code of an offsets failure

## Implementation Plan

## Story st-e8d2: offsets steps in `accu-tracker monthly` behind `--offsets`

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-e8d2` (branch `story/st-e8d2`, clean at 32fa4d4).

### Pointers checked against the code

- `src/accu_tracker/monthly.py`: `MonthlySteps`, `publish_steps`, `default_steps`, `_step`, `_read_marker`/`_write_marker`, `run_monthly` exist as the story says. `run_monthly` stops at the first failing step (it raises `MonthlyError`, and `cli.main` maps that to exit 1). It returns 0 early with the "no change" line. The ACCU load step calls `load.load_all`, which calls `load_tables`. That function loads all eight raw tables, the four offsets tables included, in one transaction. So a corrupt `curated/offsets/rows/*.parquet` fails the ACCU load today. The ACCU build step calls `snapshots.build`, which runs a plain `dbt build`. That builds every offsets model, so the ACCU build needs the `raw.offsets_*` tables.
- `src/accu_tracker/snapshots.py`: `build`, `snapshot_all` and `snapshot_offsets` exist. `snapshot_all` runs only `+stg_register_tracked` and `snap_project`.
- dbt: every offsets model, the snapshot `snap_offset`, the singular tests and the generic tests are already tagged `offsets`. `tests/test_offsets_staging.py::test_every_offsets_node_is_tagged_and_selected_by_the_tag` enforces this. I ran `dbt ls --exclude tag:offsets --resource-type model snapshot` here and it lists no offsets model, snapshot or test, only the 4 offsets sources, which are never built. No ACCU model refs an offsets node. `fct_offset_accu_overlap` refs `fct_project_area` and `raw.boundaries`, and it already works when built with `--select tag:offsets` alone.
- `offsets.ingest_offsets` already refuses a count mismatch before any write. `_get` wraps OSError and HTTPException in ValueError. Storage goes through a hidden temp folder and a rename, so a failed fetch leaves no folder. A probe on `tests/offsets_service.FakeService.sliced()` confirmed that ingest at page size 500, curate and the overlap all work, that a rerun returns `created=False` with no new folder, and that `count=99` raises with no folder added.
- `system/accu-tracker.service` runs `accu-tracker monthly --yes --publish`. `tests/test_system_units.py` already asserts that ExecStart ends with that string. Nothing under `system/` is edited, and `system/README.md` is not edited either.
- Exit codes in use are 1 (error, including an ACCU monthly failure), 2 (refusal) and 3 (s2 cap). An offsets failure gets **4**.

### Design decisions (made here, applied in the tasks)

1. **Load split.** `accu_tracker.load` gains `load_accu_tables(paths)` (register_snapshots, boundaries, cea, vegetation_trend) and `load_offsets_tables(paths)` (offsets_rows, offset_geometry, offset_accu_overlap, offset_vegetation_trend). Each runs in its own transaction and rolls back on failure. `load_tables` and `load_all` keep their current behaviour, because many tests and `accu-tracker load` depend on them. The monthly ACCU load step uses `load_accu_tables`, and the offsets load step uses `load_offsets_tables`.
2. **Build selection.** `snapshots.build` gains `select: Sequence[str] = ()` and `exclude: Sequence[str] = ()`, plus a constant `OFFSETS_SELECTOR = "tag:offsets"`. The monthly ACCU build runs `dbt build --exclude tag:offsets`, and the offsets build runs `dbt build --select tag:offsets`. The CLI `accu-tracker dbt build` stays a full build. One consequence: without `--offsets`, the monthly run no longer refreshes the offsets raw tables or models. Before this story it refreshed them as a side effect. The README states this.
3. **Offsets steps.** A new dataclass `OffsetsSteps(ingest, curate, load, history, dbt_build)` goes in `MonthlySteps.offsets` (default `None`), set by `default_steps(..., offsets=True)`. The step names, printed and used in failure messages, are `ingest offsets`, `curate offsets`, `load offsets`, `dbt snapshot-offsets`, `dbt build offsets`. The curate step curates every raw offsets snapshot that lacks its rows or geometry parquet, then always rewrites `curated/offset_accu_overlap.parquet`, because the overlap depends on the latest boundaries.
4. **Order.** `run_monthly` runs the ACCU part as it does today: ingest, downstream steps, warned lines, post_build (export and upload), `record build` marker, `monthly: done`. If nothing changed, the ACCU part prints the no-change line instead. The offsets part runs only when `steps.offsets` is set, and it runs in both of those cases.
5. **Skip rule.** A new marker, `<data root>/manifest/monthly-offsets-build.json`, holds `{"offsets": <latest raw offsets as_of>, "register": <ACCU state register>, "boundaries": <ACCU state boundaries>}`. It is written only after `dbt build offsets` succeeds. The later offsets steps are skipped, with one line `monthly: offsets unchanged: snapshot <as_of> is already built; skipped the later offsets steps`, when all of these hold:
   - the ingest returned `created=False`;
   - the rows and geometry parquet exist for the latest snapshot;
   - the marker equals the state.

   Including the ACCU as_of values keeps the offsets marts that join ACCU tables (`fct_offset_accu_overlap`) from going stale after a boundaries or register change.
6. **Failure.** Any offsets step error, the marker write included, is caught inside the offsets part. It prints `monthly: offsets failed, later offsets steps skipped: <step name>: <error>` through `out` and returns `OFFSETS_FAILED_EXIT = 4`. No ACCU output is rolled back. An ACCU failure still raises `MonthlyError`, so the CLI exits 1 and no offsets step runs.
7. **CLI.** `monthly --offsets` (store_true) is passed as `offsets=args.offsets`. `--yes` is still required (exit 2 without it).

### Steps

1. Task T1: load split and build selection. Files: `src/accu_tracker/load.py`, `src/accu_tracker/snapshots.py`, new test file `tests/test_load_split.py`, `tests/test_snapshots.py`. Tests:
   - `load_accu_tables` succeeds on a fixture root whose `curated/offsets/rows/` and `geometry/` files and `curated/offset_accu_overlap.parquet` are corrupt, while `load_tables` fails on the same root. This proves the ACCU load reads no offsets file.
   - `load_accu_tables` leaves existing `raw.offsets_*` rows untouched.
   - `load_offsets_tables` loads only the four offsets tables, matches the counts from `load_tables`, and rolls back on a bad file.
   - `build` passes exactly `["build"]`, `["build","--exclude","tag:offsets"]` or `["build","--select","tag:offsets"]` to `run_dbt`.
   - A real `dbt ls --exclude tag:offsets` holds no model, snapshot or test named or tagged offset.
2. Task T3, in parallel with T1: docs. Files: `README.md`, `AGENTS.md`, `docs/research/framework-findings.md` (one `| st-e8d2 |` row after the `| st-bb79 |` row), `tests/test_offsets_docs.py`. The docs tests assert that README and AGENTS name `--offsets`, the exact step sequence `ingest offsets, curate offsets, load offsets, dbt snapshot-offsets, dbt build offsets`, and `exits 4`. README also has to name `exits 1`, `--exclude tag:offsets`, `--select tag:offsets` and `monthly-offsets-build.json`. Findings must have exactly one st-e8d2 row naming `--offsets`, and the existing em dash test must still pass.
3. Task T2, after T1: monthly and CLI. Files: `src/accu_tracker/monthly.py`, `src/accu_tracker/cli.py`, `tests/test_monthly.py`, new test file `tests/test_monthly_offsets.py`. Fast recording tests in `tests/test_monthly.py`:
   - `monthly --help` lists `--offsets`.
   - Through `cli.main` with a wrapped real `default_steps` and a recording fetch: without the flag, no offsets step runs and no URL goes to `public-services.slip.wa.gov.au`. With the flag, that host is requested, so the check can fail.
   - The order is every ACCU step, export, upload, the build marker, then the five offsets steps.
   - The offsets steps still run when the ACCU side reports no change.
   - Parametrized over the five steps: a failure stops the later offsets steps, the ACCU marker exists, the offsets marker does not, a line names the step, and the CLI exits 4, against 1 for an ACCU failure.
   - The skip rule fires only when all three conditions hold.
   - Warned offsets tests are listed.
   - `default_steps` wiring: the ACCU build gets `exclude=("tag:offsets",)`, the offsets build gets `select=("tag:offsets",)`, the ACCU load calls `load_accu_tables`, and `offsets=None` without the flag.
   - The unit file has no `--offsets`.
   - The existing test that monkeypatches `monthly.build` with a lambda is updated to accept the new keyword.

   Real-step tests in `tests/test_monthly_offsets.py`:
   - With a corrupt `curated/offsets/rows/` file, the real ACCU load, dbt snapshot-all and dbt build from `default_steps` succeed with and without `offsets=True`, and leave no `raw.offsets_rows` table and no `marts.dim_offset` table.
   - On a copy of `offsets_warehouse`, an offsets ingest whose fetch raises or whose count mismatches adds no entry under `raw/offsets/`, leaves `raw.offsets_rows`, `raw.offset_geometry` and `marts.dim_offset` unchanged, and returns 4.
   - On a copy of `warehouse` with real offsets steps and `FakeService.sliced()`: the first run builds `marts.dim_offset` and writes the offsets marker. A second run with identical content adds no folder and prints exactly one `offsets unchanged` line, with no `monthly: curate offsets` line.
4. Gate, run in the worktree with the accu-tracker env: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Then check that `git diff --stat main -- system/` is empty.

### Out of scope

- Editing `system/` or `docs/ops-log.md`.
- Enabling the flag on luminosity, which needs Jarrod's approval.
- Running NDVI in the monthly run.
- Changing the `accu-tracker load` and `accu-tracker dbt build` CLI commands.

## Implementation Notes

- 2026-11-15T18:45:54.678Z: Build-flow batch 0 (T1 load split and dbt selectors, T3 docs) implemented in the worktree; review blocked only on the docs landing before the monthly code, which batch 1 (T2) adds on the same branch. Relaunching from batch 1.
- 2026-11-15T19:31:24.820Z: Build-flow done: batch 1 (T2 monthly --offsets in monthly.py and cli.py, tests in test_monthly.py and test_monthly_offsets.py) reviewed clean. Final verification: ruff check clean, ruff format clean, mypy clean, pytest 1335 passed, 1 skipped.
