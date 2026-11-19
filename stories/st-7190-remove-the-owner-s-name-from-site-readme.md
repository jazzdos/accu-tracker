---
id: st-7190
title: Remove the owner's name from site/README.md
type: chore
priority: P2
depends_on: []
discovered_from: st-60a1
touches: [site/README.md, tests/test_preflip.py, tests/test_site.py]
exclusive: false
created: 2026-11-18
updated: 2026-11-19
---

## Description

site/README.md has carried the owner's first name since before st-60a1 (one occurrence, in the CEA-masked section). accu-tracker preflip check_leaks walks the whole site folder and skips only .git, node_modules and __pycache__, so a --deny list that holds that name fails preflip on site/README.md, even though the deploy excludes README.md from upload. It is out of scope for st-60a1, which was told not to touch the existing README text beyond the offsets sections. Fix by referring to the owner by role in that sentence; do not change preflip's scan scope.

## Acceptance Criteria

- [ ] site/README.md names no person; the CEA-masked sentence refers to the owner by role
- [ ] accu-tracker preflip --deny <owner first name> against the repo site/ folder reports no leak in site/README.md
- [ ] pytest -q tests/test_site.py tests/test_offsets_docs.py passes

## Implementation Plan

Verified in the worktree: site/README.md line 130 is the only occurrence of the owner's first name under site/ (`grep -rni jarrod site`). No test asserts the phrase "Jarrod's decision of 2026-11-14" (tests/test_site.py README tests check only the preview command and colour-switch needles; tests/test_offsets_docs.py checks SITE_README offsets needles). preflip scope is untouched.

1. Add a regression test to tests/test_site.py after `test_readme_describes_the_colour_switch`: `test_readme_names_no_person` reads `site_text("README.md")` and asserts no case-insensitive match for the owner's first name. Proves AC1; red before the edit.
2. Edit site/README.md line 130: replace `Jarrod's decision of 2026-11-14` with `the owner's decision of 2026-11-14`. Change nothing else.
3. Add a test in tests/test_preflip.py that runs `check_leaks(<repo>/site, empty tmp_path, ["jarrod"])` against the real site/ folder and asserts no README.md failure. Proves AC2 without changing preflip scan scope.
4. Run `pytest -q tests/test_site.py tests/test_offsets_docs.py tests/test_preflip.py` (AC3), then the repo gate: ruff check, ruff format --check, mypy src, pytest -q.
5. No framework touchpoint, so no framework-findings entry is expected.

## Implementation Notes

- 2026-11-19T15:29:27.070Z: build-flow done: ruff, mypy clean; pytest 1583 passed, 1 skipped.

## Questions
