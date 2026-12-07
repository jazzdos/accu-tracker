---
id: st-542c
title: "Site: dbt model documentation at /docs/index.html"
type: feature
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Jarrod approved on 2026-12-07 (option A): the site deploy builds the dbt docs as one static page and serves it at /docs/index.html, behind the same access as the rest of the site. site.yml installs dbt-core ~=1.12.0 and dbt-duckdb ~=1.11.0, runs dbt docs generate --static --empty-catalog against an empty DuckDB with DBT_SEND_ANONYMOUS_USAGE_STATS=false (so the page sends no usage tracking), copies dbt/target/static_index.html to site/docs/index.html before the sync, and invalidates /docs/index.html. The deploy also triggers on dbt/**. site/docs/ is gitignored. Both pages, README, docs/method.md and docs/data-reference.md link to it. Design: docs/plans/2026-12-07-dbt-docs-design.md.

## Acceptance Criteria

- [ ] site.yml builds the docs page before the sync with usage stats off
- [ ] triggers on site/** and dbt/**
- [ ] and invalidates /docs/index.html; tests/test_site_workflow.py checks each
- [ ] A test generates the docs page from a copy of the dbt project and checks it holds the main marts
- [ ] no local absolute path and send_anonymous_usage_stats false
- [ ] site/index.html and site/offsets.html link to docs/index.html in their Data and coordinate systems sections
- [ ] with tests; README
- [ ] site/README.md
- [ ] docs/method.md and docs/data-reference.md mention the page
- [ ] site/docs/ is in .gitignore

## Implementation Plan

## Implementation Notes

## Questions
