---
id: st-5596
title: Carry a stable parcel id through curated boundaries
type: feature
priority: P2
depends_on: []
discovered_from: st-db11
touches: [src/accu_tracker/boundaries.py, src/accu_tracker/load_units.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---

## Description

st-db11 found that the curated boundaries are one row per project with no parcel identifier, so load_units.explode_parcels synthesises <project_id>:<part_index:04d> from polygon part order. That id can change between boundaries snapshots, so it cannot key per-parcel history or caching across months. Check whether the data.gov.au project-area source carries a parcel or lot identifier per part; if it does, keep it through curate (one row per parcel or a parcel id list) and use it in explode_parcels; if it does not, record that in data/SOURCES.md notes and keep the synthetic id. Out of scope for st-db11, whose touches were load_units.py and its tests only.

## Acceptance Criteria

- [ ] A written finding (docstring or docs/research) states whether the source boundaries carry a per-part parcel identifier
- [ ] citing the source field list
- [ ] If the source has one
- [ ] explode_parcels returns it as parcel_id and a pytest shows the id is unchanged when part order differs between two fixture snapshots
- [ ] If the source has none
- [ ] the synthetic id scheme and its caveat are recorded in data/SOURCES.md notes for the boundaries row

## Implementation Plan

## Implementation Notes

## Questions
