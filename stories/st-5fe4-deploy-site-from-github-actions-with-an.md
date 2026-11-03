---
id: st-5fe4
title: Deploy site/ from GitHub Actions with an OIDC role
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-5464, st-f195]
touches: [.github/workflows/site.yml, README.md, tests/test_site_workflow.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-02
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

## Implementation Plan

## Findings from the worktree (/home/user/accu-tracker/.worktrees/st-5fe4)

Prerequisites are merged: `infra/` (st-5464) defines outputs `deploy_role_arn`, `site_bucket`, `distribution_id`; the deploy role trusts only `repo:jazzdos/accu-tracker:ref:refs/heads/main` and allows `s3:PutObject`, `s3:DeleteObject`, `s3:ListBucket` on the site bucket and `cloudfront:CreateInvalidation`. `site/` (st-f195) holds `index.html app.js dashboard.js style.css config.js README.md`; `config.js` is the committed empty-key file `window.ACCU_TRACKER_CONFIG = { arcgisApiKey: "" };` and `site/config.local.js` and `site/data/` are gitignored. `.github/workflows/` has only `ci.yml`, which pins actions by major tag (`actions/checkout@v4`, `hashicorp/setup-terraform@v3`, `mamba-org/setup-micromamba@v2`). `tests/test_ci.py` is the style model (PyYAML via `yaml.safe_load`, `ROOT = Path(__file__).resolve().parents[1]`). `README.md` has no deploy section yet. No file pointer in the story is stale. Two gotchas: PyYAML (YAML 1.1) parses the top-level key `on:` as boolean `True`, so the test must read `workflow.get("on", workflow.get(True))`; and the OIDC trust is pinned to `refs/heads/main`, so a `workflow_dispatch` run from another branch fails at role assumption (document this in README, do not widen the trust).

## Steps

1. Write `tests/test_site_workflow.py` first (red), then `.github/workflows/site.yml` (green). Tests, all offline, parse the YAML only:
   - `test_triggers_on_main_push_touching_site_and_manual_dispatch`: triggers include `push` with `branches == ["main"]` and `paths` containing `site/**`, plus `workflow_dispatch`.
   - `test_permissions_are_id_token_write_and_contents_read_only`: workflow-level `permissions == {"id-token": "write", "contents": "read"}` (acceptance 1).
   - `test_no_step_passes_static_aws_keys`: the serialized workflow text contains neither `aws-access-key-id` nor `aws-secret-access-key` (case-insensitive), and no step `with` or `env` has those keys (acceptance 2).
   - `test_every_action_is_pinned_like_ci`: every `uses` has `@` followed by a non-empty ref (`v\d+` or a full SHA); the AWS step uses `aws-actions/configure-aws-credentials@`.
   - `test_role_bucket_and_distribution_come_from_vars_and_key_from_secret`: the AWS step has `role-to-assume == "${{ vars.AWS_DEPLOY_ROLE_ARN }}"` and `aws-region == "ap-southeast-2"`; the workflow text contains `${{ vars.SITE_BUCKET }}` and `${{ vars.DISTRIBUTION_ID }}` and `${{ secrets.ARCGIS_API_KEY }}`; the only `secrets.` reference is `ARCGIS_API_KEY`; no 12-digit account id or `arn:aws` literal appears (acceptance 3).
   - `test_sync_step_excludes_data_config_local_and_readme`: find the step whose `run` contains `aws s3 sync`; it syncs `site/` to `s3://${{ vars.SITE_BUCKET }}`, and has `--exclude "data/*"`, `--exclude "config.local.js"`, `--exclude "README.md"` and `--delete` (acceptance 4). Also assert the sync step comes after the config-writing step and after the credentials step.
   - `test_config_step_writes_the_documented_format_from_the_secret_via_env`: the step that writes `site/config.js` takes the secret through `env: ARCGIS_API_KEY: ${{ secrets.ARCGIS_API_KEY }}` and its `run` does not interpolate `${{ secrets` inline (avoids shell injection and log leaks), and writes `window.ACCU_TRACKER_CONFIG = { arcgisApiKey:` (the format `tests/test_site.py::test_config_js_ships_without_a_key` pins and `site/README.md` documents).
   - `test_invalidation_covers_site_paths_and_never_data`: the `aws cloudfront create-invalidation` step uses `--distribution-id ${{ vars.DISTRIBUTION_ID }}`; its `--paths` include `/`, `/index.html` and `/<name>` for every committed top-level site file other than `README.md` (index.html, app.js, dashboard.js, style.css, config.js, found by globbing `site/*` minus `README.md` and `config.local.js`); no path is `/*` or starts with `/data`.
   - `test_job_has_checkout_and_runs_on_ubuntu`: one job, `runs-on: ubuntu-latest`, `actions/checkout@` step present.
2. `.github/workflows/site.yml` content: name `site`; `on: push: {branches: [main], paths: ["site/**"]}` and `workflow_dispatch:`; top-level `permissions: {id-token: write, contents: read}`; `concurrency: {group: site-deploy, cancel-in-progress: false}`; one job `deploy` on `ubuntu-latest` with steps: `actions/checkout@v4`; `aws-actions/configure-aws-credentials@v4` with `role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}`, `aws-region: ap-southeast-2` (no key inputs); "Write site/config.js" with `env: ARCGIS_API_KEY: ${{ secrets.ARCGIS_API_KEY }}` and a `run` that fails if the variable is empty and writes the file with `jq -n --arg k "$ARCGIS_API_KEY" '"window.ACCU_TRACKER_CONFIG = { arcgisApiKey: " + ($k | @json) + " };"' -r > site/config.js`; "Sync site/ to S3" running `aws s3 sync site/ "s3://${{ vars.SITE_BUCKET }}" --delete --exclude "data/*" --exclude "config.local.js" --exclude "README.md"` (excluded paths are also protected from `--delete`, so the data prefix and any other bucket content under `data/` are never removed); "Invalidate the site paths" running `aws cloudfront create-invalidation --distribution-id "${{ vars.DISTRIBUTION_ID }}" --paths "/" "/index.html" "/app.js" "/dashboard.js" "/style.css" "/config.js"`. Do not invalidate `/*` or `/data/*` (the uploader owns `/data/*`).
3. `README.md`: add a "Deploying the site" section (before "Licences") listing exactly what the workflow needs: GitHub repository variables `AWS_DEPLOY_ROLE_ARN` (terraform output `deploy_role_arn`), `SITE_BUCKET` (output `site_bucket`), `DISTRIBUTION_ID` (output `distribution_id`); repository secret `ARCGIS_API_KEY` (the Basemap Styles key restricted to the CloudFront referrer; never committed); no AWS access keys are stored in GitHub; the trigger (push to `main` touching `site/**`, or manual run, which must be run on `main` because the role trust is pinned to `refs/heads/main`); what it syncs and excludes; what it invalidates. Add a pointer in `site/README.md` is not required.
4. Gate, one command per line, in the `accu-tracker` conda env: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q tests/test_site_workflow.py` then `pytest -q`. No network, no installs, no downloads. Per project rules, if the story touches framework behaviour note a framework finding in `docs/research/framework-findings.md` only if one arose (none expected).
