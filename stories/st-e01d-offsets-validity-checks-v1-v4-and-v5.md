---
id: st-e01d
title: "Offsets validity checks V1, V4 and V5"
type: epic
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-11-19
updated: 2026-12-05
parked_complexity: routine
---
## Description

Epic for the validity checks on the WA offsets trend classes (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6, decision D9). The page is called good when V1, V2, V3 and V5 pass; V4 follows its estimate. V2 and V3 are built in story 2 of the offsets page v2 epic; this epic holds V1, V5 and V4.

Shared context:
- Notebooks follow the geospatial-framework module skeleton (setup and data download first, outputs to `outputs/`), and the rules in `geospatial-practices.md`. Generate them the way `notebooks/make_notebooks.py` does for the existing notebooks.
- Every framework touchpoint goes in `docs/research/framework-findings.md` in the same story.
- Unpublished register fields (proponent, project_name, project_number) never go into git or a shareable output; outputs that carry them stay under the gitignored `outputs/` and data root.
- Agents never run a Sentinel-2 download; `accu-tracker s2 run` needs `--yes` and Jarrod's decision.

## Questions

- 2026-11-21T07:37:42.017Z: Epic st-e01d is a container whose done condition needs your actions: the V1 hand check of the 20 listed offsets against the register viewer (st-e64b notebook, run on luminosity 2026-11-20), your QGIS labels for the V5 blind sample (st-c28f) before its accuracy can be computed, and the V4 leave-out or re-run decision that st-405f will park with. Its child st-405f is still open and is worked separately. Options: (a) keep this epic parked until V1 and V5 pass and V4 is decided, then a worker closes it with --allow-empty on your confirmation (as for st-b8dc); (b) close it on a different condition you name. Which?

## Implementation Notes

- 2026-11-21T14:40:44.996Z: Jarrod, 2026-11-21: closure option (a), the worker's recommended answer. The epic stays parked until V1 (his hand check of the 20 listed offsets) and V5 (his QGIS labels for the st-c28f blind sample, then its accuracy) pass; a worker then closes it with --allow-empty on his confirmation, as for st-b8dc. V4 is decided on st-405f: option (a), the 31 rings under land fraction 0.9 are left out of V4, with no re-run.
- 2026-11-22T04:00:05.366Z: Jarrod, 2026-11-22, on st-4c92: option (a). Offset 7192 (water-dominated ring by its own NDVI) also leaves V4, so V4 uses 520 of 552 rings: the 31 under land fraction 0.9 and 7192 are left out.
- 2026-11-22T08:53:56.982Z: 2026-11-22: V1 hand-check CSV filled on the Mac (outputs/v1-hand-check.csv). Jarrod read offsets 817 and 1147 on the register's project pages; the agent read the other 18 from the same pages (each row's note says which). 20 of 20 found; type and bioregion agree for all 20; area agrees for 18. 817 (computed 778.4 ha, stated and register 9.0 ha) and 5291 (computed 390.5 ha, stated and register 120.0 ha) are area outliers. 9933's register decision date is 2100 against a blank published decision year. Whether this counts as V1's hand check is Jarrod's call.
- 2026-12-05T02:49:26.309Z: Jarrod, 2026-12-05: the V1 hand check of 2026-11-22 (outputs/v1-hand-check.csv, 20 of 20 offsets found; area outliers 817 and 5291; 9933 register decision date 2100) counts as V1 (his reply '1 yes' to 'does the 20-offset check of 22 Nov count as V1? If yes, I close the offsets checks story'). V4 was built and published 2026-12-04 (st-4069, ops-log 2f6a8c9 and 5733872). The V5 blind review and its estimate are complete (st-c28f, st-3e34). All children (st-e64b, st-c28f, st-b15f, st-405f, st-4c92) are done. Closed with --allow-empty on his confirmation, per closure option (a).
