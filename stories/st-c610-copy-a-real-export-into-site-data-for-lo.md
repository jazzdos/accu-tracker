---
id: st-c610
title: Copy a real export into site/data for local preview
type: chore
epic: st-7690
priority: P1
depends_on: []
touches: [AGENTS.md, site/README.md, src/accu_tracker/cli.py, src/accu_tracker/preview.py, tests/test_preview_data.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 1 of the offsets page v2 epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md`, section 7). Every later page story needs to be checked in a browser against real data, not only the 5-offset fixture. Today `site/README.md` "Local preview" builds fixture data with `python -m tests.test_site site/data`, and that fixture export has no offsets entries, so `offsets.html` shows the not-published message.

Add a documented way to fill the gitignored `site/data/` from a real export: copy `manifest.json` and only the files it lists from an export folder (`<data root>/reports/export/` on luminosity, where the data root is `/mnt/data/accu-tracker`) to a local folder. The step 1 check on 2026-11-19 did this by hand in a scratch folder. Copy only what the manifest names; the export folder holds older versioned files too. Do not list the luminosity reports folder (it holds hundreds of `*_bytes_*.csv` files); read the manifest and fetch the named files. The export carries only published fields, so nothing withheld reaches the local copy. Nothing is committed under `site/data/`.

Suggested shape: a small Python helper (for example `accu-tracker site preview-data --from <dir> --to site/data`) that validates the manifest (`format_version` 1, safe file names as `site/offsets.js` checks) and copies the listed files, with the `rsync`/`scp` step from luminosity documented in `site/README.md`. The planner may choose another shape that meets the criteria.

## Acceptance Criteria

- [ ] A command copies `manifest.json` and exactly the files its `files` entries name from a source folder to a target folder, and refuses (non-zero exit, message) a manifest whose `format_version` is not 1 or that names a file outside the safe-name pattern
- [ ] A test builds the fixture export in a temp data root, runs the command into a temp target, and asserts the target holds the manifest plus exactly the listed files
- [ ] `site/README.md` "Local preview" documents fetching the latest export from luminosity and serving it with `python -m http.server 8000 --bind 127.0.0.1 --directory site`, naming `/mnt/data/accu-tracker/reports/export/` and warning not to list that folder
- [ ] `git check-ignore site/data/manifest.json` succeeds (the target stays untracked)
- [ ] pytest -q passes

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-c610)

- `site/data/` is already gitignored (`.gitignore:84`); `git check-ignore site/data/manifest.json` succeeds today, and `tests/test_site.py::test_local_config_and_preview_data_are_gitignored` already pins it. No change needed for that criterion.
- Manifest shape: `export.run_export` writes `{"format_version": 1 (export.FORMAT_VERSION), "generated_at", "as_of", "files": {logical: {"file": "<stem>-<sha8>.<ext>", "sha256", ...}}, "skipped"}`.
- The safe-name pattern in `site/offsets.js` line 25 is `const SAFE_FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;`, plus a `file.includes("..")` rejection (line 155). `format_version` is checked against 1 (line 168).
- `src/accu_tracker/upload.py::_validate` is the existing precedent (bare-name check, `UploadError(ValueError)`); `cli.main` already turns `ValueError`/`FileNotFoundError` into `error: ...` on stderr and exit 1.
- `tests/test_site.py` already has `export_fixture(warehouse, work)` (runs `run_export` on a copy of the curated fixture boundaries) and a `copy_export` helper that does the same copy as this story. `python -m tests.test_site site/data` stays as the offline fixture preview. The fixture export has no offsets entries.
- CLI structure: `build_parser()` in `src/accu_tracker/cli.py` uses `groups = parser.add_subparsers(dest="group")`; `main()` dispatches by `args.group` and falls through to `_s2` for unknown groups, so a new `site` group needs an explicit `if args.group == "site"` branch before the fall-through.
- `warehouse` is a session fixture in `tests/conftest.py`.

## Design decision

A small Python helper, as the story suggests: `accu-tracker site preview-data --from <dir> --to site/data`. It makes no network call and needs no `--yes`. It validates everything before writing anything, then copies the files the manifest names and `manifest.json` last (the same order as upload). It never lists the source folder and never deletes anything in the target. Nothing is committed under `site/data/`. The README documents the luminosity fetch (read `manifest.json` over ssh, then `rsync --files-from` with exactly the names in it, so the remote folder is never listed).

## Steps

1. New `src/accu_tracker/preview.py` (module docstring: local preview data from a real export; copies `manifest.json` and only the files it names).
   - `SAFE_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")`, identical to `offsets.js`.
   - `class PreviewDataError(ValueError)`.
   - `def copy_preview_data(source: Path, target: Path) -> list[str]`: returns the copied file names, manifest last.
     - Read `source/manifest.json`; missing file or invalid JSON raises `PreviewDataError`.
     - The manifest must be a dict whose `format_version` is exactly the int 1 (`type(v) is int and v == 1`, so JSON `true`, `"1"` and `1.0` are refused). Use `FORMAT_VERSION` from `accu_tracker.export` for the constant.
     - `files` must be a non-empty dict. Each entry must be a dict whose `file` is a str matching `SAFE_FILE_NAME` and not containing `..`, and `source/<file>` must be a regular file. Messages name the logical entry and the offending value.
     - Refuse if `source.resolve() == target.resolve()`.
     - Only after all checks pass: `target.mkdir(parents=True, exist_ok=True)`, `shutil.copy2` each distinct listed file, then `manifest.json` last. Nothing is created in the target on a refusal.
2. `src/accu_tracker/cli.py`:
   - `from accu_tracker import ..., preview` and add the group `site` with sub-command `preview-data` (`--from` with `dest="source"`, `type=Path`, required; `--to` with `type=Path`, default `Path("site/data")`). Help text says it copies only what the manifest names.
   - `_site(args, paths) -> int` calls `preview.copy_preview_data`, prints `copied <n> files and manifest.json to <target>`, returns 0.
   - Dispatch with `if args.group == "site": return _site(args, paths)` before the `_s2` fall-through.
   - `main` already maps `ValueError` to exit 1 with `error: <message>` on stderr, so `PreviewDataError` needs no extra handling.
   - Add one line to the module docstring.
3. New `tests/test_preview_data.py`.
   - Session fixture `fixture_export(warehouse, tmp_path_factory)` calls `tests.test_site.export_fixture(warehouse, tmp_path_factory.mktemp("preview-export"))`.
   - `test_preview_data_copies_manifest_and_exactly_the_listed_files`: add stray files to a copy of the export folder (`summary-deadbeef.json`, `old_bytes_1.csv`). Run `main(["site","preview-data","--from",src,"--to",tmp/"data"])`. Assert exit 0, and that the set of names in the target equals `{"manifest.json"} | {entry["file"] for entry in manifest["files"].values()}`. Assert byte equality for every file and that the stray files are absent. Proves: criteria 1 and 2, and that the fixture export builds in a temp data root.
   - Parametrised refusal tests on a tiny hand-built source folder (no warehouse): `format_version` 2, `"1"`, `true`, missing; `files` missing or empty; unsafe `file` names (`../x.json`, `a/b.json`, `a\b.json`, `.hidden.json`, `a b.json`, `..`, empty string, non-string); a listed file missing from the source; manifest missing; manifest not JSON; `--from` equal to `--to`. Each asserts exit code 1, `error:` in stderr, and that the target folder does not exist or holds no files. Proves the refusal criterion, and that nothing is half-copied.
   - `test_safe_name_pattern_matches_offsets_js`: regex-extract `const SAFE_FILE_NAME = /(.+)/;` from `site/offsets.js` and assert it equals `preview.SAFE_FILE_NAME.pattern`. Proves the two validators cannot drift.
   - `test_preview_target_stays_untracked`: `git check-ignore -q site/data/manifest.json` run from the repo root via `subprocess` exits 0 (skip if git is missing). Proves the gitignore criterion directly.
4. `site/README.md` "Local preview": keep the existing fixture block (`python -m tests.test_site site/data`; the existing test `test_readme_gives_the_local_preview_command` needs that string). Add a "Real data" subsection that documents the following.
   - The export folder on luminosity is `/mnt/data/accu-tracker/reports/export/`. WARNING: do not list that folder (`ls`, `rsync` without `--files-from`, a glob); the reports tree holds hundreds of `*_bytes_*.csv` files and the export folder holds older versioned files. Fetch only what the manifest names. `luminosity.local` is the LAN fallback if Tailscale is down.
   - Commands (from the repo root, conda env active):
     ```
     EXPORT="$(mktemp -d)"
     scp luminosity:/mnt/data/accu-tracker/reports/export/manifest.json "$EXPORT/manifest.json"
     python -c "import json,sys; print(*[e['file'] for e in json.load(open(sys.argv[1]))['files'].values()], sep='\n')" "$EXPORT/manifest.json" \
       | rsync -av --files-from=- luminosity:/mnt/data/accu-tracker/reports/export/ "$EXPORT/"
     accu-tracker site preview-data --from "$EXPORT" --to site/data
     python -m http.server 8000 --bind 127.0.0.1 --directory site
     ```
   - The command validates `format_version` 1 and safe file names, copies the manifest and exactly the files it names, refuses with exit 1 otherwise, and never deletes older files already in `site/data/` (clear the folder first for an exact copy).
   - The export carries only published fields, so nothing withheld reaches the local copy; `site/data/` is gitignored and nothing under it is committed; then open `http://127.0.0.1:8000/offsets.html`.
   - Edit the sentence "The fixture preview data has no offsets entries..." so it says only the fixture preview shows the not-published message and the real-data steps fill the offsets page.
5. Other docs: add `preview` to the `src/accu_tracker/` module list in `AGENTS.md` Layout. Add the command to any README command list only if one exists. No ops-log entry is needed (nothing on luminosity changes; the fetch is read-only) and no `framework-findings.md` row, since no geoframe touchpoint occurs.
6. README test, added to `tests/test_preview_data.py`: `site/README.md` contains `accu-tracker site preview-data`, `/mnt/data/accu-tracker/reports/export/`, `python -m http.server 8000 --bind 127.0.0.1 --directory site`, `--files-from` and a warning sentence matching `do not list`. Proves the documentation criterion.
7. Verify in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks` (run `ruff format` on the new files if needed), `mypy src`, `pytest -q`. All must be green.

## Implementation Notes

- 2026-11-19T11:12:16.665Z: build-flow done: ruff, mypy clean; pytest 1515 passed, 1 skipped. Committed 4cd5887.
