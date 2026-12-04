---
id: st-ca68
title: "Offsets page: say rising and falling are often small changes"
type: task
priority: P2
depends_on: []
touches: [site/offsets.html, tests/test_offsets_site.py]
exclusive: false
created: 2026-12-04
updated: 2026-12-04
---
## Description

Jarrod approved on 2026-12-04 a sentence for the offsets page, after the V5 blind photo review found that most offsets classed rising or falling showed no change a person could see in photos. It goes at the end of the greenness paragraph (p#ndvi-limits in site/offsets.html): "Rising and falling mean the yearly greenness moved steadily one way and passed the trend test. The change is often small, a few hundredths of NDVI over the decade, and may not be visible in aerial photos." Measured on luminosity 2026-12-04: the median change over the fitted years is 0.085 NDVI for rising offsets and 0.033 for falling ones. Pushing main deploys site/, which Jarrod approved for this change.

## Acceptance Criteria

- [ ] p#ndvi-limits in site/offsets.html ends with the two approved sentences, word for word.
- [ ] tests/test_offsets_site.py checks the paragraph for "passed the trend test", "a few hundredths of NDVI" and "aerial photos".
- [ ] Gates pass: ruff check, ruff format --check, mypy src, pytest -q.

## Implementation Plan

Test first. In tests/test_offsets_site.py, test_offsets_page_panel_and_trust_cue_markup, extend the word list checked inside p#ndvi-limits with "passed the trend test", "a few hundredths of NDVI" and "aerial photos"; run the test and see it fail. Then append the two approved sentences to p#ndvi-limits in site/offsets.html, after "not why it happened.": "Rising and falling mean the yearly greenness moved steadily one way and passed the trend test. The change is often small, a few hundredths of NDVI over the decade, and may not be visible in aerial photos." Rerun tests/test_offsets_site.py, then the full gates through story done. Commit in the worktree; story done merges into main; push main (approved by Jarrod 2026-12-04, deploys site/).

## Implementation Plan

Test first. In tests/test_offsets_site.py, test_offsets_page_panel_and_trust_cue_markup, extend the word list checked inside p#ndvi-limits with "passed the trend test", "a few hundredths of NDVI" and "aerial photos"; run the test and see it fail. Then append the two approved sentences to p#ndvi-limits in site/offsets.html, after "not why it happened.": "Rising and falling mean the yearly greenness moved steadily one way and passed the trend test. The change is often small, a few hundredths of NDVI over the decade, and may not be visible in aerial photos." Rerun tests/test_offsets_site.py, then the full gates through story done. Commit in the worktree; story done merges into main; push main (approved by Jarrod 2026-12-04, deploys site/).
