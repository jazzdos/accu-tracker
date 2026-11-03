---
id: st-dceb
title: Add the accu-tracker monthly command
type: feature
epic: st-82cd
priority: P1
depends_on: [st-9bba]
touches: [README.md, src/accu_tracker/cli.py, src/accu_tracker/monthly.py, tests/test_cli.py, tests/test_monthly.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 2: `accu-tracker monthly --yes` runs the whole refresh for the systemd timer. Order: ingest register; fetch the CKAN package metadata and ingest boundaries only if the resource's `last_modified` date differs from the latest boundaries snapshot's `as_of`; curate boundaries (only when a new boundaries snapshot was written); load; `dbt snapshot-all`; `dbt build`. If neither ingest wrote a new snapshot, the run prints a no-change line and stops with exit 0. Any failing step stops the run with a non-zero exit, which fires the Discord `OnFailure` alert. Without `--yes` it refuses with `METERED_MESSAGE` and fetches nothing.

Milestone 3 later adds export and upload after `dbt build` behind a flag (separate story); leave a clear seam for those steps.

Pointers: `src/accu_tracker/cli.py` (`build_parser`, `_ingest`, `_curate`, `_load`, `_dbt`, `METERED_MESSAGE`), `ingest.py` (`CKAN_PACKAGE_URL`, `boundaries_resource`, the `ckan-package-show.json` sidecar), `snapshots.py` (`snapshot_all`, `build`). Steps must be injectable or patchable so tests run offline without dbt.

## Acceptance Criteria

- [ ] `accu-tracker monthly` without `--yes` exits non-zero, prints the metered-connection message and makes no fetch call (pytest).
- [ ] When the register bytes match the latest snapshot and CKAN `last_modified` matches the latest boundaries `as_of`, `monthly --yes` writes no snapshot, does not download the boundaries zip, calls none of curate, load or dbt, prints a no-change line and exits 0 (pytest with recorded calls).
- [ ] When only the register changed, the recorded step order is ingest register, load, dbt snapshot-all, dbt build, and the boundaries zip is not downloaded (pytest).
- [ ] When CKAN `last_modified` changed, the boundaries zip is downloaded and curate runs before load (pytest).
- [ ] A step that raises stops the run: no later step is called and the exit code is non-zero (pytest).
- [ ] `README.md` documents `accu-tracker monthly --yes`.

## Implementation Notes

- 2026-11-03T03:10:43.712Z: Run rules (Jarrod, 2026-11-03, cloud batch): offline only. Tests use injected or patched steps and fake fetches; make no real download, no CKAN or CER request, and no 'accu-tracker monthly --yes' or other --yes run outside tests. Do not touch src/accu_tracker/load_units.py, cea.py or anything for st-ea98 or st-db11. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree.

## Implementation Plan

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-dceb, branch story/st-dceb, HEAD 21c447b)

- All story pointers are real: `cli.py` has `build_parser`, `_ingest`, `_curate`, `_load`, `_dbt`, `METERED_MESSAGE`, and `main` catches `(DbtError, ValueError, FileNotFoundError, FileExistsError)` -> exit 1. `ingest.py` has `CKAN_PACKAGE_URL`, `boundaries_resource`, `ingest_register`/`ingest_boundaries` (take `fetch=` and return `Snapshot(dataset, as_of, path, checksum, created)`; `created=False` means the bytes matched an existing snapshot). `snapshots.py` has `snapshot_all(paths, project_dir=)` and `build(paths, project_dir=)`. `Paths.boundary_snapshots()` returns `(as_of, zip_path)` oldest first.
- `src/accu_tracker/monthly.py`, `tests/test_monthly.py` do not exist yet; `monthly` appears only in `system/` units/README, which already call `accu-tracker monthly --yes` (no change needed there).
- `ingest_boundaries(fetch=...)` itself GETs `CKAN_PACKAGE_URL` and then the zip. The monthly command must read the package metadata first to decide, so it passes ingest a fetch wrapper that caches the CKAN package response (one CKAN request per run, not two). The as_of that ingest would assign is `(resource["last_modified"] or resource["metadata_modified"])[:10]`; the monthly comparison uses the same expression so a null `last_modified` cannot cause a mismatch loop. If both are null, treat as changed.
- The systemd service has no WorkingDirectory, so the default `--sources data/SOURCES.md` would resolve against the home directory. `monthly` therefore defaults `--sources` to `SOURCES_MD = Path(__file__).resolve().parents[2] / "data" / "SOURCES.md"` (same pattern as `snapshots.PROJECT_DIR`). Only touched on new dataset or changed terms (existing fetchlog behaviour).
- Environment: run everything as `conda run -n accu-tracker <cmd>` from the worktree. No dbt, network or `--yes` run outside tests: tests inject fake steps and a fake fetch. Do not touch `load_units.py`, `cea.py`, or anything for st-ea98/st-db11. Framework-findings: add an entry to `docs/research/framework-findings.md` only if a real framework touchpoint occurs (none expected).

## Design

