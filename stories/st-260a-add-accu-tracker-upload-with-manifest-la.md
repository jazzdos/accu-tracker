---
id: st-260a
title: Add accu-tracker upload with manifest-last ordering
type: feature
epic: st-b8dc
priority: P1
depends_on: [st-9b9f]
touches: [src/accu_tracker/upload.py, src/accu_tracker/cli.py, tests/test_upload.py, environment.yml]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design sections 4 and 5: luminosity uploads the export to the data bucket and invalidates `/data/*`. Upload order: every data file under its versioned name first, then `manifest.json` last, so the page never sees a half-finished upload. A failed invalidation exits non-zero (alerting) but leaves data stale and consistent.

Use `botocore` (already in the env as an s3fs dependency, botocore 1.43.106 in `environment.lock.yml`; boto3 is absent). Add `botocore` to `environment.yml` as an explicit dependency; the solved env does not change, so no install or env recreation is needed (confirm the lock already pins it). Credentials come from the standard botocore chain (on luminosity a shared-credentials file delivered by `LoadCredential=`); bucket, prefix and distribution id come from CLI options or env vars. Skip uploading files whose key already exists with the same size and checksum.

Add `accu-tracker upload`. Tests use botocore's `Stubber`; no network.

## Acceptance Criteria

- [ ] With a stubbed S3 client, `upload` puts every manifest file before `manifest.json`, and `manifest.json` is the last `PutObject` (pytest asserting call order).
- [ ] After the puts, exactly one `CreateInvalidation` is sent with path `/data/*` (pytest).
- [ ] A stubbed invalidation error makes the command exit non-zero after all puts succeeded (pytest).
- [ ] A put error stops before `manifest.json` is uploaded (pytest).
- [ ] Files already present with matching checksum are not re-uploaded (pytest).
- [ ] `environment.yml` lists `botocore`, and `grep -n botocore environment.lock.yml` still shows the pinned version unchanged.
