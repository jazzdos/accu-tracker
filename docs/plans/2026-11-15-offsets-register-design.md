# Design: WA offsets register as a second tracked register (local first)

- Date: 2026-11-15
- Status: approved by Jarrod 2026-11-15 in a brainstorm session: four decisions (purpose, audience, NDVI scope, structure), then three design sections, then the whole design. Not yet decomposed into stories.
- Branch: written in the main checkout, uncommitted. No worktree was made for the document; implementation worktrees are made per story by the story CLI.
- Base: `main` at `7b4656b`, CI green (959 passed, 1 skipped)
- Inputs: `docs/plans/2026-10-29-design.md`, `docs/plans/2026-10-30-stage-2-design.md`, `AGENTS.md`, three scout reports of 2026-11-15 (pipeline seams, project documents, public offsets registers) and two read-only queries of the WA service made the same day (see Sources checked)

## Goal

Add the Western Australian Offsets Register as a second register beside the ACCU register: a monthly snapshot, a change history per offset, Sentinel-2 NDVI trends on land-based offset sites, and a table of overlaps with ACCU project areas as a by-product. The stage is local first. Nothing about offsets is exported or published until the licence is settled and Jarrod sets the source row to redistributable.

*Update 2026-11-18: Jarrod ruled that the licence is the SLIP layer's Creative Commons Non-Commercial (Any), read as CC BY-NC 4.0; DWER was not asked; the offsets row in data/SOURCES.md is now `redistribute_public` true. The stage statement above is superseded. See `docs/plans/2026-11-18-offsets-page-design.md`, section 'Licence decision'.*

## Decisions taken in the design session

| Question | Decision | Declined |
| --- | --- | --- |
| Main purpose | A second tracker: monthly register changes plus NDVI on offset sites, beside the ACCU work | Overlap with ACCU areas as the core (it stays, as a by-product); a context layer with no history or NDVI |
| Audience | Local first, public later if the licence check comes back clean | Public companion from the start; private working tool only |
| NDVI scope | All land-based offsets, Part IV and Part V, every type with a site | Part IV only; only rehabilitation, restoration and on-ground management |
| Structure | Next stage in this repo: own ingest module, history tables and outputs; only the NDVI subject selection is generalised | A fork into a sibling repo; a new repo from the framework template with a shared engine |
| Local view | A GeoPackage for a desktop GIS | Notebook maps; the site running locally with an offsets layer (needs a rule change) |
| NDVI window | The single 1 August to 31 October window of the ACCU run, with each offset's bioregion recorded | A window per region |

## What the register holds

Checked on 2026-11-15 against the public map service (attribute table and layer metadata, no geometry fetched). Counts move, since the catalogue says the register updates daily.

- Layer: `Offsets Register - Offsets (DWER-078)`, layer 58 of `SLIP_Public_Services/Environment/MapServer` on `public-services.slip.wa.gov.au`. Polygons, spatial reference EPSG:7844. ArcGIS Server 12.1. Query formats JSON, geoJSON and PBF. Pagination supported, `maxRecordCount` 10000. No login needed to query.
- Grain: 1,813 polygon rows, 557 distinct offset IDs (`o_id`), 380 projects, 380 decisions. Each offset ID belongs to exactly one project. Attributes are constant across the polygon rows of an offset, except `p_rimpact` in 2 offsets. Rows per offset: median 1, 90th percentile 6, maximum 74.
- The row `id` values ran from 1196402 to 1198235 and look regenerated, so they are not a key. `p_version` and `o_loc_id` are blank on every row and `p_status` is `Published` on every row.
- Every field is text, areas and dates included. `o_type` arrives wrapped in single quotes and holds comma-joined multiple types.
- Statutory process, by offset: Part V clearing 504, Part IV environmental impact assessment 53. `d_mstmtno` is blank for 504 offsets.
- Type, by offset: land acquisition 254, rehabilitation 207, on-ground management 37, land acquisition with on-ground management 23, other 6, offset funds with on-ground management 6, on-ground management with rehabilitation 5, restoration 4, and smaller combinations.
- Fund-only offsets: 4 offsets on 65 polygon rows, whose location text describes a fund. Land-based offsets: 553, on 1,748 polygon rows.
- Stated area (`o_area`, repeated on every polygon row of an offset, so it is counted once per offset here): 62,011 ha over the 540 land-based offsets that state one. Median 6.2 ha, 10th percentile 0.44 ha, 90th percentile 140 ha, maximum 18,000 ha. 84 offsets state under 1 ha and 13 state none. The true polygon area is unknown until the geometry is fetched.
- Condition status, by offset: current 450, complete 107.
- Decision dates: from 2006. 214 offsets were decided before 2018, 333 from 2018 to 2026, and 10 carry the placeholder date 2100-01-01.
- Bioregion (`o_bioreg`, can hold several): Swan Coastal Plain 272, Avon Wheatbelt 114, Jarrah Forest 95, Warren 21, Esperance Plains 20, Geraldton Sandplains 17, Mallee 8, Pilbara 4, and 8 across Coolgardie, Dampierland, Murchison, Victoria Bonaparte and one marine province; 3 blank. The register is concentrated in the south-west.

