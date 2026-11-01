---
id: st-cc44
title: "Milestone 4: public flip"
type: epic
priority: P3
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Milestone 4 of the stage-2 design (`docs/plans/2026-10-30-stage-2-design.md`, sections 1 and 4): the public flip, which is Jarrod's call. A pre-flip script must pass, then `var.public = true` is applied, which removes the CloudFront basic-auth function. The repo stays private.

Human steps (Jarrod, not stories): run the pre-flip script against the deployed bundle and export, then set `public = true` and apply.
