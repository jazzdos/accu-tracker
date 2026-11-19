# infra

## Purpose

Terraform for all AWS resources of accu-tracker lives here, in region ap-southeast-2. It holds the provider and backend pins, a state bucket bootstrap, the private site and data buckets, and one CloudFront distribution that asks for HTTP basic auth while the site is private. It also defines the uploader IAM user, the GitHub OIDC provider and deploy role, a monthly cost budget and the outputs the deploy needs.

## Layout

- `versions.tf` pins Terraform >= 1.15 and `hashicorp/aws` exactly 5.100.0. It configures the S3 backend with `use_lockfile = true`, region ap-southeast-2 and profile `accu-tracker-tf`.
- `.terraform.lock.hcl` is copied from swan-wetland-change's 5.100.0 entry. The constraint line was changed from `~> 5.0` to `5.100.0` to match the exact pin.
- `variables.tf` declares `public`, `basic_auth_credentials`, `site_bucket_name`, `data_bucket_name`, `create_oidc_provider` and `alert_email`.
- `s3.tf` defines the site and data buckets, their public access blocks, data bucket versioning and the bucket policies.
- `cloudfront.tf` defines the Origin Access Control, the basic-auth CloudFront Function, the `manifest.json` cache policy and the distribution.
- `iam.tf` defines the uploader user and its inline policy, the GitHub OIDC provider (or a lookup of an existing one), the deploy role and its inline policy.
- `budget.tf` defines the monthly cost budget.
- `outputs.tf` declares `deploy_role_arn`, `site_bucket`, `distribution_id` and `distribution_domain`.
- `functions/basic_auth.js.tftpl` is the function code; `templatefile` renders the credential into it.
- `tests/publishing.tftest.hcl` is the `terraform test` file for the buckets, CloudFront and basic auth, run against a mock provider.
- `tests/access.tftest.hcl` is the `terraform test` file for the IAM, budget and outputs, run against a mock provider.
- `bootstrap/` is a local-state configuration that creates the state bucket: versioning, all four public access block settings and SSE AES256. It has a `terraform test` file that runs against a mock provider.

## Buckets and CloudFront

- The site bucket serves the static page at `/`, with `index.html` as the default root object.
- The data bucket serves `/data/*` and has versioning on. Objects are keyed under the `data/` prefix because CloudFront forwards the full path.
- Both buckets block all public access.
- Each bucket policy has one statement: `s3:GetObject` on the bucket's objects for the `cloudfront.amazonaws.com` service principal, with an `AWS:SourceArn` condition naming this distribution.
- One Origin Access Control (S3, sign always, SigV4) is attached to both origins.
- `/data/manifest.json` uses the `accu-tracker-manifest` cache policy (default TTL 60 s, max 300 s), so a new manifest shows within five minutes even if the monthly invalidation fails. `/data/*` and `/` use the AWS managed `Managed-CachingOptimized` policy.
- Every behaviour redirects HTTP to HTTPS and allows GET and HEAD only.
- The distribution uses the default CloudFront certificate (`*.cloudfront.net`) and `PriceClass_All`, the only price class with Australian edge locations.
- The bucket names are unverified for global availability. If S3 reports one taken, change the variable default or pass another name.

## Basic auth

While `public = false` (the default), a viewer-request CloudFront Function on every behaviour answers 401 with a `WWW-Authenticate` challenge unless the request carries the expected `Authorization` header. `public = true` removes the function and its associations; the buckets stay private.

`basic_auth_credentials` has the form `user:password`, is declared `sensitive = true` and has no default, so every plan needs it, including after the public flip. The operator passes it from the shell, for example `export TF_VAR_basic_auth_credentials="$(op read 'op://<vault>/<item>/<field>')"`, and never writes it to a file in the repo (`*.tfvars` is gitignored). No password or hash is committed.

`templatefile` renders the base64 form of the value into the function code. Plans show it as `(sensitive value)`, but the rendered value sits in plain text in the Terraform state and in the function code, which anyone with CloudFront read access in the account can see. The state bucket is private, versioned and encrypted (SSE AES256, see `bootstrap/`). Basic auth keeps casual visitors out while the site is private; it is not access control for sensitive data.

## Publishing access

The uploader is the IAM user `accu-tracker-uploader`. Its inline policy `publish-data` has two statements: `s3:PutObject` on `<data bucket>/data/*` and `cloudfront:CreateInvalidation` on the distribution. It holds nothing else. Terraform does not create an access key for it, because the secret would land in state. After the first apply the operator creates the key by hand, for example `aws iam create-access-key --user-name accu-tracker-uploader` with the `accu-tracker-tf` profile, stores it in the 1Password `Infra` vault, and luminosity reads it through systemd `LoadCredential=`. No secret value is in the repo, and no file under `infra/` contains an access key resource.