`src/accu_tracker/monthly.py`:
- `SOURCES_MD`, `class MonthlyError(RuntimeError)` (message names the failed step).
- `@dataclass(frozen=True) class MonthlySteps` with callables: `ingest_register(fetch) -> Snapshot`, `ingest_boundaries(fetch) -> Snapshot`, `curate_boundaries(snapshot) -> None`, `load() -> None`, `dbt_snapshot_all() -> None`, `dbt_build() -> None`, and the Milestone-3 seam `post_build: tuple[tuple[str, Callable[[], None]], ...] = ()` (named steps run after dbt build, same stop-on-failure handling; a comment says export/upload attach here behind a flag in a later story).
- `default_steps(paths, *, sources_md, project_dir) -> MonthlySteps` wiring the real `ingest_register`/`ingest_boundaries` (with `sources_md`), `curate(snapshot.path, snapshot.as_of, paths.boundaries_parquet(snapshot.as_of))`, `load_all(paths)`, `snapshot_all`, `build`.
- `run_monthly(paths, *, fetch, steps, out=print) -> int`. Flow, each step through a helper that records nothing itself but wraps any `Exception` into `MonthlyError(f"{name}: {exc}")` (raise `from exc`) so later steps never run:
  1. `ingest register` -> `register` snapshot.
  2. `ckan metadata`: cached fetch of `CKAN_PACKAGE_URL`, `boundaries_resource(json.loads(bytes))`, remote date = `(last_modified or metadata_modified or "")[:10]`; latest = last `paths.boundary_snapshots()` as_of or None; changed = remote == "" or remote != latest.
  3. if changed: `ingest boundaries` (using the same cached fetch so the package is not re-requested) -> snapshot.
  4. if neither snapshot has `created`: `out("no change: ...")`, return 0 without curate/load/dbt.
  5. if boundaries snapshot created: `curate boundaries`.
  6. `load`, `dbt snapshot-all`, `dbt build`, then each `post_build` step; `out("monthly: done")`; return 0.

`src/accu_tracker/cli.py`: add `monthly` subparser (`--yes`, `--sources` default `SOURCES_MD`, `--project-dir` default `PROJECT_DIR`), `_monthly(args, paths)`: without `--yes` print `METERED_MESSAGE` to stderr and return 2 before anything else (no fetch object used); with `--yes` call `run_monthly(paths, fetch=http_fetch, steps=default_steps(...))`. Add `MonthlyError` to the `except` tuple in `main` (prints `error: ...`, exit 1). Dispatch `if args.group == "monthly"` before the `_s2` fallthrough.

`README.md`: add `accu-tracker monthly --yes` to the Quick start block and a short paragraph (order of steps, boundaries only refetched when CKAN last_modified differs from latest boundaries as_of, no-change line and exit 0, any failure stops with non-zero exit, refuses without `--yes`, `--sources` default).

## Tests (all offline)

`tests/test_monthly.py` builds a `Recorder` that returns fake `MonthlySteps` appending step names to a list and returning `Snapshot` objects (`created` configurable), plus a fake fetch that records URLs and serves a CKAN package JSON via `accu_tracker.ingest.CKAN_PACKAGE_URL` with a configurable `last_modified`. Boundary state is set by writing `raw/boundaries/<as_of>/accu_projectareas.zip` in `tmp_path` (a `Paths(root=tmp_path)`).
- `test_no_change_stops_with_exit_0`: register unchanged and CKAN date equals latest boundaries as_of: calls == ["ingest register"], fetch URLs == [CKAN_PACKAGE_URL] only (no zip), stdout has the no-change line, return 0. Proves AC 2.
- `test_register_only_change_order`: register created, CKAN date matches: calls == ingest register, load, dbt snapshot-all, dbt build; zip URL never fetched. AC 3.
- `test_boundaries_change_curates_before_load`: CKAN date differs: calls == ingest register, ingest boundaries, curate boundaries, load, dbt snapshot-all, dbt build (index of curate < index of load); the boundaries step receives the cached fetch so CKAN is requested once. AC 4. Also a case where the register is unchanged but boundaries changed still runs the rest.
- `test_boundaries_ingest_deduped_means_no_curate`: boundaries ingest returns `created=False`, register unchanged -> no-change exit 0.
- `test_null_last_modified_uses_metadata_modified` and `test_missing_dates_counts_as_changed`.
- `test_failing_step_stops_the_run` (parametrised over every step incl. a post_build step): that step raises, `MonthlyError` is raised naming it, no later step recorded. AC 5.
- `test_post_build_steps_run_after_dbt_build`: seam order.
- A wiring test that `default_steps(...)` returns callables without calling them (no network/dbt).

`tests/test_cli.py` additions: `test_monthly_refuses_without_yes` (monkeypatch `accu_tracker.cli.http_fetch` and `accu_tracker.cli.run_monthly` to raise AssertionError if called; `main(["--data-root", tmp, "monthly"])` == 2, stderr contains "metered"; AC 1); `test_monthly_with_yes_runs_the_pipeline` (monkeypatch `cli.run_monthly` with a recorder, assert exit 0 and that it received `http_fetch`); `test_monthly_failure_exits_nonzero` (monkeypatched `run_monthly` raises `MonthlyError`, exit 1, stderr has "error:").

Verification (one command per line, from the worktree): `conda run -n accu-tracker ruff check src tests notebooks`; `conda run -n accu-tracker ruff format --check src tests notebooks`; `conda run -n accu-tracker mypy src`; `conda run -n accu-tracker pytest -q`. Commit message prefix `story st-dceb:`. Files outside `touches`: none expected.
