---
id: st-48a2
title: Show the selected offset in a side panel with highlight and NDVI chart
type: feature
epic: st-7690
priority: P1
complexity: hard
depends_on: [st-26c2]
touches: [site/README.md, site/offsets.html, site/offsets.js, site/style.css, tests/test_offsets_site.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 4 of the offsets page v2 epic. Fixes finding F1 ("clicking a site brings up no information"): on 2026-11-19 the click selected the offset, but the detail was written below the fold and the map showed no highlight. Design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 4 (D7, D8).

In `site/offsets.html`, `site/offsets.js` and `site/style.css`:
- Layout: on a wide screen the map and a detail panel share a row (map about two thirds), the panel at the map's height (`.map` is `clamp(320px, 60vh, 640px)`, style.css:86-90) and scrolling on its own; on a narrow screen the panel sits under the map and `scrollIntoView` brings it into view on selection.
- Selection: a click on a polygon (or a point, once story 5 adds them; keep the hit test over a list of layers), or on an id in the offsets table, calls `select`. Highlight the selected feature with the SDK's `layerView.highlight` and clear the previous handle. A "Zoom to site" button calls `view.goTo` on the selected feature's geometry. A click on empty map keeps the selection.
- Panel: the existing detail fields (`renderDetail`, offsets.js:522-551) plus `mk_p_value` and `fitted_years` from story 2, then an inline SVG chart of NDVI median by year built from the `offset-trend` rows: fitted years filled, excluded years (before the decision year or under 3 observations; the rule in the dbt `in_window` CTE) hollow grey, the Theil-Sen line over fitted years with intercept = median(y - slope * x) computed in the page, and a dashed vertical line at the decision year. Caption: slope per year, p-value, number of fitted years. The SVG has `<title>` and `<desc>`; the NDVI table stays under it. No chart library; build nodes with `createElementNS`, not `innerHTML` (the existing test bans `innerHTML`).
- Trust cues: as-of date and the imagery window (1 August to 31 October, 2017 to 2026) in the header; links to the published data files from the manifest in the data section; a plain statement that NDVI shows greenness, not species, condition or cause, and that a trend flags change, not why.

The JS tests run under node with a fake document and fake SDK (`tests/test_offsets_site.py:655-770`); extend the fakes for `highlight`, `goTo` with a geometry and `createElementNS`. Check the page in a browser with real data via story 1's preview and record what was checked in the story notes. Follow the dataviz skill for the chart.

## Acceptance Criteria

- [ ] A node test clicks a polygon hit and asserts the panel fills, `highlight` is called once with that feature, and a second selection removes the first highlight handle
- [ ] A node test clicks an id in the offsets table and asserts the same selection and highlight
- [ ] A node test clicks "Zoom to site" and asserts `view.goTo` is called with the selected feature's geometry
- [ ] A node test renders the chart for a fixture offset and asserts the count of filled points equals `fitted_years`, hollow points equal the remaining rows, one fit line and one decision-year line exist, and the caption text contains the slope, the p-value and the year count
- [ ] A test recomputes the fit-line intercept in Python from the fixture rows and matches the page's value within 1e-9
- [ ] `site/offsets.html` contains the as-of element, the imagery window text, the NDVI limits statement and a data-files list; `OFFSET_PAGE_IDS` and its test are updated
- [ ] `grep -n innerHTML site/offsets.js` returns nothing
- [ ] Story notes record a browser check at 1280 px and 390 px widths against real data
- [ ] pytest -q passes

## Implementation Plan

# st-48a2 plan: selected-offset side panel, highlight, zoom to site, NDVI chart, trust cues

Worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-48a2` (branch `story/st-48a2`). The story's touches are `site/**` and `tests/test_offsets_site.py`. `tests/test_site.py` (shared `JS_PRELUDE`, `FakeElement`, `fakeDocument`) is outside them and stays unchanged, so every fake extension goes into `tests/test_offsets_site.py`.

## Checked pointers and constraints

- **Detail renderer.** `renderDetail` is at `site/offsets.js` 535-564, inside `renderPage` (477-616). The story cites 522-551, but st-26c2 moved it.
- **Map height and shared rule.** `.map` height `clamp(320px, 60vh, 640px)` is at `site/style.css` 86-90 and is shared with `index.html`.
- **Fakes.** The fake SDK is `PAGE_HARNESS` at `tests/test_offsets_site.py` 694-808. `fakeDocument(PAGE_IDS)` is used at 779, 891, 961, 1011, 1048 and 1301.
- **Bans that must keep passing.**
  - No `innerHTML`, `outerHTML`, `insertAdjacentHTML` or `document.write`.
  - No text matching `\.remove(All|Many)?\(` in `offsets.js`. This ban is also in `tests/test_site.py` for every `site/*.js`, so the highlight handle is released through `handle["remove"]`, at one documented place, with a test.
  - No match of `\bui\s*[.:]`.
  - `0.005` and `TREND_THRESHOLD` must not appear in `offsets.js`.
  - The only `data/...` literal allowed is `data/manifest.json`.
  - `SDK_MODULES` stays at 4.
  - `footer#credits` is unchanged.
  - Exactly one `goTo` on load, and map `mutations == []`.
- **The page mirrors the dbt `in_window` rule** (`dbt/models/marts/fct_offset_vegetation_summary.sql` 45-62):
  - a year is fitted when `observation_count >= min_observations` (dbt var 3) and `ndvi_median` is not null;
  - and `decision_year` is null or `year >= decision_year`.
  - The export's `offset-trend` rows come from the same `marts.fct_offset_vegetation_trend`.
- **Imagery months.** "1 August to 31 October" is `WINDOW = ("08-01", "10-31")` in `src/accu_tracker/budget.py:36`. The years come from the manifest `offset-trend` `window_start` and `window_end`: 2017-01-01 and 2020-12-31 in the stub, 2017-08-01 and 2025-10-31 in the fixture.
- **Chart colours** were validated with the dataviz validator against the page surfaces:
  - fitted series `#2a78d6` light (on `#ffffff`) and `#3987e5` dark (on `#14191e`) pass all checks;
  - excluded points use grey `#55626e` light and `#a3afb9` dark, the `--muted` text tokens;
  - the grey is a de-emphasis neutral, not a categorical slot, so its chroma-floor FAIL is expected. Its CVD separation from the series (ΔE 16) and its contrast (3:1 or better) pass;
  - fitted and left-out points are also told apart by shape (filled or hollow) and named in a key.

## Steps

1. **Layout, trust cues and data files** (`site/offsets.html`, `site/style.css`, `site/offsets.js`, `tests/test_offsets_site.py`).
   - HTML:
     - The header gains the imagery window text "Sentinel-2 imagery from 1 August to 31 October each year, `<span id="imagery-years">`" and a `p#ndvi-limits` statement.
     - Notices stay above a new `.map-row`, which holds the map column (map, legend, summary) and `section#detail-panel` (heading, hint, hidden `button#zoom-to-site`, `dl#offset-detail`, hidden `figure#offset-chart`, the NDVI table and the method text).
     - The data section gains `ul#data-files`.
   - CSS:
     - `--map-height` is used by `.map` and the panel.
     - At `min-width: 900px` the row is `2fr 1fr` and the panel is map height with `overflow-y: auto`.
   - JS:
     - new `imageryYears`, `dataFileLinks` and `renderDataFiles`;
     - `renderPage` fills these and starts the zoom button and the chart hidden.
   - Test fakes:
     - `OFFSETS_FAKES` gives `FakeElement` a `scrollIntoView` recorder and adds `offsetsDocument(ids)` with `createElementNS`;
     - all six `fakeDocument(PAGE_IDS)` calls switch to it.
   - Tests prove:
     - every new id exists with the right tag;
     - the header holds the as-of element, the window text (tied to `budget.WINDOW`) and the limits statement;
     - the layout order is right and the CSS rules exist;
     - the imagery years and data-file hrefs are right on the stub and on the real export.
2. **NDVI chart and detail fields** (`site/offsets.js`, `site/style.css`, tests).
   - Functions: `MIN_OBSERVATIONS = 3`, `SVG_NS`, `median`, `isFittedYear`, `chartModel` (with the intercept as the median of y minus slope times year over the fitted years, where the slope is the exported one), `formatPValue`, `chartCaption` and `renderChart`.
   - SVG content: `role="img"`, title and desc, grid, ticks, a dashed decision line only when the decision year is inside the measured years, one fit line when the slope exists and at least 2 years are fitted, and points (filled or hollow) with a hit circle and a `<title>` tooltip.
   - Outside the SVG: an HTML key and a `figcaption`.
   - The detail list gains "Mann-Kendall p-value" and "Fitted years".
   - Tests prove:
     - AC4, on fixture offsets 900001, 900010 and 900006: filled points = `fitted_years`, hollow points = the other rows, one fit line and one decision line, caption text, and every SVG node built with `createElementNS`;
     - AC5: Python recomputes the intercept within 1e-9 for every fixture offset, also the fitted-year list, and the Theil-Sen slope from those years, which proves the mirrored rule picks dbt's years;
     - `MIN_OBSERVATIONS` equals the dbt var and the SQL default;
     - the p-value format;
     - the stub's count-mismatch note and the early decision year.
3. **Selection, highlight, zoom and scroll** (`site/offsets.js`, `PAGE_HARNESS`, tests).
   - `renderPage(doc, data, options)`:
     - gains `onSelect` listeners;
     - calls `scrollIntoView` on the panel (`block: "start"` when `options.isNarrow()`, else `"nearest"`);
     - `main` passes `isNarrow` from `matchMedia(NARROW_QUERY)`, with `NARROW_QUERY = "(max-width: 899px)"` mirroring the CSS breakpoint.
   - `initMap`:
     - hit tests with `{ include: selectable }` over `selectable = [layer]`;
     - `createHighlighter(view, layers)` queries the feature by `offsetWhere(id)` (quotes escaped), highlights `features[0]` through `view.whenLayerView(layer).highlight`, and releases earlier handles;
     - a token drops stale selections;
     - the zoom button calls `view.goTo(geometry)`;
     - a selection made before the map is ready is applied.
   - Fakes: `queryFeatures`, `whenLayerView`/`highlight` handles with a removed flag, `goTo(target)` recording, `hitTest(event, options)` recording, and `newRecord()`.
   - Tests prove:
     - AC1 (polygon click: panel fills, one highlight with that feature, a second click releases the first handle, an empty click keeps the selection);
     - AC2 (table id click);
     - AC3 (zoom button: `goTo` gets the selected geometry);
     - two selections in one tick leave one live handle;
     - a selection made before the map is ready is highlighted once the map is up;
     - the narrow and wide scroll options;
     - `offsetWhere` escaping;
     - exactly one `handle["remove"]` in the source, and `mutations == []`.
4. **README and checks** (`site/README.md`):
   - Selection, chart, trust-cue and data-file paragraphs, plus browser-check bullets. Every needle in `tests/test_offsets_docs.py` is kept, with no em dash.
   - `grep -n innerHTML site/offsets.js` prints nothing.
   - Full gate in AGENTS.md order.
5. **Browser check against real data** (batch 2):
   - Copy luminosity `curated/` read-only to the scratchpad. Rebuild dbt and export from the worktree into that scratch data root. Copy the manifest and its listed files into the gitignored `site/data/`. Serve on 127.0.0.1:8000.
   - Check in Chrome at 1280 px and 390 px. Use an iframe harness in `site/data/` if the window cannot go below about 500 px.
   - Record the result with `story note st-48a2 --body ...`.
   - If any step is blocked, report it and leave the AC unchecked. Never fabricate the check.

No geospatial-framework touchpoint is expected. If one comes up, it goes in `docs/research/framework-findings.md` in the same task.

## Implementation Notes

- 2026-11-19T09:26:27.371Z: Browser check, 2026-11-19, Chrome via the claude-in-chrome tools, page served at http://127.0.0.1:8000/offsets.html (python http.server on site/).

Data: copy of luminosity's curated folder (read-only rsync), rebuilt locally with this branch's dbt models (accu-tracker dbt build passed in full) and exported locally with accu-tracker export. Offsets as of 2026-11-15 (files.offsets.offsets_as_of); export manifest generated_at 2026-11-19T09:22:11+00:00; 557 offsets, legend counts Rising 59, Falling 20, No clear trend 315, Not tested 163. The manifest has the four offsets entries (offsets, offset-trend, offset-overlap, offset-trend-sensitivity). Files were copied into the gitignored site/data/.

1280 px (window.innerWidth 1280, seen directly in the page):
- Header shows "Offsets as of 2026-11-15", "Sentinel-2 imagery from 1 August to 31 October each year, 2017 to 2026" and the NDVI limits statement (greenness only, not species, condition or cause): seen.
- Polygons drawn coloured by trend class, legend with counts, basemap notice shown as expected (no key locally): seen.
- Panel beside the map at the map's height (both 454 px tall at x 99 and 816), scrolls on its own (scrollHeight 1922 vs clientHeight 454): seen.
- Click on a polygon (offset 7070) filled the panel and drew the highlight; click on another (offset 944) moved the highlight and cleared the first; click on empty map kept offset 944 selected and highlighted: seen.
- Zoom to site zoomed the map to offset 944, then to offset 4273 (selected by table id click) with its polygons outlined: seen.
- Chart for offset 4273 (decision year 2018, rising): 9 filled fitted points, hollow 2017 point (left out, before the decision year), blue fit line, dashed "Decision 2018" line, legend, caption "Theil-Sen slope +0.0338 NDVI per year, Mann-Kendall p <0.001, 9 fitted years.": seen. Hover tooltips: the native SVG tooltip does not show in screenshots, so I read the title elements instead (for example "2017: NDVI median 0.31, 6 observations, left out: before the decision year" and "2018: NDVI median 0.38, 14 observations, fitted"); the pointer was placed over the hollow point but the tooltip itself was not seen on screen. Offset 4022 (decision 2018, 2017 left out) was also checked through its table id click and title elements.
- Table id click (4273, then 4022) selected the offset and filled the panel; the map scrolled into view; the highlight on 4273 was seen after Zoom to site: seen.
- Data-files section lists manifest.json and the four offsets files; all 5 links answered HTTP 200 to a HEAD fetch from the page (manifest.json was fetched, not opened in its own tab): seen.
- Console: no errors from offsets.js. The only console entry was an exception from a Chrome extension (evmAsk.js, "Cannot redefine property: ethereum"), not from the page.
- No horizontal page scroll: documentElement.scrollWidth 1265 with innerWidth 1280 (15 px scrollbar).

390 px: this Chrome window cannot go below 606 px, so I used the iframe harness (site/data/check-390.html, gitignored, a 390 by 844 iframe of ../offsets.html; iframe innerWidth 390):
- Panel stacks under the map (map at y 456 to 962, legend, then panel at y 1282, both 343 px wide, panel without its own scroll): seen.
- Table id click (4273) scrolled the panel into view (iframe scrollY went from 29922 to 1282, panel top at 0): seen. The click was dispatched with element.click() inside the iframe, not a mouse click.
- Chart fits without clipping (svg 343 px wide inside a 343 px panel, rightmost chart element at 359 of 359): seen.
- No horizontal page scroll: scrollWidth 375 with innerWidth 390 (15 px scrollbar): seen.

Defect found and fixed: the panel's NDVI-by-year table broke words mid-word ("Yea/r", "201/7", "Observati/ons") at 390 px and "Yea/r" at 1280 px, because the global overflow-wrap: anywhere on cells shrinks the minimum column width. Added a #offset-ndvi-table th, td rule (overflow-wrap: normal, 6 px padding) in site/style.css and test_offsets_panel_year_table_does_not_break_words in tests/test_offsets_site.py (failed before the fix, passes after; tests/test_offsets_site.py 49 passed). Re-checked in the browser: at 390 px and at 1280 px the headings and years stay whole and the table fits its wrapper (no sideways scroll). The fix is uncommitted in the worktree.
- 2026-11-19T10:07:00.396Z: build-flow done: ruff, mypy clean; pytest 1485 passed, 1 skipped. Committing and closing.
