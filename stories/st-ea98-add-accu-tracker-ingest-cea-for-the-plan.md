---
id: st-ea98
title: Add accu-tracker ingest cea for the plantings CEA zips
type: feature
epic: st-674b
priority: P1
depends_on: [st-9bba, st-1900]
touches: [src/accu_tracker/ingest.py, src/accu_tracker/cea.py, src/accu_tracker/cli.py, tests/test_cea.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 3: `accu-tracker ingest cea --yes` fetches the plantings CEA zips (47 for the 191-project WA subset) as checksummed raw snapshots with a `data/SOURCES.md` row. URLs come from the register column `cea_mapping_file_url` in the latest register snapshot, filtered to the subset (`STATES`, `FAMILIES` in `s2_trend.py`, projects with a polygon) and to the host `cer.gov.au`. Use the format and licence recorded in `docs/research/2026-10-30-cea-zip-format.md`.

Layout: `raw/cea/<as_of>/<project_id>.zip`, append-only, deduplicated per project by checksum (the single-file `store_snapshot` raises when a folder exists, so this needs a per-project variant). Each fetch goes to the data-root manifest; SOURCES.md gains one CEA row (licence and `redistribute_public` from the spike note). `ingest.Dataset` gains `cea`. Fetching uses `http_fetch` with its retries. Without `--yes` it refuses.

## Acceptance Criteria

- [ ] Without `--yes` the command exits non-zero and makes no fetch call (pytest).
- [ ] From a fixture register with 3 subset projects carrying CEA URLs and 1 non-subset project, `ingest cea --yes` fetches exactly the 3 subset URLs and writes 3 zips under `raw/cea/<as_of>/` (pytest with fake fetch).
- [ ] A URL whose host is not `cer.gov.au` is refused before fetching (pytest).
- [ ] A rerun with identical bytes writes nothing new; a changed zip for one project writes only that project's file under a new `as_of` (pytest).
- [ ] A response that is not a zip fails with an error naming the project id (pytest).
- [ ] `data/SOURCES.md` gains one CEA row with the spike note's licence and `redistribute_public` value (pytest).
