---
id: st-f195
title: Build the ArcGIS Maps SDK dashboard page in site/
type: feature
epic: st-b8dc
priority: P1
complexity: hard
depends_on: [st-9b9f, st-2968]
touches: [site/**, tests/test_site.py, .gitignore]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: one static page in `site/` built on the ArcGIS Maps SDK for JavaScript, loaded from Esri's CDN at an exact pinned version (no npm install). The page fetches `data/manifest.json` first, then the files it names, so monthly data needs no rebuild.

Content:
- Map of WA project areas from the export's GeoJSON (S3-hosted layer), coloured by the change flag, with each project's NDVI trend (from the per-project trend JSON) in the popup.
- A table of this month's register changes and an issuance table from the export JSON.
- Default attribution widget kept: "Powered by Esri" and data providers; the page also credits the Clean Energy Regulator and Digital Earth Australia with their licences.
- Basemap-blocked notice: if the basemap fails to load (allowance exceeded or key refused), show a notice and keep rendering the project layer.
- API key: read from a `config.js` that the deploy workflow writes from a GitHub secret; locally from a gitignored `site/config.local.js`. No key in the repo.
- Local preview: a documented `python -m http.server` command over `site/` with a fixture `data/` copied from the fixture export.

Tests (pytest, offline) check the HTML and JS statically; `node --check` runs on the JS files when node is available.

## Acceptance Criteria

- [ ] `site/index.html` loads the ArcGIS Maps SDK from `js.arcgis.com` at an exact version (pytest regex rejects floating versions).
- [ ] The page script requests `data/manifest.json` before any other data file (pytest on the script source order or a small JS unit under node).
- [ ] The bundle contains "Clean Energy Regulator", "Digital Earth Australia" and does not disable the attribution widget (pytest).
- [ ] A basemap-error handler shows a visible notice element and leaves the project layer added (pytest finds the handler and element id).
- [ ] No file under `site/` matches an ArcGIS API key pattern, and `site/config.local.js` is gitignored (pytest and `git check-ignore`).
- [ ] `node --check` passes on every `site/*.js` file.
- [ ] `site/README.md` gives the local preview command; story notes include a screenshot of the preview with fixture data.