GitHub allows one OIDC provider per AWS account (`token.actions.githubusercontent.com`). The swan-wetland-change module also creates one, so whichever configuration applies second sets `create_oidc_provider = false`, for example `export TF_VAR_create_oidc_provider=false`. The provider is then read with a data source instead of created. The default is `true`.

The deploy role `accu-tracker-deploy` trusts the OIDC provider through `sts:AssumeRoleWithWebIdentity`. The trust condition is a `StringEquals` on `sub` equal to `repo:jazzdos@33918812/accu-tracker@1438708517:ref:refs/heads/main` and on `aud` equal to `sts.amazonaws.com`, with no wildcard. The subject carries the owner and repository ids because GitHub issues immutable subjects for this repository; a rename or transfer does not change them. Its inline policy `publish-site` allows `s3:PutObject` and `s3:DeleteObject` on the site bucket's objects, `s3:ListBucket` on the site bucket, and `cloudfront:CreateInvalidation` on the distribution. It has no access to the data bucket.

The budget `accu-tracker-monthly-cost` is a cost budget of US$5 per month. It notifies `var.alert_email` when actual spend passes 100 percent of the limit and when forecasted spend passes 100 percent. `alert_email` has no default and must look like an address. Pass it with `export TF_VAR_alert_email=...` and never commit it.

The outputs are `deploy_role_arn`, `site_bucket`, `distribution_id` and `distribution_domain`.

## Bootstrap

Run once with the `accu-tracker-tf` profile:

```
terraform -chdir=infra/bootstrap init
terraform -chdir=infra/bootstrap plan
terraform -chdir=infra/bootstrap apply
```

Keep `infra/bootstrap/terraform.tfstate` local; it is gitignored.

The bucket name `jazzdos-accu-tracker-tfstate` is unverified for global availability. If S3 reports it taken, change both the `bucket` in `versions.tf` and the default of `state_bucket_name` in `bootstrap/variables.tf`.

## Offline init (no provider download)

```
terraform -chdir=infra init -backend=false -plugin-dir=$HOME/Documents/swan-wetland-change/infra/.terraform/providers
terraform -chdir=infra/bootstrap init -backend=false -plugin-dir=$HOME/Documents/swan-wetland-change/infra/.terraform/providers
```

This reads the unpacked darwin_arm64 aws 5.100.0 provider (648 MB) from the swan-wetland-change checkout, so nothing downloads. A correct run prints `Installing hashicorp/aws v5.100.0` and no `Finding ... versions` line. Any provider download needs Jarrod's say-so.

Then run:

```
terraform -chdir=infra validate
terraform fmt -check -recursive infra
terraform -chdir=infra/bootstrap test
terraform -chdir=infra test
```

## Tests

`terraform -chdir=infra test` runs two files against `mock_provider "aws"`, so it needs no credentials and makes no AWS call. A run reports 7 passed, 0 failed. Every run uses `command = plan`. Generated mock values stay unknown at plan, so both files override the ids and ARNs the assertions compare (`override_resource` with `override_during = plan`). `access.tftest.hcl` also overrides the OIDC provider ARN and the deploy role ARN, and uses `override_data` for the `data.aws_iam_openid_connect_provider` lookup. Assertions name single attributes because a failing assertion that renders a whole `aws_s3_bucket` object crashes Terraform 1.15.8.

- `publishing.tftest.hcl` has three runs: `private` (`public = false`), `public` (`public = true`) and `credentials_must_be_user_colon_password` (the variable validation).
- `access.tftest.hcl` has four runs: `access` (uploader policy statements, deploy role trust and permissions), `reuse_existing_oidc_provider` (`create_oidc_provider = false` creates no provider and uses the lookup), `budget_and_outputs` and `alert_email_must_look_like_an_address` (the variable validation).

`pytest -q tests/test_infra.py` runs the offline steps above into temporary `TF_DATA_DIR`s. It also checks the variable declarations, scans `infra/` for a literal credential after `Basic`, for an access key resource and for any email address other than the mock one, runs the rendered function in `node` against missing, wrong and right headers, and breaks the config in fifteen ways to check that `terraform test` fails each time. It skips the terraform-dependent tests when `terraform` is not on PATH or the plugin dir is missing, and the function test when `node` is missing. Override the plugin dir with `ACCU_TRACKER_TF_PLUGIN_DIR`.

## CI

The `terraform` job in `.github/workflows/ci.yml` runs `terraform fmt -check`, `init -backend=false` (registry download, on GitHub's network), `validate`, and both mock-provider test suites (`infra/bootstrap` and `infra`).
