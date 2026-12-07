# 0003 stage 1 raster subset

## Status

Accepted 2026-10-29 (Jarrod), as part of the stage 1 design approved that day.

## Context

The tables hold every ACCU project nationally. The Sentinel-2 stage cannot run on every project: at 10 m the Western Australian human-induced regeneration (HIR) estate alone is 1.85 billion pixels per time step, which "rules out whole-estate 10 m trends on a laptop and drove the subset decision". Jarrod is also on a metered connection, so nothing downloads without his say-so (`docs/plans/2026-10-29-design.md`, Facts checked and Download budget).

Figures from the design for Western Australia (register of 2026-10-20, boundaries of 2026-09-17): 403 area-based register projects (HIR 100, soil carbon 97, environmental plantings 92, plantation forestry 75, savanna 17, other 22) and 408 boundary features covering 34.7 Mha. Vegetation projects excluding HIR and savanna were about 190 over about 2 Mha.

Options recorded in the design, section "Decisions taken in the design session":

- Western Australian vegetation projects excluding HIR and savanna, about 190 projects over about 2 Mha. Chosen.
- Western Australian HIR via Carbon Estimation Area (CEA) polygons. Declined: policy-relevant, but it adds a per-project download stage and CEA coverage is partial.
- All of Western Australia at coarse resolution with DEA annual products. Declined: full coverage, but it is no longer a Sentinel-2 pipeline.

The sources word the subset two ways. The design's decision list describes it as vegetation excluding HIR and savanna. The design's section 5 selection (`docs/plans/2026-10-29-design.md`, line 107), the `FAMILIES` constant in the stage 1 plan (`docs/plans/2026-10-29-stage-1.md`, line 3755) and `FAMILIES` in `src/accu_tracker/s2_trend.py` select three families: environmental plantings, plantation forestry and other vegetation. Only the locked-decision bullet in the stage 1 plan (line 224), which `AGENTS.md` repeats, names two. The reason for the narrower wording is not recorded. The Western Australian split in the findings log (step 16) lists no other-vegetation project, and its 191-project subset is 103 plus 88.

Sources: `docs/plans/2026-10-29-design.md` (decisions, sections 5 and 10, Download budget), `docs/plans/2026-10-29-stage-1.md` (locked decisions bullet, `dim_method` family rules), `docs/research/framework-findings.md` (step 16), `docs/handoffs/2026-10-29-stage-1.md`.

## Decision

The stage 1 raster subset is Western Australian environmental plantings and plantation forestry projects that have a polygon. The tables hold every project; only the raster stage is subsetted, and coverage is recorded per row. The method family comes from `dim_method`; the selection code also accepts `other vegetation`, for which step 16 lists no Western Australian project. HIR, savanna and soil carbon get no raster trend, and the design lists national raster coverage and HIR and savanna trends as out of scope (section 10).

## Consequences

- The subset is 191 projects: 103 environmental plantings and 88 plantation forestry (findings log, step 16; handoff of 2026-10-29).
- The subset is still too large for the stage 1 download approach. `s2 estimate --full` printed 131.1 TB and the default 20-project sample printed 3.7 TB against the stage 1 cap of 10 GB, because the load was one bounding box per project. Jarrod set the cap to 1 TB on 2026-10-30 and left the choice of how the run fits to the stage 2 design (handoff of 2026-10-29, decisions of 2026-10-30).
- Stage 2 kept the 191-project subset. It moved to per-parcel load units, added the 47 plantings CEA zips for these projects, and left ERF103442 out of the run on 2026-11-14 because its download estimate was 385 GB and each of its three load units was too large to load unchunked in 4 GiB (`docs/plans/2026-10-30-stage-2-design.md`, milestone 2 and its amendment).
- The design intends trend results to be reported by family and by declared versus revoked, with no claim about project integrity (design, line 112). The report notebook, `notebooks/02-report.ipynb`, breaks trends down by method family only.
- Changing the families or the state of the subset reverses this decision and needs a new ADR that supersedes this one.
