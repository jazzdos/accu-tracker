---
id: st-1900
title: "Inspect one CEA zip for format, CRS, fields and licence"
type: spike
epic: st-674b
priority: P1
depends_on: []
touches: [.gitignore, data/SOURCES.md, docs/plans/2026-10-30-stage-2-design.md, docs/research/2026-10-30-cea-zip-format.md, docs/research/framework-findings.md, tests/fixtures/README.md, tests/fixtures/cea/EOP100754_CEA.zip, tests/fixtures/cea/build_cea_fixture.py, tests/test_cea_fixture.py, tests/test_cea_note.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3 lists two unverified facts that the CEA work depends on: the file format inside the CER Carbon Estimation Area (CEA) zips, and the CEA licence. Answer both on one zip before CEA ingest is written.

The zips are linked from the register column "Carbon Estimation Area mapping file URL" (`cea_mapping_file_url` in `src/accu_tracker/schema.py`), with URLs of the form `https://cer.gov.au/sites/default/files/projectFiles/<ID>_CEA.zip`. Pick one from the 191-project WA subset (the `STATES` and `FAMILIES` filters in `src/accu_tracker/s2_trend.py`). Fetch it once (Jarrod approved this single download at board time) into the data root under `raw/cea-spike/`, never into the repo. Read it with pyogrio; record format, member files, layer count, CRS (from the `.prj` or equivalent), field names and types, feature count, geometry type and validity. Find the licence on the CER site (copyright or disclaimer page covering project files) and record the URL and wording, plus whether derived outputs may be published (`redistribute_public`).

Output: `docs/research/2026-10-30-cea-zip-format.md` and a synthetic fixture zip under `tests/fixtures/cea/` with the same format, CRS and field schema but invented geometries (two small polygons, one deliberately outside a fixture project area), built by a script committed beside it.

## Acceptance Criteria

- [ ] `docs/research/2026-10-30-cea-zip-format.md` records the source URL, fetch date, SHA-256, format and member files, CRS with EPSG code, field names and types, feature count, geometry type and validity count.
- [ ] The note records the licence URL, the quoted licence wording, and a `redistribute_public` value with the reason.
- [ ] `tests/fixtures/cea/` holds a fixture zip and the script that builds it; rerunning the script reproduces the zip's SHA-256.
- [ ] `pyogrio.read_info` on the fixture zip reports the same CRS, geometry type and field names as the note (pytest).
- [ ] No real CEA file is committed (`git ls-files tests/fixtures/cea` lists only the synthetic zip and its script).

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-1900)

- `cea_mapping_file_url` is in `src/accu_tracker/schema.py` (register header "Carbon Estimation Area mapping file URL"). `STATES`/`FAMILIES` are in `src/accu_tracker/s2_trend.py:38-39`. The real register snapshot is `~/data/accu-tracker/raw/register/2026-10-20/accu-scheme-project-register.csv` (108 WA rows have a CEA URL). `~/data/accu-tracker/curated/accu.duckdb` exists, so subset membership can be checked read-only. `~/data/accu-tracker/raw/cea-spike/` does not exist yet.
- Fixture register `tests/fixtures/register_2026-10-20.csv` has CEA URLs only for EOP100636, EOP100638, EOP100702, EOP100754, EOP100974, EOP101147, EOP101162, ERF101339. Only EOP100754 and ERF101339 also have a fixture boundary in `tests/fixtures/boundaries_2026-09-17.csv` (EPSG:7844, MULTIPOLYGON parcels). EOP100754 is the planned spike zip so the fixture project and the real sample coincide. Its boundary is a multipolygon spread from lon 116.2 to 119.0, so the "inside" CEA square must sit inside one parcel part, not at the multipolygon bounds.
- `.gitignore` ignores `*.zip`, `*.shp`, `*.dbf`, `*.prj`, `*.gpkg` (verified with `git check-ignore`). The fixture zip cannot be committed until a `!tests/fixtures/cea/*.zip` negation is added. This is also a framework finding (template `_gitignore` hides fixtures).
- `tests/fixtures/make_fixture.py` and `tests/fixture_root.py` show the conventions: pyogrio and geopandas, `python -I` script docstring, ruff line length 100 over `src tests notebooks`, mypy over `src` only. pytest collects `test_*.py` only, so a builder script in `tests/fixtures/cea/` is not collected.
- AGENTS.md rules that apply: every dataset gets a `data/SOURCES.md` row in the commit that first uses it (the spike zip is used, so it needs one); every framework touchpoint goes in `docs/research/framework-findings.md` in the same task; agents never install packages; nothing downloads without approval (only the single approved CEA zip, plus small HTML licence pages needed to quote the licence).
- Gotcha for byte-reproducibility: GDAL writes the current date into the DBF header (bytes 1-3), so a shapefile-based fixture must be normalised or the SHA-256 changes daily. A GeoPackage embeds timestamps. The builder must write zip members sorted with fixed `ZipInfo` timestamps, mode and compression, and should write `.prj` and `.cpg` from constants to limit GDAL-version drift.
- The format is unknown until the zip is read (that is the spike), so the fixture task depends on the note. Hence two sequential batches.

