---
id: st-5fe4
title: Deploy site/ from GitHub Actions with an OIDC role
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-5464, st-f195]
touches: [.github/workflows/site.yml, tests/test_site_workflow.py, README.md]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: GitHub Actions deploys `site/` on push to `main` with an OIDC role, so no AWS keys are stored in GitHub.

Workflow `.github/workflows/site.yml`: triggers on push to `main` touching `site/**` plus `workflow_dispatch`; `permissions: id-token: write, contents: read`; `aws-actions/configure-aws-credentials` with `role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}` and region ap-southeast-2; writes `site/config.js` from `secrets.ARCGIS_API_KEY`; syncs `site/` to `s3://${{ vars.SITE_BUCKET }}` excluding `data/*`, local config and README; invalidates the site paths (not `/data/*`) on `${{ vars.DISTRIBUTION_ID }}`. Pin action versions as `ci.yml` does.

## Acceptance Criteria

- [ ] `.github/workflows/site.yml` parses as YAML and has `permissions` with `id-token: write` and `contents: read` (pytest).
- [ ] No step passes `aws-access-key-id` or `aws-secret-access-key` (pytest).
- [ ] The role ARN, bucket and distribution id come from `vars.*` and the ArcGIS key from `secrets.ARCGIS_API_KEY` (pytest).
- [ ] The sync step excludes `data/*` and `config.local.js` (pytest).
- [ ] `README.md` lists the GitHub variables and secret the workflow needs.
