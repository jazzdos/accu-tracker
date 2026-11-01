---
id: st-5464
title: Define publishing IAM and the cost alert in Terraform
type: feature
epic: st-b8dc
priority: P1
depends_on: [st-39f8]
touches: [docs/research/framework-findings.md, infra/README.md, infra/budget.tf, infra/iam.tf, infra/outputs.tf, infra/tests/access.tftest.hcl, infra/tests/publishing.tftest.hcl, infra/variables.tf, tests/test_infra.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: IAM for publishing and a cost alarm.

- Uploader IAM user for luminosity: `s3:PutObject` on `<data bucket>/data/*` and `cloudfront:CreateInvalidation` on this distribution, nothing else. Terraform does not create its access key (the secret would land in state); Jarrod creates the key, stores it in the 1Password `Infra` vault, and luminosity reads it through `LoadCredential=`.
- GitHub OIDC: provider `token.actions.githubusercontent.com` guarded by `var.create_oidc_provider` (one provider per account; swan-wetland-change's module also creates one, so whichever applies second sets it false and looks the provider up with a data source). Deploy role trusted only for `repo:jazzdos/accu-tracker:ref:refs/heads/main` with audience `sts.amazonaws.com`; permissions: put, delete and list on the site bucket and `CreateInvalidation` on the distribution.
- AWS Budgets: monthly cost budget of US$5 with an email notification to `var.alert_email` (no default, no address in the repo).
- Outputs: deploy role ARN, site bucket name, distribution id and domain.

## Acceptance Criteria

- [ ] No `aws_iam_access_key` resource exists in `infra/` (`git grep -n aws_iam_access_key infra` is empty).
- [ ] `terraform test` asserts the uploader policy has exactly two statements: `s3:PutObject` on the data prefix ARN and `cloudfront:CreateInvalidation` on the distribution ARN.
- [ ] `terraform test` asserts the deploy role trust policy's `token.actions.githubusercontent.com:sub` condition equals `repo:jazzdos/accu-tracker:ref:refs/heads/main`.
- [ ] With `create_oidc_provider = false` the plan creates no `aws_iam_openid_connect_provider` (terraform test).
- [ ] The budget limit is 5 USD monthly and `alert_email` has no default (terraform test and `variables.tf`).
- [ ] Outputs include the deploy role ARN, site bucket, distribution id and domain; `pytest -q tests/test_infra.py` passes.

## Implementation Plan

## Verified state (worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-5464, main at 2ef754c)

Prerequisite st-39f8 has merged. Present: `infra/versions.tf` (Terraform >= 1.15, aws exactly 5.100.0, region ap-southeast-2), `infra/variables.tf` (public, basic_auth_credentials, site_bucket_name, data_bucket_name), `infra/s3.tf` (aws_s3_bucket.site and .data, policies via jsonencode), `infra/cloudfront.tf` (aws_cloudfront_distribution.this and others), `infra/tests/publishing.tftest.hcl` (mock aws provider, override_during = plan, runs private / public / credentials_must_be_user_colon_password, 3 runs), `tests/test_infra.py` (448 lines), `infra/README.md`, row for st-39f8 in `docs/research/framework-findings.md` line 70. Not present: any IAM, budget, outputs.tf, `variable alert_email` or `create_oidc_provider`. swan-wetland-change's `infra/main.tf` has the OIDC pattern to copy (resource with count, data source with count, local for the ARN). No contradiction with the story, so it is implementable as written.

## Design decisions

- New files: `infra/iam.tf` (uploader user and policy, OIDC provider and lookup, deploy role and policy), `infra/budget.tf`, `infra/outputs.tf`, `infra/tests/access.tftest.hcl` (own mock provider, so `publishing.tftest.hcl` stays intact apart from one added variable).
- All policies use `jsonencode` (not `data "aws_iam_policy_document"`, which returns a random string under the mock).
- Uploader: `aws_iam_user.uploader` (name accu-tracker-uploader) with inline `aws_iam_user_policy.uploader`, exactly two statements: `s3:PutObject` on `${aws_s3_bucket.data.arn}/data/*` and `cloudfront:CreateInvalidation` on `aws_cloudfront_distribution.this.arn`. No access key resource anywhere in `infra/`, and the literal `aws_iam_access_key` must not appear in any file under `infra/` (comments and README included), because the acceptance grep covers the whole directory.
- OIDC: `aws_iam_openid_connect_provider.github` with `count = var.create_oidc_provider ? 1 : 0`, url https://token.actions.githubusercontent.com, client_id_list sts.amazonaws.com; `data "aws_iam_openid_connect_provider" "github"` with the opposite count; `local.github_oidc_provider_arn` picks one. `variable "create_oidc_provider"` bool default true.
- Deploy role `aws_iam_role.deploy` (accu-tracker-deploy): trust is `sts:AssumeRoleWithWebIdentity` for the Federated provider ARN with StringEquals `token.actions.githubusercontent.com:aud` = `sts.amazonaws.com` and `token.actions.githubusercontent.com:sub` = `repo:jazzdos/accu-tracker:ref:refs/heads/main` (a local constant, no wildcard). Inline `aws_iam_role_policy.deploy`: `s3:PutObject` and `s3:DeleteObject` on `${site.arn}/*`, `s3:ListBucket` on `site.arn`, `cloudfront:CreateInvalidation` on the distribution ARN. Nothing on the data bucket.
- Budget: `aws_budgets_budget.cost`, COST, limit_amount "5", limit_unit "USD", time_unit MONTHLY, notifications (ACTUAL and FORECASTED at 100 percent) to `[var.alert_email]`. `variable "alert_email"`: string, no default, validation `can(regex("^[^@\\s]+@[^@\\s]+$", ...))`, not sensitive. Tests use `mock@example.invalid`; no real address anywhere.
- Outputs: deploy_role_arn, site_bucket, distribution_id, distribution_domain.
- Mock overrides needed so compared values are known at plan: `aws_iam_openid_connect_provider.github` (arn), `override_data` for `data.aws_iam_openid_connect_provider.github` (arn), `aws_iam_role.deploy` (arn), and distribution `id` and `domain_name`, plus all overrides already in publishing.tftest.hcl (site/data bucket id, arn; distribution arn; OAC id; cache policy id; function arn).
- Terraform gotchas to respect: assertions name single attributes, never whole resource objects (exit 11 crash); overrides use `override_during = plan`.

## Steps (three sequential batches, one task each, test first inside each)

1. Batch 1, IAM and OIDC.
   - Add `alert_email = "mock@example.invalid"` to the global `variables {}` of `infra/tests/publishing.tftest.hcl` and declare `alert_email` and `create_oidc_provider` in `infra/variables.tf`.
   - Write `infra/tests/access.tftest.hcl` runs `access` (create_oidc_provider true) and `reuse_existing_oidc_provider` (false). Assertions: uploader policy Statement equals the two exact statements (proves exactly two, exact actions and ARNs); deploy trust Statement has aud and sub exactly as specified (proves repo and branch lock); deploy policy Statement exactly the four permissions and none names the data bucket; with true, resource length 1; with false, `length(aws_iam_openid_connect_provider.github) == 0` and the trust principal is the data-source ARN.
   - Write `infra/iam.tf` to pass them.
   - Extend `tests/test_infra.py`: static checks (no access key resource under infra, `create_oidc_provider` default true, access tftest snippets, no email-like string under infra except `@example.invalid`), update the terraform-test pass count, add mutations (uploader-extra-action, uploader-wrong-prefix, trust-any-branch, oidc-always-created, deploy-wildcard-action).
2. Batch 2, budget and outputs. Add runs/assertions to `access.tftest.hcl` for the budget (limit "5", USD, MONTHLY, COST, notification emails contain var.alert_email), the outputs, and a `run "alert_email_must_look_like_an_address"` with `expect_failures = [var.alert_email]`; write `infra/budget.tf`, `infra/outputs.tf`; static pytest checks (alert_email has no default and type string, four outputs declared, budget file values) plus a `budget-limit` mutation.
3. Batch 3, docs and gate. Update `infra/README.md` (Purpose, Layout, Access section with operator steps to create the uploader key by hand and store it in 1Password `Infra`, the OIDC provider rule, TF_VAR_alert_email, Tests section), add a st-5464 row to `docs/research/framework-findings.md`, run the full verification order, report results. No commit.

## What each test proves

- uploader statement equality: least privilege, exactly two statements.
- trust sub/aud assertions: only main of jazzdos/accu-tracker via sts.amazonaws.com can assume the deploy role.
- create_oidc_provider false run: the shared provider is looked up, not created.
- budget assertions: US$5 monthly cost budget notifying the variable address.
- mutations: each broken config makes `terraform test` fail with "Test assertion failed" and no crash.
- `pytest -q tests/test_infra.py`: static rules plus the above end to end offline.