## Steps

1. (Batch 1, task st-1900-a) Spike. Confirm EOP100754 is in the 191-project subset (read-only DuckDB query equal to `load_subset`'s). HEAD the URL for size. Fetch once with curl into `~/data/accu-tracker/raw/cea-spike/EOP100754/` and record fetch date and SHA-256. Extract into a separate empty folder. Inspect with pyogrio under `python -I` from a scratch script outside the data folder. Find the CER licence wording. Write `docs/research/2026-10-30-cea-zip-format.md`, add the `data/SOURCES.md` row via `accu_tracker.sources.upsert`, append rows to `docs/research/framework-findings.md`. Proves: AC 1 and AC 2 by a pytest that checks the note contains the required headings and values (`tests/test_cea_note.py`).
2. (Batch 2, task st-1900-b) Fixture. Add `!tests/fixtures/cea/*.zip` to `.gitignore`. Write `tests/fixtures/cea/build_cea_fixture.py`, deterministic, mirroring the format, CRS, layer name, field names/types and geometry type from the note, with two invented small polygons (one inside a single EOP100754 fixture parcel, one clearly outside every parcel). Build `tests/fixtures/cea/EOP100754_CEA.zip`. Write `tests/test_cea_fixture.py`. Update `tests/fixtures/README.md` and the `data/SOURCES.md` fixture note. Proves: AC 3, 4, 5.
3. Gate after each batch (one command per line): `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`, run in the `accu-tracker` conda env. Commit.

## What each test proves

- `tests/test_cea_note.py::test_note_records_required_facts`: the note exists and contains the source URL, a 64-hex SHA-256, an EPSG code, field table, feature count, geometry type, validity count, licence URL, quoted wording and a `redistribute_public` value of `true` or `false` with a reason (AC 1, 2).
- `tests/test_cea_fixture.py::test_read_info_matches_note`: `pyogrio.read_info("zip://...")` reports the CRS EPSG code, geometry type and field names (and dtypes) recorded in the note; the expected values are constants in the test and a second assertion checks those constants appear in the note text (AC 4).
- `::test_rebuild_reproduces_sha256`: running the builder into `tmp_path` yields a zip whose SHA-256 equals the committed zip's (AC 3).
- `::test_one_inside_one_outside`: reading the fixture, exactly one polygon lies within the EOP100754 fixture project area (`tests/fixtures/boundaries_2026-09-17.csv`) and one is disjoint from it, and all geometries are valid, in the file's CRS (the synthetic data supports the later outside-project flag story).
- `::test_only_synthetic_files_in_fixture_dir`: the directory holds only the zip and the builder script (plus `__pycache__` excluded), and `git ls-files tests/fixtures/cea` (skipped when not in a git checkout) lists exactly those two (AC 5).
