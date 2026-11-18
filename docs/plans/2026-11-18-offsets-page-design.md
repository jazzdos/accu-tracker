# WA offsets page design

Jarrod approved this design on 2026-11-18. It publishes the WA Offsets Register work of epic st-64d0 (design `docs/plans/2026-11-15-offsets-register-design.md`) as a second page on the existing site.

## Licence decision

On 2026-11-18 Jarrod ruled that the SLIP map service layer's licence statement, "Creative Commons Non-Commercial (Any)", governs the WA Offsets Register layer DWER-078, read as CC BY-NC 4.0. DWER was not asked. The conflicting statements are set out in `docs/research/2026-11-15-wa-offsets-register-licence.md`; the catalogue's Custom (Active Acceptance) agreement asks for prior permission to publish, and this ruling accepts that risk.

The offsets row in `data/SOURCES.md` changes `redistribute_public` from false to true, with the decision cited in its Notes cell. The Licence, Fetch date and Checksum cells stay as first recorded, following the CEA change of 2026-11-14 (story st-7eb6). `accu-tracker ingest offsets` already keeps an existing row's licence and `redistribute_public` as written, so the monthly run does not revert the change.

Every published offsets file and the page credit DWER under CC BY-NC 4.0 and state that the data was modified.

## Approaches considered

1. A separate page, `site/offsets.html`, linked from the ACCU page. Chosen: the ACCU page, its tests and the monthly ACCU publish stay as they are.
2. A second layer and section on the ACCU page. Rejected: it grows the 753-line `dashboard.js`, and an offsets bug could break the ACCU dashboard.
3. Downloads only (GeoPackage and CSV). Rejected: it is not a website.

## Published fields

Only an allowlist of fields is published. The register's `proponent` column and the free-text fields that can name a person (delivery agent, security and governance arrangements, rationale, offset conditions, offset and project location text) are left out; clause 10 of the licence agreement says the material may contain personal information. The offset's own development project name and number are also left out.

- `offsets-<sha8>.geojson`: one feature per current offset (557 at as_of 2026-11-15), dissolved, simplified in EPSG:7844 with the ACCU export's tolerance, transformed once to EPSG:4326. Properties: `offset_id`, `offset_type`, `statutory_part`, `offset_bioregions`, `stated_area_ha`, `computed_area_ha`, `decision_year`, `trend_class`, `slope_per_year`, `is_small_site`.
- `offset-trend-<sha8>.json`: NDVI by offset and year (2017 to 2026) from `marts.fct_offset_vegetation_trend`: `offset_id`, `year`, `ndvi_median`, `valid_fraction`, `observation_count`.
- `offset-overlap-<sha8>.json`: rows of `marts.fct_offset_accu_overlap` (7 at present): `offset_id`, `project_id`, `project_name` (the ACCU project name from the CER register), `overlap_ha`, `share_of_offset`, `share_of_project`, `touches_cea`, `is_sliver`.

## Export

`accu-tracker export` writes the three offsets files the same way it treats `cea.geojson`: only when the offsets row is `redistribute_public` true, and otherwise it skips them and records why in the manifest. It also skips them, with a recorded reason, when the offsets marts or the curated offsets geometry are absent, so an export on a data root that has never built offsets still succeeds. The manifest keeps `format_version` 1 and adds, per offsets file, the offsets `as_of`, source and target CRS, area CRS and units, simplification tolerance, licence (`CC BY-NC 4.0`) and attribution text.

## Page

- `site/offsets.html` and `site/offsets.js`, sharing `style.css`, `config.js` and the pinned ArcGIS Maps SDK with the ACCU page. A link joins the two pages.
- A map of the offsets coloured by trend class (rising, falling, flat, none), with a legend.
- Selecting an offset shows its NDVI by year.
- A sortable table of all offsets, and the overlap list with each ACCU project's id and name and a link to the ACCU page.
- A footer crediting DWER under CC BY-NC 4.0, plus the CER, DEA and Esri credits the ACCU page carries.
- When the manifest has no offsets entries the page says so instead of failing.
- `accu-tracker preflip` checks the offsets page credits; `.github/workflows/site.yml` invalidates the new files.

## Data flow and going live

1. After the code stories merge, main is pushed, which deploys the page through `site.yml`.
2. On luminosity, with an ops-log entry written first, the checkout is fast-forwarded and `accu-tracker export` and `accu-tracker upload` run by hand, so the data appears before the 2 December timer run.
3. Each later monthly publish includes the offsets files. Because the offsets steps run after the ACCU export, they carry the offsets build of the month before.
4. The NDVI figures stay those of the 2026-11-18 run until `accu-tracker s2 run --subject offsets` runs again.

Jarrod's approval of 2026-11-18 covers the push and the manual export and upload on luminosity.

## Testing

- Export tests on the fixture: offsets files present when the row is true, absent with a recorded reason when it is false or the marts are missing, properties exactly the allowlist, and no fixture proponent or free-text value in any published byte.
- Page tests in the style of `tests/test_site.py`: the credits, the data file names read from the manifest, no key in the page, and the empty-manifest message.
- Preflip tests for the offsets page credits.
- The full suite runs as the gate of every story.

## Stories

Epic: publish the WA offsets register on the site. Children, in order: record the licence ruling; export the offsets files; build the offsets page; go live (push, export and upload on luminosity).
