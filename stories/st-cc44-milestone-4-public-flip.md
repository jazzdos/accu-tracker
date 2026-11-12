---
id: st-cc44
title: "Milestone 4: public flip"
type: epic
priority: P3
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-12
parked_complexity: routine
---
## Description

Milestone 4 of the stage-2 design (`docs/plans/2026-10-30-stage-2-design.md`, sections 1 and 4): the public flip, which is Jarrod's call. A pre-flip script must pass, then `var.public = true` is applied, which removes the CloudFront basic-auth function. The repo stays private.

Human steps (Jarrod, not stories): run the pre-flip script against the deployed bundle and export, then set `public = true` and apply.

## Questions

- 2026-11-05T09:30:29.695Z: Milestone 4 epic st-cc44 is a container with no agent-implementable work: its child story st-2960 (accu-tracker preflip) is done, and what remains is your call and your steps: run 'accu-tracker preflip --site <site> --export <export> --deny <user>' against the deployed bundle and export, then set public = true and apply, which removes the CloudFront basic auth. CEA polygons stay out of the export while the CEA row in data/SOURCES.md has redistribute_public false. Options: (a) keep the epic parked until you have flipped, then close it yourself; (b) have a worker close it with --allow-empty once you confirm preflip passed and the apply succeeded; (c) tell an agent to run the preflip and the apply. Which do you want?

## Implementation Notes

- 2026-11-05T10:30:20.918Z: Jarrod, 2026-11-05: assume no publish and do not email CER. The email was never sent and no draft exists. The CEA row stays redistribute_public false. The flip question stays parked for Jarrod.
- 2026-11-12T03:11:23.541Z: Jarrod, 2026-11-12: closure option (b). A worker closes this epic with --allow-empty once Jarrod confirms its done condition is met. It stays parked until then.
