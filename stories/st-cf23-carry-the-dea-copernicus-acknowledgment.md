---
id: st-cf23
title: Carry the DEA Copernicus acknowledgment in the site footer as published
type: bug
priority: P3
depends_on: []
discovered_from: st-cc44
touches: [AGENTS.md, README.md, site/index.html, src/accu_tracker/cea.py, src/accu_tracker/fetchlog.py, stories/st-2a4a-stop-ingest-cea-resetting-a-cea-row-that.md, stories/st-37fb-keep-warned-mass-change-detail-and-decid.md, stories/st-7eb6-mark-the-cea-source-rows-redistributable.md, stories/st-cc44-milestone-4-public-flip.md, stories/st-cf23-carry-the-dea-copernicus-acknowledgment.md, tests/test_cea.py, tests/test_site.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-14
---

## Description

Found while reading the DEA product pages for st-cc44 on 2026-11-05. The footer in site/index.html line 51 ends the vegetation trend credit with 'Contains modified Copernicus Sentinel data.' All six DEA product pages (Sentinel-2A, 2B and 2C, NBART and surface reflectance, version 3.2.1) publish the acknowledgment as 'Contains modified Copernicus Sentinel data 2015-present.' and data/SOURCES.md on branch docs/dea-2b-2c-licence quotes that wording. The footer omits the year range. Change only that sentence so the footer carries the published wording. Add a pytest in tests/test_site.py that reads site/index.html and pins the full sentence: no existing test covers it, and preflip.ATTRIBUTIONS pins only 'Digital Earth Australia' for DEA. Out of scope: other footer sentences, preflip.ATTRIBUTIONS, data/SOURCES.md (which is merged separately from docs/dea-2b-2c-licence), and any deploy or push.

## Acceptance Criteria

- [ ] site/index.html contains the exact sentence 'Contains modified Copernicus Sentinel data 2015-present.' in the footer vegetation trend paragraph
- [ ] site/index.html no longer contains 'Contains modified Copernicus Sentinel data.' without the year range
- [ ] A pytest in tests/test_site.py fails on the old footer sentence and passes on the new one
- [ ] The diff under site/ is that one sentence in site/index.html and nothing else

## Implementation Plan

Verified in /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-cf23: site/index.html line 51 (the footer#credits vegetation trend paragraph) ends with `Contains modified Copernicus Sentinel data.`; data/SOURCES.md and tests/test_sources.py:138 already carry the published wording `Contains modified Copernicus Sentinel data 2015-present.`; no test in tests/test_site.py pins the Copernicus sentence. tests/test_site.py already has `parse_index()` (PageParser) returning `.credits`, a list of whitespace-normalised footer paragraph texts, and `test_credits_name_cer_dea_and_esri_with_licences` at about line 880. Story is implementable as specified.

1. RED: in tests/test_site.py add `test_dea_credit_carries_the_published_copernicus_acknowledgment` directly after `test_credits_name_cer_dea_and_esri_with_licences`. It takes the footer paragraphs from `parse_index().credits`, selects those containing "Digital Earth Australia", asserts there is exactly one, and asserts that paragraph ends with `Contains modified Copernicus Sentinel data 2015-present.` and does not contain `Copernicus Sentinel data.`. It proves the footer vegetation trend paragraph carries the published DEA acknowledgment with the year range, and fails on the old sentence. Run `conda run -n accu-tracker pytest -q tests/test_site.py -k copernicus` and confirm it fails.
2. GREEN: in site/index.html line 51 change only `Contains modified Copernicus Sentinel data.` to `Contains modified Copernicus Sentinel data 2015-present.` (nothing else on the line or file). Re-run the test and confirm it passes.
3. Verify in order: `conda run -n accu-tracker ruff check src tests notebooks`, `conda run -n accu-tracker ruff format --check src tests notebooks`, `conda run -n accu-tracker mypy src`, `conda run -n accu-tracker pytest -q`. Check `git diff -- site/` is the one-sentence change only. Do not touch stories/, preflip.ATTRIBUTIONS, data/SOURCES.md; no deploy, push or network.

## Implementation Notes

- 2026-11-14T04:59:35.413Z: touches-expansion: overlaps st-37fb (AGENTS.md, README.md, src/accu_tracker/cea.py, src/accu_tracker/fetchlog.py, stories/st-2a4a-stop-ingest-cea-resetting-a-cea-row-that.md, stories/st-37fb-keep-warned-mass-change-detail-and-decid.md, stories/st-7eb6-mark-the-cea-source-rows-redistributable.md, stories/st-cc44-milestone-4-public-flip.md, stories/st-cf23-carry-the-dea-copernicus-acknowledgment.md, tests/test_cea.py) — coordinate or split

## Questions
