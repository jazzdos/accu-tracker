---
id: st-7190
title: Remove the owner's name from site/README.md
type: chore
priority: P2
depends_on: []
discovered_from: st-60a1
touches: [site/README.md]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---

## Description

site/README.md has carried the owner's first name since before st-60a1 (one occurrence, in the CEA-masked section). accu-tracker preflip check_leaks walks the whole site folder and skips only .git, node_modules and __pycache__, so a --deny list that holds that name fails preflip on site/README.md, even though the deploy excludes README.md from upload. It is out of scope for st-60a1, which was told not to touch the existing README text beyond the offsets sections. Fix by referring to the owner by role in that sentence; do not change preflip's scan scope.

## Acceptance Criteria

- [ ] site/README.md names no person; the CEA-masked sentence refers to the owner by role
- [ ] accu-tracker preflip --deny <owner first name> against the repo site/ folder reports no leak in site/README.md
- [ ] pytest -q tests/test_site.py tests/test_offsets_docs.py passes

## Implementation Plan

## Implementation Notes

## Questions
