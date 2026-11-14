---
id: st-1838
title: Colour the map by NDVI trend with a Colour by switch and legend
type: feature
priority: P2
depends_on: []
discovered_from: st-cc44
touches: [site/README.md, site/app.js, site/dashboard.js, site/index.html, site/style.css, tests/test_site.py]
exclusive: false
created: 2026-11-14
updated: 2026-11-14
---

## Description

The map at site/index.html colours WA project areas only by register change (changed this month or not), so nothing on the map shows which of the 408 mapped projects have a Sentinel-2 NDVI trend (190 do) or which way it goes; a reader has to click each polygon. Jarrod saw this in the pre-flip browser look on 2026-11-14 and approved a Colour by switch before the public flip.

Build a Colour by control beside the map with two options, NDVI trend (selected on load) and Register change (the present colouring, unchanged). In NDVI trend mode each polygon gets a class from the slope the page already computes client-side (ndviSlope in site/dashboard.js: least-squares slope of ndvi_median on year from trend-by-project.json): rising when the slope is more than +0.005 per year, falling when it is less than -0.005 per year, flat (shown as Little change) otherwise, and none when the project has no series or fewer than two years. On the data published 2026-11-14 that gives 74 rising, 61 flat, 55 falling and 218 none. The class is attached to each feature as a trend_class attribute, the same way withChangeFlag adds change_flag, so the layer renderer can be swapped without refetching data. Colours are constants in site/dashboard.js, colour-blind safe and not a red and green pair: rising [0, 158, 115], falling [204, 121, 167], flat [240, 228, 66], none the existing unchanged colour [94, 114, 128]. The static legend under the map (ul.legend in site/index.html) shows the classes of the active mode; in NDVI trend mode each label states its threshold and the number of mapped projects in the class. The page subtitle must stop saying the areas are coloured only by register changes. site/README.md gets a short section on the switch, the classes and the thresholds. The popup, the export, src/ and dbt/ are out of scope. Nothing downloads and no SDK module is added unless the switch cannot be built without one. Docs and UI text are flat factual prose with no em dashes. Tests go in tests/test_site.py, which runs site/dashboard.js under node.

## Acceptance Criteria

- [ ] site/dashboard.js exports a classifier that returns rising
- [ ] falling
- [ ] flat or none from a trend series using strict thresholds of +0.005 and -0.005 per year
- [ ] and tests/test_site.py pins the boundaries: a slope of exactly 0.005 or -0.005 is flat
- [ ] and a missing series or fewer than two years is none
- [ ] Every map feature carries a trend_class attribute as well as change_flag
- [ ] and a renderer for NDVI trend mode maps the four classes to four distinct colour constants; the register-change renderer and its colours are unchanged
- [ ] The page has a Colour by control with the options NDVI trend and Register change; NDVI trend is selected on load; changing it swaps the layer renderer and the legend without fetching any data again
- [ ] covered by a test
- [ ] In NDVI trend mode the legend lists the four classes with labels that state the thresholds and the count of mapped projects in each class; in Register change mode it lists the two existing classes
- [ ] The page subtitle no longer says the project areas are coloured only by register changes
- [ ] and site/README.md describes the switch
- [ ] the classes and the thresholds
- [ ] ruff check
- [ ] ruff format --check
- [ ] mypy src and pytest -q pass
- [ ] and no file under src/ or dbt/ changes

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-1838)

All pointers in the story are accurate: site/dashboard.js has ndviSlope, withChangeFlag, projectRenderer, CHANGE_COLOURS, escapeHtml and popupHtml; site/app.js builds the GeoJSONLayer; site/index.html has the subtitle (line 18), a meta description that also says "coloured by this month's register changes" (line 7) and a static `ul.legend` (line 26); site/style.css has `.legend`, `.swatch`, `.swatch-changed`, `.swatch-unchanged`; trend points already carry `extent` (src/export.py). No src/ or dbt/ change is needed. Nothing is installed or downloaded. Never edit stories/. Never commit. Do not run export, upload, preflip or anything on luminosity.

Trap found: least-squares slope has float noise. Two points 2020 -> 0.30 and 2021 -> 0.305 give slope 0.0050000000000000044, so a naive `slope > 0.005` calls an exact +0.005 "rising". The classifier must compare with a tolerance (SLOPE_EPSILON = 1e-9) so exact +/-0.005 is flat. Tests pin this with real point sets that produce noise (0.30 -> 0.305 and 0.50 -> 0.495).

Existing tests that must be edited (not just added to):
- test_change_flag_and_renderer in tests/test_site.py asserts the property key set equals {project_id, name, method_family, change_flag}; it must now include trend_class.
- test_app_reads_the_manifest_first_and_adds_the_project_layer_without_a_key asserts rendererField == "change_flag"; with NDVI trend selected on load it becomes "trend_class".
- The FakeElement in JS_PRELUDE has a no-op addEventListener; it must record listeners so tests can fire a "change" event. APP_HARNESS PAGE_IDS must gain "colour-by" and "legend".
- The pre-flip attribution tests (credits, DEA acknowledgment, attribution widget) and the no-trend popup test ('No NDVI trend' substring) must keep passing; the footer is untouched. README line 63's quote 'No NDVI trend for this project.' stays true.

