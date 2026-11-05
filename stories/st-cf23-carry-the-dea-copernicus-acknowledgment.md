---
id: st-cf23
title: Carry the DEA Copernicus acknowledgment in the site footer as published
type: bug
priority: P3
depends_on: []
discovered_from: st-cc44
touches: [site/index.html, tests/test_site.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

Found while reading the DEA product pages for st-cc44 on 2026-11-05. The footer in site/index.html line 51 ends the vegetation trend credit with 'Contains modified Copernicus Sentinel data.' All six DEA product pages (Sentinel-2A, 2B and 2C, NBART and surface reflectance, version 3.2.1) publish the acknowledgment as 'Contains modified Copernicus Sentinel data 2015-present.' and data/SOURCES.md on branch docs/dea-2b-2c-licence quotes that wording. The footer omits the year range. Change only that sentence so the footer carries the published wording. Add a pytest in tests/test_site.py that reads site/index.html and pins the full sentence: no existing test covers it, and preflip.ATTRIBUTIONS pins only 'Digital Earth Australia' for DEA. Out of scope: other footer sentences, preflip.ATTRIBUTIONS, data/SOURCES.md (which is merged separately from docs/dea-2b-2c-licence), and any deploy or push.

## Acceptance Criteria

- [ ] site/index.html contains the exact sentence 'Contains modified Copernicus Sentinel data 2015-present.' in the footer vegetation trend paragraph
- [ ] site/index.html no longer contains 'Contains modified Copernicus Sentinel data.' without the year range
- [ ] A pytest in tests/test_site.py fails on the old footer sentence and passes on the new one
- [ ] The diff under site/ is that one sentence in site/index.html and nothing else

## Implementation Plan

## Implementation Notes

## Questions
