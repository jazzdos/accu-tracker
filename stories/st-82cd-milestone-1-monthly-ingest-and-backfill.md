---
id: st-82cd
title: "Milestone 1: monthly ingest and backfill on luminosity"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Milestone 1 of the stage-2 design (`docs/plans/2026-10-30-stage-2-design.md`, sections 1, 2 and 5): turn the stage-1 pipeline into a monthly run on luminosity and backfill register history from Wayback captures. History only accumulates from the first scheduled run, so this milestone comes first.

Done when (design section 1): the timer has run once unattended, the uptime-kuma monitor reports it, and `snap_project` starts in 2024-04 with dbt tests passing.

Constraints for every child story:
- Metered connection: nothing downloads without `--yes`; tests use offline fixtures and injected fetch functions. Agents never install packages.
- The timer makes no git writes: fetch dates and checksums go to a manifest in the data root; `data/SOURCES.md` changes only when a dataset or its terms change.
- Raw snapshots stay append-only (AGENTS.md rules).

Human steps (Jarrod, not stories):
1. Approve and install user-level micromamba and the `accu-tracker` env on luminosity; clone both repos into `~/projects/` with editable installs.
2. Seed `/mnt/data/accu-tracker` from lux by rsync (about 233 MB); luminosity holds the primary copy afterwards.
3. Create the uptime-kuma push monitor and put its push URL in the credential file `system/README.md` names.
4. Run `system/install.sh`, start the service once by hand, then let the timer fire.
5. Add the luminosity inventory and ops log entries (standards `profiles/ops.md`).
6. Run `accu-tracker ingest wayback --yes` (about 7.5 MB) unless an agent is approved to run it in the header-mapping story.

## Implementation Notes

- 2026-11-01T03:04:17.524Z: Human step 1 done 2026-11-01 (geospatial-framework session): user-level micromamba 2.9.0 at ~/.local/bin/micromamba on luminosity, root prefix ~/micromamba, env accu-tracker built from environment.yml; clones at ~/projects/accu-tracker (d18e9fd) and ~/projects/geospatial-framework (bbf62e5) with editable installs of accu-tracker and geoframe. ruff, ruff format, mypy and pytest (99 passed) pass in the env on luminosity. Also in place: op 2.41.0 at ~/.local/bin/op and the luminosity service-account token at ~/.config/credstore/op-service-account-token (mode 600) for LoadCredential=. Standards inventory commit 37e3169. Steps 2 to 6 remain.
