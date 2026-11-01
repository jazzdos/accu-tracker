---
id: st-b09e
title: Map historical register headers at load and fail on unknown ones
type: feature
epic: st-82cd
priority: P2
depends_on: [st-f073]
touches: [src/accu_tracker/schema.py, src/accu_tracker/load.py, src/accu_tracker/ingest.py, tests/test_load.py, tests/test_ingest.py, tests/fixtures/**]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 2: staging maps known historical register headers and fails on unknown ones. `check_header` in `src/accu_tracker/schema.py` accepts only the 2026-10-20 layout (`REGISTER_COLUMNS`), and is called from `validate_register_bytes` (ingest) and `load.py` (load). Wayback captures from 2024-04 onwards may use older column names or order.

Change: an explicit alias map from each known historical header to the canonical `REGISTER_COLUMNS` names, applied before the header check at load so `raw.register_snapshots` and `stg_register` see canonical columns; a header with any column that is neither canonical nor a known alias still fails, naming the column. Columns absent from old layouts load as null and are listed in the map's comments. The ingest-time check must accept known historical layouts too, or the Wayback ingest cannot store them.

This story needs the real Wayback snapshots to learn the historical headers. If `raw/register/` in the data root holds no pre-2026-10 snapshots when the story is claimed, park it asking Jarrod to run `accu-tracker ingest wayback --yes` (about 7.5 MB) or approve an agent run.

## Acceptance Criteria

- [ ] A fixture CSV with a known historical header loads, and its columns appear under the canonical names in `raw.register_snapshots` (pytest).
- [ ] A fixture CSV with one unknown column fails load with an error naming that column (pytest).
- [ ] The alias map lists every distinct header layout found in the data root's register snapshots; a pytest reads each layout's header row from a committed text fixture (headers only, no data rows) and maps it without error.
- [ ] On the lux data root, `accu-tracker load && accu-tracker dbt snapshot-all && accu-tracker dbt build` exits 0, and the story notes record the command output tail.
- [ ] On the lux data root, `select min(dbt_valid_from) from snap_project` returns a date in 2024-04, recorded in the story notes.
