---
id: st-cc44
title: "Milestone 4: public flip"
type: epic
priority: P3
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-14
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
- 2026-11-14T04:19:28.084Z: Jarrod, 2026-11-14: publish approved, replacing the no publish assumption of 2026-11-05. Three decisions, each chosen from options put to him that day. (1) Scope: go public today after his own look. An agent refreshes the password-protected site, lands st-cf23, st-2a4a and st-37fb, runs preflip and shows him the Terraform plan; he checks the site in a browser and says go; the agent then applies public = true. Pushing main and pulling on luminosity are approved for this work. (2) CEA rows: publish them. He accepts the cer.gov.au CC BY 4.0 site policy as covering the CEA project files; CER was not asked. Both CEA rows in data/SOURCES.md go to redistribute_public true after st-2a4a lands, so the 470 CEA-masked trend rows (47 projects) and the CEA polygons are exported. (3) Warned mass change: it does not hold export and upload once the site is public. The run stores which column changed and how many projects (st-37fb) and still publishes.
