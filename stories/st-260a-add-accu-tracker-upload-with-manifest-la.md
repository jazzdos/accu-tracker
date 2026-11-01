---
id: st-260a
title: Add accu-tracker upload with manifest-last ordering
type: feature
epic: st-b8dc
priority: P1
depends_on: [st-9b9f]
touches: [AGENTS.md, README.md, docs/research/framework-findings.md, environment.yml, src/accu_tracker/cli.py, src/accu_tracker/upload.py, tests/test_upload.py]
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

## Implementation Plan

## Verified facts (worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-260a)

- `src/accu_tracker/export.py` writes `manifest.json` = `{format_version, generated_at, as_of, files: {logical: {file, sha256, rows, as_of, generated_at, ...}}}` under `Paths.export_dir` (`<root>/reports/export`). File names are `<stem>-<sha8>.<ext>` (parquet or json).
- `src/accu_tracker/cli.py` has `build_parser`, per-group handlers `_export` etc., and `main` catching `(DbtError, ValueError, FileNotFoundError, FileExistsError)` -> prints `error: ...` and returns 1. No `upload` exists yet.
- `environment.yml` has no botocore; `environment.lock.yml` line 54 pins `botocore=1.43.106` (leave untouched). boto3 absent.
- `pyproject.toml` mypy: strict, global `ignore_missing_imports = true`, so botocore needs no override; the clients are injected and typed with small Protocols.
- Checked offline in the env: botocore 1.43.106 `PutObject` accepts `IfNoneMatch` and `ChecksumSHA256`; `Stubber.add_client_error('put_object', service_error_code='PreconditionFailed', http_status_code=412)` surfaces as a ClientError with `ResponseMetadata.HTTPStatusCode == 412`; `CreateInvalidation` takes `DistributionId` and `InvalidationBatch`.
- `docs/research/framework-findings.md` first table ends its st-* rows with `st-9b9f`; the new row goes right after it. AGENTS.md line 27 lists src modules; README line 61 is the `accu-tracker export` command line.

## Design

New module `src/accu_tracker/upload.py`:
- `run_upload(paths, *, s3, cloudfront, bucket, prefix="data/", distribution_id, caller_reference=None) -> UploadResult`. Clients are injected (Protocols `S3Client`, `CloudFrontClient`); `make_clients(region)` builds real ones from `botocore.session.get_session()` (standard credential chain) and is the only place the chain is touched.
- Steps: (1) read `paths.export_dir/manifest.json` bytes once, parse, require `files` dict, non-empty; (2) validate every entry before any put: file name is a bare basename (no `/`, `\\`, `..`), matches `*-<sha256[:8]>.<ext>`, exists locally, local SHA-256 equals manifest `sha256`; any failure raises `UploadError` and nothing is sent; (3) for each file in manifest order put `Key=<prefix><file>`, `Body=bytes`, `IfNoneMatch='*'`, `ChecksumSHA256=<base64 of the raw digest>`, `ContentType` (json -> `application/json`, parquet -> `application/vnd.apache.parquet`), `CacheControl='public, max-age=31536000, immutable'`; a ClientError with HTTP status 412 or code `PreconditionFailed` means "already present", record as skipped, no retry, continue; any other ClientError/BotoCoreError raises `UploadError` naming the file, before `manifest.json`; (4) put `<prefix>manifest.json` with the exact bytes read, `ContentType='application/json'`, `CacheControl='no-cache'`, no conditional; (5) exactly one `create_invalidation(DistributionId, InvalidationBatch={Paths: {Quantity: 1, Items: ['/'+prefix+'*']}, CallerReference: uuid4 or injected})`; on error raise `UploadError` saying data is uploaded and consistent but the CDN cache is stale. `UploadError` subclasses `ValueError` so the existing CLI handler returns 1.
- Prefix normalised: strip leading `/`, trailing `/` added when non-empty; default `data/` gives invalidation path `/data/*`.
- Module docstring records the deviation: the story wording "key already exists with the same size and checksum" is implemented as a conditional write (the uploader IAM policy has only `s3:PutObject` on `data/*`, so HeadObject cannot work); existing key means identical content because names embed the SHA-256 prefix.

CLI: `accu-tracker upload [--bucket B] [--prefix P] [--distribution-id D] [--region R]`. Env fallbacks `ACCU_TRACKER_UPLOAD_BUCKET`, `ACCU_TRACKER_UPLOAD_PREFIX` (default `data/`), `ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION`; region default `ap-southeast-2`. Missing bucket or distribution id -> message on stderr, exit 2. Prints per-file `uploaded`/`skipped` lines, the manifest line, and the invalidation id. Handler calls `upload.make_clients(region)` via the module attribute so tests monkeypatch `accu_tracker.upload.make_clients`.

## Steps

1. `tests/test_upload.py` (written first, red) then `src/accu_tracker/upload.py`. Tests build a synthetic export dir in `tmp_path` (small files named with their real sha8, a manifest) and use `botocore.stub.Stubber` on real clients built with fake keys; every test ends with `stubber.assert_no_pending_responses()`. They prove:
   - put order: all file puts precede `manifest.json`, and manifest is the last PutObject (order read from stubber-recorded calls via a `before-call`-free approach: queue responses in order with exact `expected_params`; an out-of-order call makes the Stubber raise);
   - exactly one CreateInvalidation with `/data/*`, sent after the last put;
   - invalidation error: `run_upload` raises `UploadError` after all puts succeeded; the CLI returns non-zero;
   - put error (403 AccessDenied) on file 2: manifest never put, no invalidation, later files not attempted;
   - 412 on a file: no further put for it, run continues, result lists it as skipped, manifest still put last;
   - local hash mismatch, bad file name (`../x`, wrong sha8 suffix) and missing local file refuse before any put (stubber has zero queued responses);
   - only files named by the manifest are uploaded (extra files in the dir are ignored);
   - ContentType, CacheControl, IfNoneMatch and ChecksumSHA256 values in `expected_params`; manifest put has no IfNoneMatch;
   - prefix normalisation (`data`, `/data/`, custom `exports/`) and invalidation path.
2. `src/accu_tracker/cli.py`: `upload` subparser, `_upload` handler, route in `main`. Tests in `tests/test_upload.py` (CLI section): env var and option resolution, missing bucket/distribution exit 2 without building clients, success exit 0 and summary output, invalidation failure exit 1, missing manifest exit 1 with `error:`; `make_clients` monkeypatched so no credential chain or network is touched.
3. `environment.yml`: add `botocore` (unpinned) after `pyarrow`. Test (in `tests/test_upload.py`) that `environment.yml` lists `botocore`. `environment.lock.yml` stays untouched (verify `git diff --stat environment.lock.yml` is empty and `grep -n botocore environment.lock.yml` still shows `botocore=1.43.106`).
4. Docs: README command list line; AGENTS.md layout comment adds `upload`; `docs/research/framework-findings.md` row `st-260a` after `st-9b9f` recording that no framework practice covers least-privilege conditional uploads and the IfNoneMatch deviation from the story wording, with botocore Stubber as the offline test approach.
5. Gates: `conda run -n accu-tracker ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. No commit (orchestrator commits).

## Implementation Notes

- 2026-11-01T04:47:40.629Z: Presence check implemented as a conditional write (IfNoneMatch='*', HTTP 412 = already present) instead of HeadObject, because the uploader IAM user (infra/iam.tf, design line 84) has only s3:PutObject on data/* and cloudfront:CreateInvalidation. If size-and-checksum verification of existing objects is wanted, the uploader needs s3:GetObject on data/* (and s3:ListBucket for 404s); that is a design change for Jarrod.