## Steps

1. Batch 1 (site/dashboard.js core + tests): add constants TREND_THRESHOLD = 0.005, SLOPE_EPSILON = 1e-9, TREND_COLOURS {rising [0,158,115], falling [204,121,167], flat [240,228,66], none = CHANGE_COLOURS.unchanged [94,114,128]}, DEFAULT_COLOUR_MODE = "trend", COLOUR_MODES = ["trend","change"]. Add `trendClass(series)` (uses ndviSlope; null -> "none"; slope > 0.005+eps -> "rising"; slope < -0.005-eps -> "falling"; else "flat"). Change `withChangeFlag(collection, trend)` so each feature also gets `trend_class: trendClass(trend && trend[project_id])` (trend optional, so one-argument calls give "none"). Add `trendRenderer()` (unique-value on trend_class, four infos, labels Rising / Little change / Falling / No trend, defaultSymbol = none colour), `rendererFor(mode)` (change -> projectRenderer(), anything else -> trendRenderer()), `trendCounts(collection)`, `legendItems(mode, counts)`, `renderLegend(doc, mode, counts)` (fills ul#legend with li > span.swatch.swatch-<class> + text, using textContent), and `applyColourMode(layer, doc, mode, counts)` (sets layer.renderer = rendererFor(mode) and re-renders the legend; returns the mode applied). Export all of them. projectRenderer and CHANGE_COLOURS are unchanged. Tests prove: classifier boundaries (exact +/-0.005 flat, just beyond rising/falling, missing/empty/one-year/same-year/null-ndvi series none); every feature has trend_class beside change_flag and geometry identity is kept; the four colours are distinct constants and the register renderer is unchanged; legend items and counts per mode.
2. Batch 2 (popup parts B and C in popupHtml + tests): add `extentSentence(series)` and `noTrendReason(methodFamily)`, call them in popupHtml. Tests prove the three sentences for cea, project_area, mixed and missing extent, and the two reasons for a plantings family, another family and a missing family, plus that text is escaped (the apostrophe appears as `&#39;`).
3. Batch 3 (page wiring, CSS, README, full verification): index.html (control, empty `ul#legend`, subtitle and meta description), style.css (swatch classes, controls layout), app.js (initial renderer from D.rendererFor(DEFAULT), flag with trend, wire the select), test-harness changes, site/README.md section. Tests prove: Colour by select exists with NDVI trend selected on load and Register change as the other option; the legend lists four NDVI items on load and two after switching; switching swaps layer.renderer without any new fetch call; subtitle no longer says coloured only by register changes; CSS swatch colours equal the JS constants; README covers the switch, classes, thresholds and both popup sentences.
4. Run the four checks separately: `conda run -n accu-tracker ruff check src tests notebooks`, `conda run -n accu-tracker ruff format --check src tests notebooks`, `conda run -n accu-tracker mypy src`, `conda run -n accu-tracker pytest -q`. Confirm `git status` shows no file under src/ or dbt/ changed and nothing under stories/ edited.

## Implementation Notes

- 2026-11-14T13:18:23.052Z: The CLI split each --ac on its commas, so the checkbox list above is fragmented. The six intended criteria are: (1) classifier with strict thresholds of +0.005 and -0.005 per year returning rising, falling, flat or none, boundaries pinned in tests/test_site.py; (2) every feature carries trend_class as well as change_flag and an NDVI trend renderer maps the four classes to four distinct colour constants, register-change renderer unchanged; (3) Colour by control with NDVI trend (selected on load) and Register change, swapping renderer and legend with no refetch, covered by a test; (4) legend shows thresholds and per-class counts in NDVI trend mode and the two existing classes in Register change mode; (5) subtitle and site/README.md updated; (6) ruff, ruff format, mypy and pytest pass and nothing under src/ or dbt/ changes.
- 2026-11-14T13:19:41.365Z: Scope added by Jarrod on 2026-11-14 before planning finished (his 'go' to the two popup items offered with this story). (7) Where the trend was measured: under the NDVI trend line the popup says 'Measured inside the project's Carbon Estimation Areas.' when the series' points carry extent cea and 'Measured over the whole project area.' when they carry extent project_area; a series with both says 'Measured over a mix of Carbon Estimation Areas and the whole project area.'. (8) Why there is no trend: the popup keeps the sentence 'No NDVI trend for this project.' and adds a reason from the feature's method_family: for environmental plantings and plantation forestry, 'It was left out of the Sentinel-2 run.'; for every other method, 'NDVI is measured only for environmental plantings and plantation forestry projects.'. Both are covered by tests in tests/test_site.py and described in site/README.md. The popup is therefore in scope for these two lines only.

## Questions
