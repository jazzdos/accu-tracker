---
id: st-7400
title: Make the first real offsets fetch on luminosity and profile the snapshot
type: chore
epic: st-64d0
priority: P2
depends_on: [st-0e4a, st-e8d2]
touches: [docs/research/**, docs/ops-log.md]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

This is a held operational story. It makes the first real fetch of the WA Offsets Register and writes a profile of what came back. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 9 step 2 and the Risks section.

Step 1, allowed without a further ask: from the main checkout run `accu-tracker ingest offsets --estimate --yes`. It requests the row count and one page of at most 25 features and stores nothing. Jarrod approved this one small request when he approved this board on 2026-11-15. Record the row count and the estimated size.

Step 2: unless a note on this story records Jarrod's say-so for the fetch, park the story with a question that gives the estimate and lists what the say-so covers: pushing main to origin, pulling on luminosity (`ssh luminosity`), and running `accu-tracker ingest offsets --yes` there. Do none of these before the say-so. Never interrupt a job that is running on luminosity.

Step 3, after the say-so: write the `docs/ops-log.md` entry, push, pull on luminosity, and run there in order `accu-tracker ingest offsets --yes`, `accu-tracker curate offsets`, `accu-tracker load`, `accu-tracker dbt snapshot-offsets`, and `dbt build` for the tag `offsets`. The environment on luminosity is the conda environment `accu-tracker`; install nothing.

Step 4: write the profile note in `docs/research/`. It holds counts and distributions only. No row of the register is copied into the repo, because the licence is unsettled. If a dbt test fails on the real data, do not fix it here: file a bug story with `--discovered-from` and record it in the note.

Standing rules: docs are flat factual prose with no em dashes; nothing about offsets is exported or uploaded; the offsets row in `data/SOURCES.md` stays `redistribute_public` false.

## Acceptance Criteria

- [ ] A note on this story records the estimate (row count and estimated size) and Jarrod's say-so with its date, before any step 3 action
- [ ] `docs/ops-log.md` has an entry for the fetch on luminosity with date, host, what and why
- [ ] A file matching `docs/research/*-wa-offsets-first-snapshot.md` exists and states the snapshot `as_of`, the snapshot checksum, the size on disk beside the estimate, and the counts of polygon rows, offsets and projects
- [ ] The note states whether the real response's top-level keys, field names and field order match the fixture in `tests/fixtures/offsets/`, and lists every difference
- [ ] The note gives the distribution of `computed_area_ha` per offset (minimum, 10th percentile, median, 90th percentile, maximum), the number of offsets with fewer than 10, 20, 50 and 100 pixels at 10 m, and a recommended value for the dbt var `offset_min_pixels` with the reason
- [ ] The note gives the number of repaired polygons, the number of offsets whose computed area is more than five times or less than one fifth of the stated area, and the largest such ratio
- [ ] The note lists each dbt test tagged `offsets` with its result on the real snapshot (pass, warn or fail), and names the bug story filed for each failure
- [ ] `git status` on luminosity shows no change to `data/SOURCES.md` after the fetch
- [ ] No file under `tests/fixtures/` changes and the note contains no register row
