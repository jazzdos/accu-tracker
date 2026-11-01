# infra

## Purpose

Terraform for all AWS resources of accu-tracker lives here, in region ap-southeast-2. It holds the provider and backend pins, a state bucket bootstrap, the private site and data buckets, and one CloudFront distribution that asks for HTTP basic auth while the site is private. The publishing IAM, the GitHub deploy role, the cost alert and the outputs arrive in a later story. Agents never run `terraform plan` or `terraform apply`; the operator does.

## Layout

- `versions.tf` pins Terraform >= 1.15 and `hashicorp/aws` exactly 5.100.0. It configures the S3 backend with `use_lockfile = true`, region ap-southeast-2 and profile `accu-tracker-tf`.
- `.terraform.lock.hcl` is copied from swan-wetland-change's 5.100.0 entry. The constraint line was changed from `~> 5.0` to `5.100.0` to match the exact pin.
- `variables.tf` declares `public`, `basic_auth_credentials`, `site_bucket_name` and `data_bucket_name`.
- `s3.tf` defines the site and data buckets, their public access blocks, data bucket versioning and the bucket policies.
- `cloudfront.tf` defines the Origin Access Control, the basic-auth CloudFront Function, the `manifest.json` cache policy and the distribution.
- `functions/basic_auth.js.tftpl` is the function code; `templatefile` renders the credential into it.
- `tests/publishing.tftest.hcl` is the `terraform test` file for the above, run against a mock provider.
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

## Bootstrap (operator only)

Run once with the `accu-tracker-tf` profile:

```
terraform -chdir=infra/bootstrap init
terraform -chdir=infra/bootstrap plan
terraform -chdir=infra/bootstrap apply
```

Keep `infra/bootstrap/terraform.tfstate` local; it is gitignored.

The bucket name `jazzdos-accu-tracker-tfstate` is unverified for global availability. If S3 reports it taken, change both the `bucket` in `versions.tf` and the default of `state_bucket_name` in `bootstrap/variables.tf`.

## Offline init (metered connection)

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

`terraform -chdir=infra test` runs `tests/publishing.tftest.hcl` against `mock_provider "aws"`, so it needs no credentials and makes no AWS call. Every run uses `command = plan`. Generated mock values stay unknown at plan, so the file overrides the ids and ARNs the assertions compare (`override_resource` with `override_during = plan`). Assertions name single attributes because a failing assertion that renders a whole `aws_s3_bucket` object crashes Terraform 1.15.8. The runs are `private` (`public = false`), `public` (`public = true`) and `credentials_must_be_user_colon_password` (the variable validation).

`pytest -q tests/test_infra.py` runs the offline steps above into temporary `TF_DATA_DIR`s. It also checks the variable declarations, scans `infra/` for a literal credential after `Basic`, runs the rendered function in `node` against missing, wrong and right headers, and breaks the config in eight ways to check that `terraform test` fails each time. It skips the terraform-dependent tests when `terraform` is not on PATH or the plugin dir is missing, and the function test when `node` is missing. Override the plugin dir with `ACCU_TRACKER_TF_PLUGIN_DIR`.

## CI

The `terraform` job in `.github/workflows/ci.yml` runs `terraform fmt -check`, `init -backend=false` (registry download, on GitHub's network), `validate`, and both mock-provider test suites (`infra/bootstrap` and `infra`).
