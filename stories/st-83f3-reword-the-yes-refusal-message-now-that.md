---
id: st-83f3
title: Reword the --yes refusal message now that no connection is metered
type: chore
priority: P3
depends_on: []
touches: [src/accu_tracker/cli.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---

## Description

On 2026-11-19 Jarrod said lux is on the home network with no data limit and had the metered-connection rule removed from CLAUDE.md, AGENTS.md, README.md and infra/README.md. The CLI still prints METERED_MESSAGE (src/accu_tracker/cli.py:48), 'refusing to download on a metered connection without --yes', at six call sites, about ten tests assert the word 'metered' in stderr, and README.md still says 'the metered-connection message' in the monthly section. Reword the message and its name so nothing claims a metered connection. Keep the --yes gate itself and exit code 2: it still guards against an accidental multi-gigabyte Sentinel-2 run. Removing the gate was not asked for.

## Acceptance Criteria

- [ ] The refusal message and its constant name no longer mention a metered connection; the --yes gate and exit code 2 are unchanged on every command that had them
- [ ] grep -rni metered src tests README.md infra/README.md AGENTS.md CLAUDE.md returns nothing
- [ ] docs/plans and docs/handoffs are left as written
- [ ] since they are dated records
- [ ] pytest -q passes

## Implementation Plan

## Implementation Notes

- 2026-11-19T01:11:39.740Z: Scope also covers notebooks/make_notebooks.py:169 and the generated notebooks/02-report.ipynb:31, which say 'see the metered-connection rule in AGENTS.md'; that rule now reads 'accu-tracker commands that download need --yes'. Regenerate the notebook from make_notebooks.py rather than editing the .ipynb. README.md:314 ('the metered-connection message') changes with the message. docs/research/framework-findings.md rows are dated findings and stay as written.

## Questions
