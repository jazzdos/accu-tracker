---
id: st-5464
title: Define publishing IAM and the cost alert in Terraform
type: feature
epic: st-b8dc
priority: P1
depends_on: [st-39f8]
touches: [infra/**, tests/test_infra.py]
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
