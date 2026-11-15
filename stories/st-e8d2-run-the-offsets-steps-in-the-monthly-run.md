---
id: st-e8d2
title: "Run the offsets steps in the monthly run behind `--offsets`, after the ACCU publish"
type: feature
epic: st-64d0
priority: P2
complexity: hard
depends_on: [st-07f6]
touches: [src/accu_tracker/monthly.py, src/accu_tracker/snapshots.py, src/accu_tracker/cli.py, tests/test_monthly.py, README.md, AGENTS.md]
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
