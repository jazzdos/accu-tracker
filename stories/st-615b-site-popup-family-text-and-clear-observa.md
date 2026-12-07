---
id: st-615b
title: "Site: popup family text and 'clear observations' wording versus the code"
type: chore
priority: P3
depends_on: []
discovered_from: st-c9ed
touches: [site/README.md, site/dashboard.js, site/offsets.html, site/offsets.js, src/accu_tracker/offsets_gpkg.py, tests/test_offsets_site.py, tests/test_site.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while planning st-c9ed on 2026-12-07. That story is docs-only, so it left two site statements alone. (1) site/dashboard.js (about lines 404-406, pinned by tests/test_site.py about line 800) labels a project outside environmental plantings and plantation forestry as not measured, but s2_trend.FAMILIES also measures other vegetation. No WA project is in other vegetation at the 2026-10-20 register, so no reader sees a wrong label today. (2) site/offsets.html and site/offsets.js say a year needs 'fewer than 3 clear observations' (pinned by tests/test_offsets_site.py). The filter is observation_count >= min_observations, and observation_count is the distinct acquisition times loaded in the year's window (s2_trend.py about line 277; docs/method.md about line 109).

## Acceptance Criteria

- [ ] The popup's measured-family text follows s2_trend.FAMILIES (or names all three families)
- [ ] with its test updated
- [ ] The offsets page wording for min_observations matches docs/method.md
- [ ] with the pinned test updated
- [ ] tests/test_site.py and tests/test_offsets_site.py pass

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-615b)
- `s2_trend.FAMILIES = ("environmental plantings", "plantation forestry", "other vegetation")` (src/accu_tracker/s2_trend.py:99). `dim_method.sql:30` maps method_type 'Vegetation' to the lowercase string 'other vegetation', so the popup's lowercased comparison works.
- site/dashboard.js `noTrendReason` (lines ~401-407) tests only two families; the else text names two. Pinned by tests/test_site.py `test_popup_gives_the_reason_there_is_no_trend` (~line 795-835). site/README.md line 43 describes it and currently documents the gap.
- `observation_count` = distinct acquisition times loaded in the year's window (s2_trend.py ~277, 1139-1151; docs/method.md line 236 and the quantity table ~line 109; docs/data-reference.md 292). Filter is `observation_count >= min_observations (3)`.
- 'clear observations' (min_observations meaning) appears in: site/offsets.html:52, site/offsets.js:100, 1098, 1125, site/README.md:61, tests/test_offsets_site.py:3023, src/accu_tracker/offsets_gpkg.py:49 (docstring) and the gpkg about-key `min_clear_observations_per_year` (offsets_gpkg.py:206). docs/data-reference.md lines 133, 391, 419 also say 'clear' for the same filter. `valid_pixels`/MIN_CLEAR_OBS (per-pixel clear values) is a different rule and stays as is.

## Wording decided
- Item 1: `NDVI is measured only for environmental plantings, plantation forestry and other vegetation projects.` The 'left out of the Sentinel-2 run.' text now applies to all three families; any other or missing family gets the 'measured only' text.
- Item 2: 'observation times in the window' replaces 'clear observations'. offsets.html: `Years with fewer than 3 Sentinel-2 observation times in the August to October window are left out.` offsets.js reason: `fewer than 3 observation times in the window`.

## Steps
1. tests/test_site.py (red first): in `test_popup_gives_the_reason_there_is_no_trend` add `other: popup("other vegetation")` to the JS output and to the left-out loop (`for key in ("planting","forestry","spaced","other")`), and change `only` to the new three-family sentence. Add a new test `test_popup_families_match_s2_trend` that regex-reads `MEASURED_FAMILIES` from site/dashboard.js (`const MEASURED_FAMILIES = [...]`), parses the quoted strings and asserts the set equals `set(s2_trend.FAMILIES)`, so the page cannot drift from the run again. Run: both fail.
2. site/dashboard.js: add `const MEASURED_FAMILIES = ["environmental plantings", "plantation forestry", "other vegetation"];` near noTrendReason (inside the module, one line per entry is fine, with a comment 'Mirrors s2_trend.FAMILIES; a test checks they match'). Change `noTrendReason` to `if (MEASURED_FAMILIES.includes(family)) return "It was left out of the Sentinel-2 run.";` and the else text to the three-family sentence. Build the sentence from the array only if it keeps the exact string above; a literal is acceptable. Keep the hostile/undefined/null cases working (String(null).trim().toLowerCase() = "null", not in list).
3. site/README.md line 43: replace the final sentence ('This follows the dashboard code, which names two families ... until the popup is changed') with: the dashboard names the three families of `s2_trend.FAMILIES` (`MEASURED_FAMILIES` in `dashboard.js`, checked by a test); and list the left-out text for all three families and the `measured only for environmental plantings, plantation forestry and other vegetation projects` text for every other family including a missing one. Keep the note that no WA project was in other vegetation at the 2026-10-20 register only if it still reads sensibly (optional, short).
4. tests/test_offsets_site.py (red first): change line 3023 needle to `"fewer than 3 observation times in the window"`. Add an assertion (in a small new test or an existing offsets.html test) that site/offsets.html contains `fewer than 3 Sentinel-2 observation times in the August to October window` and no longer contains `clear observations`. Also add a check that site/offsets.js has no `clear observations` string.
5. site/offsets.html line 52: replace `Years with fewer than 3 clear observations are left out.` with `Years with fewer than 3 Sentinel-2 observation times in the August to October window are left out.`
6. site/offsets.js: line 100 comment -> `Mirrors dbt var min_observations: observation times (distinct acquisition times in the year's window) a year needs to count towards the fit.`; line 1098 comment -> `enough observation times (observation_count at or above MIN_OBSERVATIONS), an NDVI value, ...`; line 1125 -> `"fewer than " + MIN_OBSERVATIONS + " observation times in the window"`. Do not rename MIN_OBSERVATIONS (test_offsets_min_observations_matches_the_dbt_var regexes it).
7. site/README.md line 61: change `one with fewer than 3 clear observations` to `one with fewer than 3 observation times in the window`.
8. Optional docstring-only edit in src/accu_tracker/offsets_gpkg.py line 49: `Observation times (distinct acquisition times in a year's window) a year needs; mirrors dbt var min_observations.` Do NOT change the published about-key `min_clear_observations_per_year` or its value (published schema; out of scope). Likewise leave docs/data-reference.md published-file wording (lines 133, 391, 419) untouched unless tests/test_offsets_docs.py requires otherwise; if the implementer judges data-reference line 133 or 419 as describing the same filter, change 'clear Sentinel-2 observations' to 'observation times in the window' only if no test pins the old text (grep tests first); otherwise report it as left for a follow-up.
9. Run targeted tests: `export PATH=/opt/miniconda3/envs/accu-tracker/bin:$PATH; pytest -q tests/test_site.py tests/test_offsets_site.py tests/test_offsets_docs.py`, plus `ruff check src tests notebooks` and `ruff format --check src tests notebooks`. Leave the full suite and mypy to final verification. No commits, no installs, no framework-findings row, no published data or schema change, no em dashes in new text.

## What the tests prove
- test_popup_gives_the_reason_there_is_no_trend: other vegetation gets the left-out text, other and missing families get the three-family measured-only text, hostile input is still escaped.
- test_popup_families_match_s2_trend: dashboard.js family list equals s2_trend.FAMILIES.
- test_offsets_site needle and new offsets.html/offsets.js assertions: wording matches docs/method.md ('observation times in the window') and the old 'clear observations' phrase is gone from the page.

## Implementation Notes

## Questions
