---
id: st-c158
title: "Offsets page: say the site side uses its fitted years"
type: task
priority: P2
depends_on: []
discovered_from: st-5a0c
touches: [docs/method.md, site/offsets.html, tests/test_offsets_site.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found by the method review on 2026-12-07; Jarrod approved the rewording ('3 ok'). The offsets page's method paragraph (site/offsets.html, id surroundings-sides-method) says the side clause gives the direction of each side over the compared years. In the code only the ring is classed over the compared years (ring_trend_class in fct_offset_surroundings); the site side is the offset's trend_class over its own fitted years (fct_offset_vegetation_summary). On 2026-12-05 the two gave the same site class for all 80 greener and browner offsets, so no clause shown today is wrong.

## Acceptance Criteria

- [ ] The paragraph says the site side is over its fitted years
- [ ] as in its trend class
- [ ] and the ring over the compared years
- [ ] and still says the clause does not show why a change happened
- [ ] tests/test_offsets_site.py checks the new wording
- [ ] docs/method.md drops the limitation bullet about the old wording

## Implementation Plan

Plan for st-c158 (one task, done by hand in the worktree, test first).

1. tests/test_offsets_site.py, test_method_section_says_the_side_clause_gives_direction_only: replace the needle "compared years" with "the site over its fitted years", "as in its trend class" and "the ring over the compared years"; keep "greener and browner", "direction of each side" and "does not show why". Run it and see it fail on the new needles.
2. site/offsets.html, paragraph id surroundings-sides-method: "For greener and browner offsets, the detail panel adds a clause that gives the direction of each side: the site over its fitted years, as in its trend class, and the ring over the compared years. It does not show why a change happened." ("Fitted years" is the term the page's chart already uses.) Run the test and see it pass.
3. docs/method.md: drop the known-limitations bullet that says the page sentence claims both sides are over the compared years.
4. Gates via story done: pytest -q, ruff check, ruff format --check, mypy src. No push; the site deploy waits for Jarrod's ask.

## Implementation Notes

## Questions
