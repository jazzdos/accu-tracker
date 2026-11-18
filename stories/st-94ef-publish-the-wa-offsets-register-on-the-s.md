---
id: st-94ef
title: Publish the WA offsets register on the site
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---
## Description

Publish the WA Offsets Register work of epic st-64d0 as a second page on the existing site. Jarrod approved the design on 2026-11-18; read `docs/plans/2026-11-18-offsets-page-design.md` before any child story.

On 2026-11-18 Jarrod ruled that the SLIP map service layer's "Creative Commons Non-Commercial (Any)" statement governs the WA Offsets Register layer DWER-078, read as CC BY-NC 4.0. DWER was not asked. The offsets row in `data/SOURCES.md` therefore becomes `redistribute_public` true, and every published offsets file and the page credit DWER under CC BY-NC 4.0.

Shared rules for every child:

- Only the allowlisted fields in the design are published. `proponent` and the free-text fields that can name a person (delivery agent, security and governance arrangements, rationale, offset conditions, offset and project location text) never reach an export file or the page.
- The ACCU page (`site/index.html`, `dashboard.js`, `app.js`) and the monthly ACCU publish keep working unchanged; offsets is additive.
- Metered connection on the Mac: no command downloads data or packages. Agents never install anything.
- Never export or publish a dataset whose `redistribute_public` is not true.
- Children in order: record the licence ruling, export the offsets files, build the offsets page, go live.

## Acceptance Criteria

- [ ] Every child story of this epic is done (`story board` shows them in done).

## Implementation Plan

Container epic with no code of its own. Its four child stories (st-0a5f, st-0d50, st-60a1, st-d855) were worked and merged separately; `story board` shows all four in done on 2026-11-19, and main daf2d61 is pushed with the offsets page deployed (site.yml run 44349100185) and its data uploaded from luminosity (invalidation I5XQBGPHQW79ZH6UELN598FCXE). Close it with `story done st-94ef --allow-empty`. No files change and no commit is made on the story branch. The planner and build-flow are not run because there is nothing to implement, as with st-64d0.

## Implementation Notes

- 2026-11-18T17:18:43.146Z: 2026-11-19: all four child stories done (st-0a5f, st-0d50, st-60a1, st-d855). The epic's only acceptance criterion is mechanical and the epic carries no closure-option (b) note, so the worker closes it with --allow-empty. No planner or build-flow run: no code.
