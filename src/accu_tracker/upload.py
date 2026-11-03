"""Publish the export directory to S3 and invalidate the CDN cache; the CLI calls this.

Order: every data file is put under its versioned name (``<stem>-<sha8>.<ext>``), then
``manifest.json`` last, then one CloudFront invalidation. A reader that sees the new manifest
therefore always finds every file it names. Everything is validated before the first put: each
manifest entry must name a bare file that exists in the export directory, whose name carries
the first eight hex characters of the manifest's SHA-256, and whose local SHA-256 equals the
manifest's.

The uploader IAM user has only ``s3:PutObject`` on ``data/*`` plus
``cloudfront:CreateInvalidation`` (infra/iam.tf), so a HeadObject presence check cannot work:
it needs ``s3:GetObject``, and without ``s3:ListBucket`` a missing key answers 403. Existing
keys are detected with a conditional write instead (``IfNoneMatch='*'``; HTTP 412 means the key
exists) rather than by comparing size and checksum. That is safe because export file names embed
the content SHA-256 prefix and the local hash is verified against the manifest before any put,
so a key that exists under that name already holds the same content.

If the invalidation fails, all files and the manifest are uploaded and consistent but the CDN
may serve a stale manifest; ``UploadError`` is raised so the run exits non-zero.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import botocore.session
from botocore.exceptions import BotoCoreError, ClientError

from accu_tracker.config import Paths

IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
MANIFEST_CACHE = "no-cache"
CONTENT_TYPES = {
    ".json": "application/json",
    ".geojson": "application/geo+json",
    ".parquet": "application/vnd.apache.parquet",
}
FILE_NAME = re.compile(r"^.+-(?P<sha8>[0-9a-f]{8})\.(?P<ext>json|geojson|parquet)$")


class UploadError(ValueError):
    """The export is invalid or a publishing call failed."""


class S3Client(Protocol):
    def put_object(self, **kwargs: Any) -> Any: ...


class CloudFrontClient(Protocol):
    def create_invalidation(self, **kwargs: Any) -> Any: ...


@dataclass(frozen=True)
class UploadResult:
    uploaded: list[str]
    skipped: list[str]
    manifest_key: str
    invalidation_id: str


def make_clients(region: str) -> tuple[S3Client, CloudFrontClient]:
    """Build S3 and CloudFront clients from the standard credential chain."""
    session = botocore.session.get_session()
    return (
        session.create_client("s3", region_name=region),
        session.create_client("cloudfront", region_name=region),
    )


def _normalise_prefix(prefix: str) -> str:
    prefix = prefix.lstrip("/")
    return prefix + "/" if prefix and not prefix.endswith("/") else prefix


@dataclass(frozen=True)
class _Item:
    logical: str
    name: str
    body: bytes
    digest: bytes


def _validate(export_dir: Path, manifest: Any) -> list[_Item]:
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict) or not files:
        raise UploadError("manifest.json has no 'files' entries; nothing to upload")
    items: list[_Item] = []
    for logical, entry in files.items():
        name = entry.get("file") if isinstance(entry, dict) else None
        sha256 = entry.get("sha256") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name or "/" in name or "\\" in name or ".." in name:
            raise UploadError(f"'{logical}': file name {name!r} is not a bare file name")
        match = FILE_NAME.match(name)
        if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise UploadError(f"'{logical}': manifest sha256 {sha256!r} is not a SHA-256 digest")
        if match is None or match["sha8"] != sha256[:8]:
            raise UploadError(f"'{logical}': file name '{name}' must end in -{sha256[:8]}.<ext>")
        path = export_dir / name
        if not path.is_file():
            raise UploadError(f"'{logical}': file '{name}' is missing from {export_dir}")
        body = path.read_bytes()
        digest = hashlib.sha256(body).digest()
        if digest.hex() != sha256:
            raise UploadError(
                f"'{logical}': local SHA-256 of '{name}' is {digest.hex()}, manifest says {sha256}"
            )
        items.append(_Item(logical, name, body, digest))
    return items


def _already_exists(error: ClientError) -> bool:
    response: dict[str, Any] = error.response
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return bool(status == 412 or response.get("Error", {}).get("Code") == "PreconditionFailed")


def run_upload(
    paths: Paths,
    *,
    s3: S3Client,
    cloudfront: CloudFrontClient,
    bucket: str,
    distribution_id: str,
    prefix: str = "data/",
    caller_reference: str | None = None,
) -> UploadResult:
    """Validate the export, put data files then the manifest, then invalidate ``/<prefix>*``."""
    prefix = _normalise_prefix(prefix)
    manifest_path = paths.export_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"{manifest_path} not found; run `accu-tracker export` first")
    manifest_bytes = manifest_path.read_bytes()
    try:
        manifest = json.loads(manifest_bytes)
    except ValueError as exc:
        raise UploadError(f"{manifest_path} is not valid JSON: {exc}") from exc
    items = _validate(paths.export_dir, manifest)

    uploaded: list[str] = []
    skipped: list[str] = []
    for item in items:
        key = prefix + item.name
        try:
            s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=item.body,
                ContentType=CONTENT_TYPES[Path(item.name).suffix],
                CacheControl=IMMUTABLE_CACHE,
                IfNoneMatch="*",
                ChecksumSHA256=base64.b64encode(item.digest).decode("ascii"),
            )
        except ClientError as exc:
            if _already_exists(exc):
                skipped.append(key)
                continue
            raise UploadError(f"put of '{item.name}' ({item.logical}) failed: {exc}") from exc
        except BotoCoreError as exc:
            raise UploadError(f"put of '{item.name}' ({item.logical}) failed: {exc}") from exc
        uploaded.append(key)

    manifest_key = prefix + "manifest.json"
    try:
        s3.put_object(
            Bucket=bucket,
            Key=manifest_key,
            Body=manifest_bytes,
            ContentType="application/json",
            CacheControl=MANIFEST_CACHE,
        )
    except (ClientError, BotoCoreError) as exc:
        raise UploadError(f"put of manifest.json failed: {exc}") from exc

    try:
        response = cloudfront.create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={
                "Paths": {"Quantity": 1, "Items": ["/" + prefix + "*"]},
                "CallerReference": caller_reference or str(uuid.uuid4()),
            },
        )
    except (ClientError, BotoCoreError) as exc:
        raise UploadError(
            "all files and the manifest are uploaded and consistent, but the CDN cache is "
            f"stale because the invalidation failed: {exc}"
        ) from exc
    return UploadResult(uploaded, skipped, manifest_key, str(response["Invalidation"]["Id"]))
