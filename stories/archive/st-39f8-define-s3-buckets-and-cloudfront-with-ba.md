---
id: st-39f8
title: Define S3 buckets and CloudFront with basic auth in Terraform
type: feature
epic: st-b8dc
priority: P1
complexity: hard
depends_on: [st-5084]
touches: [.github/workflows/ci.yml, docs/research/framework-findings.md, infra/README.md, infra/cloudfront.tf, infra/functions/basic_auth.js.tftpl, infra/s3.tf, infra/tests/publishing.tftest.hcl, infra/variables.tf, tests/test_infra.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-02
---
## Description

Design section 4: private site and data buckets behind one CloudFront distribution with Origin Access Control, and a CloudFront Function that applies HTTP basic auth while `var.public = false`.

- Site bucket (static page at `/`) and data bucket (served at `/data/*`, versioning on); both block all public access; bucket policies allow `s3:GetObject` only to `cloudfront.amazonaws.com` with an `AWS:SourceArn` condition on this distribution.
- CloudFront: two origins with OAC, default behaviour to the site bucket, `/data/*` to the data bucket with a short TTL for `manifest.json` (or a cache policy that lets the monthly invalidation work), HTTPS redirect, default CloudFront certificate.
- Basic auth: a viewer-request CloudFront Function associated with every behaviour only when `var.public = false`; credentials from a `sensitive` variable rendered into the function code with `templatefile`. No password or hash in the repo; note in `infra/README.md` that the rendered value sits in state (state bucket is private and encrypted).
- `terraform test` files with a mock aws provider cover both values of `public`.

Agents never run `plan` or `apply`.

## Acceptance Criteria

- [ ] `terraform test` (mock provider, offline plugin dir) passes, asserting: both buckets block all public access; data bucket versioning is Enabled; both origins use an OAC; the `/data/*` behaviour targets the data bucket.
- [ ] With `public = false` every cache behaviour has a viewer-request function association; with `public = true` none does (terraform test).
- [ ] Bucket policies grant `s3:GetObject` only to the CloudFront service principal with an `AWS:SourceArn` condition (terraform test).
- [ ] The basic-auth variable is declared `sensitive = true` and has no default; `git grep -n -i -E 'authorization|basic ' infra` shows no literal credential.
- [ ] `terraform fmt -check -recursive infra` and `validate` exit 0, and `pytest -q tests/test_infra.py` passes.

## Implementation Plan

# st-39f8 plan: S3 buckets and CloudFront with basic auth in Terraform

## Verified facts (explored in /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-39f8, branch story/st-39f8 at 13150c1)

- Prerequisite st-5084 has merged. `infra/versions.tf` holds the S3 backend (`use_lockfile = true`) and pins aws to `= 5.100.0`. `infra/.terraform.lock.hcl`, `infra/bootstrap/` (with `tests/state_bucket.tftest.hcl`) and `infra/README.md` exist. `tests/test_infra.py` has 13 tests, all passing in about 7 s. The CI `terraform` job runs fmt, init `-backend=false`, validate and the bootstrap test. `infra/` has no `variables.tf`, `main.tf` or outputs yet.
- Tools: Terraform 1.15.8 is at /opt/homebrew/bin/terraform. node is at /opt/homebrew/bin/node, and both are visible under `conda run -n accu-tracker`. The plugin dir `~/Documents/swan-wetland-change/infra/.terraform/providers` holds aws 5.100.0. Offline init into a temporary `TF_DATA_DIR` takes under 1 s because it links the provider rather than copying it.
- The whole change was prototyped in a scratch clone (/private/tmp/claude-501/-Users-jarrodbaker-Documents-accu-tracker/f8a0d444-7d98-4c34-b26e-168a583cb2a3/scratchpad/clone, never in the worktree). Results: `terraform fmt -check -recursive infra` exit 0, `validate` exit 0, `terraform -chdir=infra test` gives "3 passed, 0 failed", and `pytest -q tests/test_infra.py tests/test_ci.py` gives 31 passed in about 17 s. All 8 mutations make `terraform test` exit 1 with "Test assertion failed". `git grep -n -i -E 'authorization|basic ' infra` shows only code and prose, with no credential.
- Terraform 1.15.8 mock-provider gotchas, found in the prototype and built into the plan:
  1. Generated mock values for computed attributes stay unknown at plan, even with `override_during = plan` on `mock_provider`. Assertions that compare ids or ARNs then fail with "Unknown condition value". The fix is explicit `override_resource` blocks inside `mock_provider` that set the compared ids, ARNs and domain names, with `override_during = plan`. That way every run can stay `command = plan`, and no `apply` appears even against a mock.
  2. Under a mock, `data "aws_iam_policy_document"` would return a random string instead of JSON. The bucket policies therefore use `jsonencode()`, and the test `jsondecode`s them.
  3. If a failing assertion references a whole `aws_s3_bucket` object, Terraform 1.15.8 crashes with "panic: value has marks, so it cannot be serialized as JSON" (deprecated-attribute marks), exit code 11. Assertions must name single attributes. Sensitive values (the function code) are rendered as "(sensitive value)" and do not crash.

## Design choices

- Explicit `site` and `data` resources, not `for_each`, so st-5464 can reference `aws_s3_bucket.data.arn` and `aws_cloudfront_distribution.this.arn`.
- Bucket names come from variables with defaults `jazzdos-accu-tracker-site` and `jazzdos-accu-tracker-data`, following the state bucket's pattern. Global availability is unverified, and the README says so.
- One OAC (s3, always, sigv4) is shared by both origins.
- Ordered behaviours: `/data/manifest.json` comes first and uses its own cache policy (min 0, default 60 s, max 300 s). `/data/*` follows. Both target the data origin. The default behaviour targets the site origin. `/` and `/data/*` use AWS managed `Managed-CachingOptimized` (id `658327ea-f89d-4fab-a63d-7e88639e58f6`). With the short manifest TTL, a failed monthly invalidation leaves data stale for 5 minutes at most. CloudFront forwards the full path, so data objects are keyed `data/...`, which matches st-5464's `PutObject` on `<data bucket>/data/*`.
- Basic auth: `aws_cloudfront_function.basic_auth` has `count = var.public ? 0 : 1` and runtime `cloudfront-js-2.0`. Its code comes from `templatefile("functions/basic_auth.js.tftpl", { credentials_base64 = base64encode(var.basic_auth_credentials) })`. Every behaviour has `dynamic "function_association"` over `aws_cloudfront_function.basic_auth[*].arn`, so `public = true` removes the function and every association.
- `basic_auth_credentials` takes the form `user:password`. It has `sensitive = true`, no default, and a validation block that requires the form. Because there is no default, it is required even when `public = true`.
- Outputs are deliberately left to st-5464, whose acceptance criteria list them.
- Two files fall outside the story's `touches` list (`infra/**`, `tests/test_infra.py`): `.github/workflows/ci.yml` (one added `terraform -chdir=infra test` line; design section 5 says CI runs terraform test) and `docs/research/framework-findings.md` (one row; CLAUDE.md requires a row for every framework touchpoint).

## Steps

1. RED: extend `tests/test_infra.py` (static checks, node function check, terraform test and mutation tests, CI assertion) and run it. The new tests fail because the infra files do not exist yet.
2. Add `infra/variables.tf`, `infra/s3.tf`, `infra/cloudfront.tf`, `infra/functions/basic_auth.js.tftpl` and `infra/tests/publishing.tftest.hcl`, all with exact content given in task T1.
3. Change the CI `terraform` job's last step to run `terraform -chdir=infra/bootstrap test` and `terraform -chdir=infra test`.
4. GREEN: `terraform fmt -check -recursive infra`, offline init into a temporary `TF_DATA_DIR`, `validate`, `terraform -chdir=infra test` (3 passed), then `pytest -q tests/test_infra.py tests/test_ci.py` (31 passed, none skipped on lux), ruff check and ruff format.
5. Docs (T2): rewrite `infra/README.md` sections (purpose, layout, buckets and CloudFront, basic auth with the state note, tests, CI). Append one st-39f8 row to `docs/research/framework-findings.md`.
6. Gate in AGENTS.md order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Then run the story's acceptance grep: `git grep -n -i -E 'authorization|basic ' infra`.

## What each test proves

- `infra/tests/publishing.tftest.hcl`, run `private` (public = false), against acceptance criteria 1 to 3:
  - Both public access blocks have all four settings true.
  - Data bucket versioning is `Enabled`.
  - The OAC is s3, always, sigv4.
  - There are exactly 2 origins and both use the OAC id.
  - Origin `site` is the site bucket's regional domain and origin `data` is the data bucket's.
  - The default behaviour targets `site`.
  - `ordered_cache_behavior[1]` is `/data/*` targeting `data`.
  - `ordered_cache_behavior[0]` is `/data/manifest.json` targeting `data`, using the manifest policy with `max_ttl <= 300`.
  - Every behaviour uses `redirect-to-https`, and the distribution uses the default certificate.
  - Every behaviour has exactly one function association, `viewer-request`, pointing at the basic auth function ARN.
  - The function is published on `cloudfront-js-2.0`, and its code contains `Basic ` plus the base64 of the variable.
  - Each bucket policy's `Statement` equals exactly one statement: `s3:GetObject` on `<bucket arn>/*`, for `{Service = "cloudfront.amazonaws.com"}`, with `StringEquals AWS:SourceArn = distribution arn`.
- Run `public` (public = true), against criterion 2: no basic auth function exists, no behaviour has a function association, and the buckets still restrict public access.
- Run `credentials_must_be_user_colon_password`: the variable validation rejects a value without `user:`.
- pytest static checks (always run, including in the CI `test` job):
  - `public` is a bool with default false.
  - `basic_auth_credentials` has `sensitive = true` and no default (criterion 4).
  - `git grep --untracked -n -i -E 'authorization|basic ' -- infra` contains no `Basic <base64 of user:pass>` token (criterion 4). A self-test plants such a token to show the detector works.
  - The template has exactly one interpolation, `${credentials_base64}`, and `cloudfront.tf` uses `templatefile` and `base64encode(var.basic_auth_credentials)`.
  - The tftest file uses a mock provider, `override_during = plan`, both values of `public`, and only `command = plan` (three runs).
  - CI runs `terraform -chdir=infra test`.
- pytest node check (skips without node): the rendered function returns 401 with a `Basic realm=` challenge for a missing header, a wrong password and a header without the `Basic ` scheme, and returns the request unchanged for the right header.
- pytest terraform checks (skip without terraform or the plugin dir), against criterion 5 and the existing fmt and validate tests:
  - `terraform -chdir=infra test` passes with "3 passed, 0 failed".
  - 8 mutations of a temporary copy of `infra/` each make it exit 1 with "Test assertion failed" and no crash. The mutations are: data bucket ACL block off, versioning Suspended, data origin without OAC, `/data/*` pointed at site, default behaviour without auth, auth function kept when public, site policy without SourceArn, and data policy with an extra action. This proves the assertions bite.

## Out of scope

IAM user, OIDC role, budget and outputs (st-5464); site content and deploy (st-5fe4, st-f195); upload and invalidation (st-260a). No `terraform plan` or `apply` by agents; no provider download.
