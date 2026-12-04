---
id: st-a47c
title: "V4 notebook: give the Meroni 2017 citation its title and authors"
type: chore
priority: P2
depends_on: []
touches: [notebooks/06-v4-surroundings.ipynb, notebooks/make_notebooks.py, tests/test_notebook_v4_surroundings.py]
exclusive: false
created: 2026-12-04
updated: 2026-12-04
---

## Description

The Sources cell of notebooks/06-v4-surroundings.ipynb (V4_SOURCES in notebooks/make_notebooks.py) cites 'Meroni et al. (2017), Int. J. Appl. Earth Obs. Geoinf. 59, doi:10.1016/j.jag.2017.02.016' without a title, unlike the V5 notebook's references. Crossref for that DOI gives: Meroni, Schucknecht, Fasbender, Rembold, Fava, Mauclaire, Goffner, Di Lucchio and Leonardi (2017), Remote sensing monitoring of land restoration interventions in semi-arid environments with a before-after control-impact statistical design, International Journal of Applied Earth Observation and Geoinformation 59, 42-52. Write the reference in the V5 notebook's style (authors, year, title, journal, volume, pages, https://doi.org link, cited only) and regenerate the notebook.

## Acceptance Criteria

- [ ] V4_SOURCES cites Meroni et al. 2017 with all nine authors
- [ ] the year
- [ ] the full title
- [ ] the journal name
- [ ] volume 59
- [ ] pages 42-52 and https://doi.org/10.1016/j.jag.2017.02.016
- [ ] marked cited only
- [ ] tests/test_notebook_v4_surroundings.py checks the title text in the notebook and failed before the change
- [ ] notebooks/06-v4-surroundings.ipynb is regenerated from make_notebooks.py and the full gate passes

## Implementation Plan

1. Test first: in tests/test_notebook_v4_surroundings.py add the needles "Remote sensing monitoring of land restoration interventions in semi-arid environments with a before-after control-impact statistical design", "International Journal of Applied Earth Observation and Geoinformation 59, 42-52" and "https://doi.org/10.1016/j.jag.2017.02.016" to the sources check; run pytest on that file and see it fail on the title needle.
2. In notebooks/make_notebooks.py rewrite the Meroni bullet of V4_SOURCES in the V5 style: "Meroni, M., Schucknecht, A., Fasbender, D., Rembold, F., Fava, F., Mauclaire, M., Goffner, D., Di Lucchio, L. M. and Leonardi, U. (2017), <title>, International Journal of Applied Earth Observation and Geoinformation 59, 42-52, https://doi.org/10.1016/j.jag.2017.02.016", keeping the sentence on what the ring comparison takes from it and "(cited only)". Hyphen, not en dash, in "before-after" (as the rest of the notebook writes it).
3. Regenerate the notebooks with python notebooks/make_notebooks.py; only 06-v4-surroundings.ipynb should change.
4. Run the gate in order: ruff check, ruff format --check, mypy src, pytest -q.

## Implementation Notes

## Questions
