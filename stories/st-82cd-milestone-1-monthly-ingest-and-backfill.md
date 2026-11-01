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