Fields of the Offsets layer (name, alias):

| Field | Alias | Field | Alias |
| --- | --- | --- | --- |
| `p_id` | Project ID | `d_mstmtno` | Ministerial statement or Clearing permit number |
| `p_number` | Project number | `o_con_st` | Condition status |
| `p_name` | Project name | `o_id` | Offset ID |
| `p_status` | Published Status | `o_type` | Type |
| `p_p_status` | Project status | `o_rationle` | Rationale |
| `p_version` | Project version | `o_sec_arg` | Security arrangements |
| `p_propnent` | Proponents | `o_loc_id` | Offset location ID |
| `p_location` | Project location | `o_loc_text` | Offset location |
| `p_bioreg` | Project bioregions | `o_area` | Approved offset area (ha) |
| `p_ass_crt` | Assessment criterion | `o_bioreg` | Offset bioregions |
| `p_rimpact` | Residual impact | `o_gov_argmt` | Governance arrangements |
| `p_off_con` | Offset conditions | `o_del_agent` | Delivery agent |
| `p_s_proc` | Statutory process | `d_id` | Decision ID |
| `p_area` | Approved project area (ha) | `d_date` | Decision date |

Reported by the research scout and not rechecked: the register's about page calls it "a central public record of all offset agreements in Western Australia"; the layer description says it lists offsets required under Part IV and Part V of the Environmental Protection Act since 1 July 2011; the catalogue record gives the update frequency as daily and first publication as 18 April 2019; a second layer, Projects (DWER-079, layer 59), held 7,245 rows.

## Licence

The licence is stated three ways and none has been read in full: "Custom (Active Acceptance)" on the WA catalogue record, "Creative Commons Non-Commercial (Any)" in the map service description, and not specified on the data.gov.au copy (the last from a search snippet). Reading the terms is the first task of the stage and comes before the first fetch. The `data/SOURCES.md` row records the licence as stated, with the conflict in its notes and `redistribute_public` false. Only Jarrod changes that value.

*Update 2026-11-18: Jarrod ruled that the licence is the SLIP layer's Creative Commons Non-Commercial (Any), read as CC BY-NC 4.0; DWER was not asked; the offsets row in data/SOURCES.md is now `redistribute_public` true. The paragraph above is the earlier reading. See `docs/plans/2026-11-18-offsets-page-design.md`, section 'Licence decision'.*

## Design

### 1. Scope

In: the Offsets layer; a monthly snapshot; a change history per offset; NDVI on land-based offsets; an overlap table against ACCU project areas; a GeoPackage for local viewing.

Out for this stage: the Projects layer (development footprints); the Commonwealth register and other states; export tables and a site layer; any statement on whether an offset is being delivered or whether a project's credits are justified.

### 2. Source and ingest

- A new module `src/accu_tracker/offsets.py` and command `accu-tracker ingest offsets --yes`, following the precedent of `cea.py`. Nothing downloads without `--yes`.
- The fetch asks the service for its row count, pages through the query endpoint in a fixed order, and refuses to store a snapshot whose row count does not match.
- Raw responses are stored append-only under `raw/offsets/<as_of>/` with one manifest line in `manifest/fetches.jsonl`. A re-download whose checksum matches an existing snapshot is discarded, as for the other sources, though the responses may not be byte-stable.
- The CRS is taken from the response or asserted against the layer metadata with `geoframe.crs.expect_epsg`. It is never assumed from coordinates.
- Curation dissolves the polygon rows of each offset into one geometry, repairs invalid polygons and counts the repairs, and writes a GeoParquet in EPSG:7844 with a normalised geometry fingerprint per offset.

