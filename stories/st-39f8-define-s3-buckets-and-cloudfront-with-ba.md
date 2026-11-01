---
id: st-39f8
title: Define S3 buckets and CloudFront with basic auth in Terraform
type: feature
epic: st-b8dc
priority: P1
complexity: hard
depends_on: [st-5084]
touches: [infra/**, tests/test_infra.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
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
