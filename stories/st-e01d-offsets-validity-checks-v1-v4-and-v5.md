---
id: st-e01d
title: "Offsets validity checks V1, V4 and V5"
type: epic
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Epic for the validity checks on the WA offsets trend classes (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6, decision D9). The page is called good when V1, V2, V3 and V5 pass; V4 follows its estimate. V2 and V3 are built in story 2 of the offsets page v2 epic; this epic holds V1, V5 and V4.

Shared context:
- Notebooks follow the geospatial-framework module skeleton (setup and data download first, outputs to `outputs/`), and the rules in `geospatial-practices.md`. Generate them the way `notebooks/make_notebooks.py` does for the existing notebooks.
- Every framework touchpoint goes in `docs/research/framework-findings.md` in the same story.
- Unpublished register fields (proponent, project_name, project_number) never go into git or a shareable output; outputs that carry them stay under the gitignored `outputs/` and data root.
- Agents never run a Sentinel-2 download; `accu-tracker s2 run` needs `--yes` and Jarrod's decision.