### 3. History model

- The key is the Offset ID.
- Staging (`stg_offsets`) strips the quote marks, splits multi-type values into type flags, casts areas and dates, and turns the placeholder date into null with a flag. A missing or renamed field fails by name.
- `dim_offset`: type-2 history per offset. Tracked: type, condition status, stated area, security arrangements, governance arrangements, delivery agent, decision date and number, the parent project's number, name, proponent, status and statutory process, and the geometry fingerprint, so a boundary change opens a history row. `p_rimpact` is not tracked per offset because it varies within two offsets.
- `fct_offset_area`: per offset and snapshot, the stated area, the area computed in EPSG:3577, the polygon count and the bioregion.
- `fct_offset_changes`: what changed each month, in the shape of `fct_register_changes`.
- History starts at the first snapshot. The register does not offer its own past states.
- History is reproducible from the raw snapshots, as the register history is under `accu-tracker dbt snapshot-all`.

### 4. NDVI on offset sites

- Subject set: every offset except those whose only type is offset funds. One unit of work is one offset in one year.
- A second loader beside `s2_trend.load_subset` returns the same record shape the engine already takes (identifier, family, year, area, geometry, extent), with the offset type as the family, the decision year in place of the registration year, and extent `offset_site`. The engine itself is not changed.
- Results go to their own Parquet file. The ACCU trend file and tables are not touched.
- Measurement is the same as the ACCU run: Sentinel-2 ARD at 10 m, 1 August to 31 October, 2017 to 2026, the same cloud mask, the EPSG:3577 grid.
- `fct_offset_vegetation_summary`: Theil-Sen slope per offset, and mean NDVI before and after the decision year where both sides exist. Offsets decided before 2018 have no years before the decision.
- Small sites are measured and flagged by pixel count. The minimum is set after the first snapshot shows the real polygon sizes. A site with no land pixels (the marine province, for example) gets no trend and a stated reason.
- The window suits the south-west, where almost all offsets are. For the few northern and arid offsets it falls in the dry season; the bioregion is recorded and the documentation states the limitation.
- The download is estimated with the existing budget tool and put to Jarrod before any fetch. The run is on luminosity under the memory limit and cap used for the ACCU run.

### 5. Overlap with ACCU areas

- One table of offset and ACCU project pairs whose dissolved polygons intersect, computed in Python at curation in EPSG:3577: the shared area in hectares, its share of the offset, its share of the project, and whether it touches a Carbon Estimation Area.
- It states geometry only. It makes no claim about eligibility or additionality, in line with the 2026-10-29 design.
- Slivers are kept and flagged below a minimum area set in the plan.

### 6. Local view: GeoPackage

- One command writes a GeoPackage under the local data root: a layer of dissolved offset polygons in EPSG:7844 carrying type, statutory process, condition status, stated and computed area, decision date, bioregion, slope, trend class and pixel-count flag, and a table of overlaps.
- The file is local. The upload step never reads its directory, and a test asserts the export carries no offsets table while the source row is false.

### 7. Monthly run

- The offsets steps (ingest, curate, load, history, build) run after the ACCU steps and after the ACCU publish. A failure of the WA service therefore cannot hold the public ACCU site.
- A large swing in offsets appearing or vanishing raises the same kind of mass-change warning the register has, with the detail kept.
- NDVI is not part of the monthly run. It is run by hand after a download decision.

### 8. Testing

- A made-up fixture in the service's response shape: several polygons per offset, quoted values, a multi-type value, a fund-only offset, a placeholder date and an invalid polygon. A second fixture snapshot with a changed attribute, a changed boundary, a new offset and a removed offset.
- `pytest -q` builds both registers on fixtures with no network.
- dbt tests: offset ID unique in the dimension's current rows; an offset ID maps to one project; tracked attributes do not differ between the polygon rows of an offset.
- The loader is tested on fixture polygons with no raster download.
- The overlap is tested with a fixture offset that intersects a fixture ACCU boundary.
- The GeoPackage test opens the file and checks its layers, columns and CRS.
- The existing ACCU tests pass unchanged.

### 9. Order of work

1. Read the licence terms and write them up in `docs/research/`. Add the `data/SOURCES.md` row.
2. Ingest command against the offline fixture. The first real fetch runs on luminosity after Jarrod's say-so, with an estimate of its size given first.
3. Staging, history, the area table and the monthly change list. A profile of the first snapshot in `docs/research/`.
4. Offsets steps in the monthly run.
5. NDVI loader, then the download estimate. After Jarrod's decision, the run on luminosity and the summary table.
6. Overlap table and GeoPackage command.

### 10. Publishing later

Not built in this stage. If the licence clears and Jarrod sets the row to true, a later stage adds optional export tables on the precedent of `cea` (skipped, not refused, while the row is false) and a second map layer.

*Update 2026-11-18: Jarrod ruled that the licence is the SLIP layer's Creative Commons Non-Commercial (Any), read as CC BY-NC 4.0; DWER was not asked; the offsets row in data/SOURCES.md is now `redistribute_public` true. The condition above is met; the export of offsets tables is still not built. See `docs/plans/2026-11-18-offsets-page-design.md`, section 'Licence decision'.*

## Approvals needed during implementation

- The first real fetch from the WA service, on luminosity.
- The Sentinel-2 download, after the budget estimate.
- Any change to `redistribute_public` for the offsets row.

*Update 2026-11-18: Jarrod ruled that the licence is the SLIP layer's Creative Commons Non-Commercial (Any), read as CC BY-NC 4.0; DWER was not asked; the offsets row in data/SOURCES.md is now `redistribute_public` true. That change was made on 2026-11-18. See `docs/plans/2026-11-18-offsets-page-design.md`, section 'Licence decision'.*

- Any edit to the monthly unit on luminosity, with an ops-log entry written first.
- Nothing is installed. If writing a GeoPackage needs a package the environment lacks, that goes to Jarrod.

## Open items for the plan

- The response format to store: Esri JSON, which states its spatial reference in the response, or GeoJSON, which does not.
- The `as_of` convention for a source with no published date (the fetch date, in the convention the manifest already uses).
- Whether `accu-tracker dbt snapshot-all` is extended to the offsets history or a parallel driver is added.
- The geometry fingerprint: how coordinates are normalised so that vertex order and precision noise do not open false boundary changes.
- Which slope feeds the trend class in the GeoPackage. The summary table uses Theil-Sen; the site classes ACCU projects from a least-squares slope with thresholds of plus and minus 0.005 per year.
- The minimum pixel count and the minimum overlap area.
- Whether `AGENTS.md` gains `raw/offsets/<as_of>/` in its append-only rule and a line for the offsets row in its sources rule.

## Risks

- The licence may never allow republishing, in which case this stays a local tool.
- The download size is unknown until the estimate.
- Some polygons may not be managed sites, for example a regional polygon for on-ground management. The first snapshot profile checks this.
- Monthly snapshots miss changes made and reversed within a month.
- Raw responses may differ byte for byte with no real change, so false boundary changes are a risk to test for.
- The repo and the site are named for ACCU. No rename is planned.

## Framework findings

Every geospatial-framework touchpoint of this stage, good or bad, goes in `docs/research/framework-findings.md` in the same task. Ingest from an ArcGIS REST service is new ground for the framework.

## Sources checked

- Queried directly on 2026-11-15, read-only: the layer 58 metadata and its attribute table without geometry (2.9 MB) at `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58`. Every count in "What the register holds" above the scout paragraph comes from these.
- Reported by a research scout on 2026-11-15 and not rechecked: `https://offsetsregister.wa.gov.au/public/about`; `https://catalogue.data.wa.gov.au/dataset/offsets-register-projects`; the layer 59 metadata; the Commonwealth register at `https://epbcpublicportal.environment.gov.au/offsets-register/` (a search portal and a heatmap, no polygon download found, sensitive locations withheld); the Clean Energy Regulator page on newness and regulatory additionality, which says "Projects or activities required by law are not eligible under the ACCU Scheme".
- Not read: the full licence terms; the register's user guide and field definitions; the DWER-078 catalogue record; the statute text of the Carbon Credits (Carbon Farming Initiative) Act 2011.
