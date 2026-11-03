"""``accu_tracker.upload``: put order, conditional writes, validation before any send."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import botocore.session
import pytest
from botocore.client import BaseClient
from botocore.stub import ANY, Stubber

from accu_tracker import upload
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.upload import UploadError, UploadResult, run_upload

BUCKET = "test-bucket"
DISTRIBUTION = "EDFDVBD6EXAMPLE"
IMMUTABLE = "public, max-age=31536000, immutable"
CONTENT_TYPES = {
    ".json": "application/json",
    ".geojson": "application/geo+json",
    ".parquet": "application/vnd.apache.parquet",
}

# (logical name, stem, extension, content), in manifest order.
SPECS = [
    ("trend.parquet", "trend", "parquet", b"parquet bytes for trend"),
    ("summary.json", "summary", "json", b'{"projects":3}'),
    ("changes.json", "changes", "json", b'{"changes":[]}'),
    (
        "project-areas.geojson",
        "project-areas",
        "geojson",
        b'{"features":[],"type":"FeatureCollection"}',
    ),
]


class Rig:
    """Stubbed S3 and CloudFront clients with a shared call log."""

    def __init__(self) -> None:
        session = botocore.session.get_session()
        common: dict[str, Any] = {
            "region_name": "ap-southeast-2",
            "aws_access_key_id": "testing",
            "aws_secret_access_key": "testing",
        }
        self.s3: BaseClient = session.create_client("s3", **common)
        self.cloudfront: BaseClient = session.create_client("cloudfront", **common)
        self.s3_stub = Stubber(self.s3)
        self.cf_stub = Stubber(self.cloudfront)
        self.calls: list[str] = []
        self.put_keys: list[str] = []
        # The stubber answers in before-call, so Key is read earlier, from the API params.
        self.s3.meta.events.register_first("before-parameter-build.s3.PutObject", self._on_put)
        self.cloudfront.meta.events.register_first(
            "before-parameter-build.cloudfront.CreateInvalidation", self._on_invalidate
        )
        self.s3_stub.activate()
        self.cf_stub.activate()

    def _on_put(self, params: dict[str, Any], **_: Any) -> None:
        self.put_keys.append(params["Key"])
        self.calls.append(f"put:{params['Key']}")

    def _on_invalidate(self, params: dict[str, Any], **_: Any) -> None:
        self.calls.append("invalidate")

    def expect_put(self, **params: Any) -> None:
        self.s3_stub.add_response("put_object", {}, expected_params={"Bucket": BUCKET, **params})

    def expect_invalidation(self, items: list[str], invalidation_id: str = "I2EXAMPLE") -> None:
        batch = {
            "Paths": {"Quantity": len(items), "Items": items},
            "CallerReference": "ref-1",
        }
        self.cf_stub.add_response(
            "create_invalidation",
            {
                "Invalidation": {
                    "Id": invalidation_id,
                    "Status": "InProgress",
                    "CreateTime": datetime(2026, 11, 1, tzinfo=UTC),
                    "InvalidationBatch": batch,
                }
            },
            expected_params={
                "DistributionId": DISTRIBUTION,
                "InvalidationBatch": batch,
            },
        )

    def finish(self) -> None:
        self.s3_stub.assert_no_pending_responses()
        self.cf_stub.assert_no_pending_responses()
        self.s3_stub.deactivate()
        self.cf_stub.deactivate()

    def upload(self, paths: Paths, **kwargs: Any) -> UploadResult:
        return run_upload(
            paths,
            s3=self.s3,
            cloudfront=self.cloudfront,
            bucket=BUCKET,
            distribution_id=DISTRIBUTION,
            caller_reference="ref-1",
            **kwargs,
        )


@pytest.fixture
def rig() -> Iterator[Rig]:
    yield Rig()


def make_export(tmp_path: Path) -> tuple[Paths, dict[str, Any], dict[str, bytes]]:
    """A synthetic export dir; returns paths, the manifest and a map of file name to bytes."""
    paths = Paths(root=tmp_path)
    paths.export_dir.mkdir(parents=True)
    files: dict[str, Any] = {}
    contents: dict[str, bytes] = {}
    for logical, stem, ext, content in SPECS:
        digest = hashlib.sha256(content).hexdigest()
        name = f"{stem}-{digest[:8]}.{ext}"
        (paths.export_dir / name).write_bytes(content)
        files[logical] = {
            "file": name,
            "sha256": digest,
            "rows": 1,
            "as_of": "2026-10-01",
            "generated_at": "2026-11-01T00:00:00+00:00",
        }
        contents[name] = content
    manifest = {
        "format_version": 1,
        "generated_at": "2026-11-01T00:00:00+00:00",
        "as_of": "2026-10-01",
        "files": files,
    }
    write_manifest(paths, manifest)
    # export.py writes sort_keys=True, so on-disk (upload) order is by logical name.
    on_disk: dict[str, Any] = json.loads((paths.export_dir / "manifest.json").read_bytes())
    return paths, on_disk, contents


def write_manifest(paths: Paths, manifest: dict[str, Any]) -> bytes:
    raw = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (paths.export_dir / "manifest.json").write_bytes(raw)
    return raw


def data_params(prefix: str, entry: dict[str, Any], content: bytes) -> dict[str, Any]:
    name: str = entry["file"]
    return {
        "Key": prefix + name,
        "Body": content,
        "ContentType": CONTENT_TYPES[Path(name).suffix],
        "CacheControl": IMMUTABLE,
        "IfNoneMatch": "*",
        "ChecksumSHA256": base64.b64encode(bytes.fromhex(entry["sha256"])).decode("ascii"),
    }


def manifest_params(prefix: str, raw: bytes) -> dict[str, Any]:
    return {
        "Key": prefix + "manifest.json",
        "Body": raw,
        "ContentType": "application/json",
        "CacheControl": "no-cache",
    }


def queue_puts(
    rig: Rig,
    paths: Paths,
    manifest: dict[str, Any],
    contents: dict[str, bytes],
    prefix: str = "data/",
) -> None:
    """Queue the expected data puts in manifest order, then the manifest put."""
    for entry in manifest["files"].values():
        rig.expect_put(**data_params(prefix, entry, contents[entry["file"]]))
    rig.expect_put(**manifest_params(prefix, (paths.export_dir / "manifest.json").read_bytes()))


def file_keys(manifest: dict[str, Any], prefix: str = "data/") -> list[str]:
    return [prefix + entry["file"] for entry in manifest["files"].values()]


def test_puts_data_files_in_manifest_order_then_manifest(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(rig, paths, manifest, contents)
    rig.expect_invalidation(["/data/*"])
    result = rig.upload(paths)
    assert rig.put_keys == [*file_keys(manifest), "data/manifest.json"]
    assert result.uploaded == file_keys(manifest)
    assert result.skipped == []
    assert result.manifest_key == "data/manifest.json"
    assert result.invalidation_id == "I2EXAMPLE"
    rig.finish()


def test_one_invalidation_after_all_puts(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(rig, paths, manifest, contents)
    rig.expect_invalidation(["/data/*"])
    rig.upload(paths)
    expected = [f"put:{key}" for key in file_keys(manifest)]
    assert rig.calls == [*expected, "put:data/manifest.json", "invalidate"]
    rig.finish()


def test_invalidation_failure_raises_after_all_puts(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(rig, paths, manifest, contents)
    rig.cf_stub.add_client_error(
        "create_invalidation", service_error_code="AccessDenied", http_status_code=403
    )
    with pytest.raises(UploadError, match="stale"):
        rig.upload(paths)
    assert rig.put_keys == [*file_keys(manifest), "data/manifest.json"]
    rig.finish()


def test_put_error_stops_before_manifest_and_invalidation(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    first, second, *_ = manifest["files"].values()
    rig.expect_put(**data_params("data/", first, contents[first["file"]]))
    rig.s3_stub.add_client_error(
        "put_object", service_error_code="AccessDenied", http_status_code=403
    )
    with pytest.raises(UploadError, match=second["file"]):
        rig.upload(paths)
    assert rig.put_keys == [f"data/{first['file']}", f"data/{second['file']}"]
    assert "invalidate" not in rig.calls
    rig.finish()


def test_412_is_recorded_as_skipped_and_run_continues(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    first, second, third, fourth = manifest["files"].values()
    rig.expect_put(**data_params("data/", first, contents[first["file"]]))
    rig.s3_stub.add_client_error(
        "put_object", service_error_code="PreconditionFailed", http_status_code=412
    )
    rig.expect_put(**data_params("data/", third, contents[third["file"]]))
    rig.expect_put(**data_params("data/", fourth, contents[fourth["file"]]))
    rig.expect_put(**manifest_params("data/", (paths.export_dir / "manifest.json").read_bytes()))
    rig.expect_invalidation(["/data/*"])
    result = rig.upload(paths)
    assert result.skipped == [f"data/{second['file']}"]
    assert result.uploaded == [
        f"data/{first['file']}",
        f"data/{third['file']}",
        f"data/{fourth['file']}",
    ]
    assert rig.put_keys.count(f"data/{second['file']}") == 1
    assert rig.put_keys[-1] == "data/manifest.json"
    rig.finish()


def test_412_by_error_code_alone_is_skipped(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    first, second, third, fourth = manifest["files"].values()
    rig.s3_stub.add_client_error(
        "put_object", service_error_code="PreconditionFailed", http_status_code=400
    )
    rig.expect_put(**data_params("data/", second, contents[second["file"]]))
    rig.expect_put(**data_params("data/", third, contents[third["file"]]))
    rig.expect_put(**data_params("data/", fourth, contents[fourth["file"]]))
    rig.expect_put(**manifest_params("data/", (paths.export_dir / "manifest.json").read_bytes()))
    rig.expect_invalidation(["/data/*"])
    result = rig.upload(paths)
    assert result.skipped == [f"data/{first['file']}"]
    rig.finish()


def corrupt_hash(paths: Paths, manifest: dict[str, Any]) -> None:
    name = manifest["files"]["summary.json"]["file"]
    (paths.export_dir / name).write_bytes(b"tampered")


def traversal_name(paths: Paths, manifest: dict[str, Any]) -> None:
    entry = manifest["files"]["summary.json"]
    entry["file"] = "../" + entry["file"]
    write_manifest(paths, manifest)


def wrong_suffix(paths: Paths, manifest: dict[str, Any]) -> None:
    entry = manifest["files"]["summary.json"]
    new = "summary-00000000.json"
    (paths.export_dir / entry["file"]).rename(paths.export_dir / new)
    entry["file"] = new
    write_manifest(paths, manifest)


def missing_file(paths: Paths, manifest: dict[str, Any]) -> None:
    (paths.export_dir / manifest["files"]["changes.json"]["file"]).unlink()


def backslash_name(paths: Paths, manifest: dict[str, Any]) -> None:
    manifest["files"]["summary.json"]["file"] = "sub\\summary-00000000.json"
    write_manifest(paths, manifest)


def empty_files(paths: Paths, manifest: dict[str, Any]) -> None:
    manifest["files"] = {}
    write_manifest(paths, manifest)


@pytest.mark.parametrize(
    ("break_it", "needle"),
    [
        (corrupt_hash, "summary.json"),
        (traversal_name, "summary.json"),
        (wrong_suffix, "summary.json"),
        (missing_file, "changes.json"),
        (backslash_name, "summary.json"),
        (empty_files, "files"),
    ],
)
def test_invalid_export_refuses_before_any_put(
    tmp_path: Path, rig: Rig, break_it: Any, needle: str
) -> None:
    paths, manifest, _ = make_export(tmp_path)
    break_it(paths, manifest)
    with pytest.raises(UploadError, match=needle):
        rig.upload(paths)
    assert rig.calls == []
    rig.finish()


def test_geojson_is_put_as_geo_json_with_immutable_cache(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    entry = manifest["files"]["project-areas.geojson"]
    sha8 = entry["sha256"][:8]
    assert entry["file"] == f"project-areas-{sha8}.geojson"
    params = data_params("data/", entry, contents[entry["file"]])
    assert params["ContentType"] == "application/geo+json"
    assert params["CacheControl"] == IMMUTABLE
    assert params["Key"] == f"data/project-areas-{sha8}.geojson"
    queue_puts(rig, paths, manifest, contents)
    rig.expect_invalidation(["/data/*"])
    result = rig.upload(paths)
    assert f"data/project-areas-{sha8}.geojson" in result.uploaded
    assert f"data/project-areas-{sha8}.geojson" in rig.put_keys
    rig.finish()


def test_unknown_extension_is_still_refused(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, _ = make_export(tmp_path)
    entry = manifest["files"]["project-areas.geojson"]
    new = f"project-areas-{entry['sha256'][:8]}.geoj"
    (paths.export_dir / entry["file"]).rename(paths.export_dir / new)
    entry["file"] = new
    write_manifest(paths, manifest)
    with pytest.raises(UploadError, match="project-areas.geojson"):
        rig.upload(paths)
    assert rig.calls == []
    rig.finish()


def test_geojson_name_must_carry_hash_prefix(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, _ = make_export(tmp_path)
    entry = manifest["files"]["project-areas.geojson"]
    assert not entry["sha256"].startswith("00000000")
    new = "project-areas-00000000.geojson"
    (paths.export_dir / entry["file"]).rename(paths.export_dir / new)
    entry["file"] = new
    write_manifest(paths, manifest)
    with pytest.raises(UploadError, match="project-areas.geojson"):
        rig.upload(paths)
    assert rig.calls == []
    rig.finish()


def test_extra_file_not_in_manifest_is_not_uploaded(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    (paths.export_dir / "stray-12345678.json").write_bytes(b"{}")
    queue_puts(rig, paths, manifest, contents)
    rig.expect_invalidation(["/data/*"])
    rig.upload(paths)
    assert "data/stray-12345678.json" not in rig.put_keys
    rig.finish()


def test_manifest_put_has_no_conditional_write(tmp_path: Path, rig: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    raw = (paths.export_dir / "manifest.json").read_bytes()
    for entry in manifest["files"].values():
        params = data_params("data/", entry, contents[entry["file"]])
        assert params["IfNoneMatch"] == "*"
        rig.expect_put(**params)
    expected = manifest_params("data/", raw)
    assert expected["CacheControl"] == "no-cache"
    assert "IfNoneMatch" not in expected
    rig.expect_put(**expected)
    rig.expect_invalidation(["/data/*"])
    rig.upload(paths)
    rig.finish()


@pytest.mark.parametrize(
    ("prefix", "normalised"),
    [("data", "data/"), ("/data/", "data/"), ("exports/", "exports/")],
)
def test_prefix_normalisation(tmp_path: Path, rig: Rig, prefix: str, normalised: str) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(rig, paths, manifest, contents, normalised)
    rig.expect_invalidation([f"/{normalised}*"])
    result = rig.upload(paths, prefix=prefix)
    assert rig.put_keys == [*file_keys(manifest, normalised), f"{normalised}manifest.json"]
    assert result.manifest_key == f"{normalised}manifest.json"
    rig.finish()


def test_missing_manifest_raises_file_not_found(tmp_path: Path, rig: Rig) -> None:
    paths = Paths(root=tmp_path)
    with pytest.raises(FileNotFoundError, match="accu-tracker export"):
        rig.upload(paths)
    assert rig.calls == []
    rig.finish()


# ---------------------------------------------------------------------------
# CLI: ``accu-tracker upload``
# ---------------------------------------------------------------------------

UPLOAD_ENV = (
    "ACCU_TRACKER_UPLOAD_BUCKET",
    "ACCU_TRACKER_UPLOAD_PREFIX",
    "ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION",
)


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch, rig: Rig) -> Rig:
    """Route ``make_clients`` to the stubbed rig and clear the upload env vars."""
    for name in UPLOAD_ENV:
        monkeypatch.delenv(name, raising=False)
    regions: list[str] = []

    def fake_make_clients(region: str) -> tuple[BaseClient, BaseClient]:
        regions.append(region)
        return rig.s3, rig.cloudfront

    monkeypatch.setattr(upload, "make_clients", fake_make_clients)
    rig.regions = regions  # type: ignore[attr-defined]
    return rig


def forbid_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(region: str) -> None:
        raise AssertionError("make_clients must not be called")

    monkeypatch.setattr(upload, "make_clients", boom)


def expect_cli_invalidation(rig: Rig, items: list[str]) -> None:
    # The CLI generates a random caller reference, so match it with ANY.
    rig.cf_stub.add_response(
        "create_invalidation",
        {
            "Invalidation": {
                "Id": "I2EXAMPLE",
                "Status": "InProgress",
                "CreateTime": datetime(2026, 11, 1, tzinfo=UTC),
                "InvalidationBatch": {
                    "Paths": {"Quantity": len(items), "Items": items},
                    "CallerReference": "x",
                },
            }
        },
        expected_params={
            "DistributionId": DISTRIBUTION,
            "InvalidationBatch": {
                "Paths": {"Quantity": len(items), "Items": items},
                "CallerReference": ANY,
            },
        },
    )


def upload_cli(paths: Paths, *extra: str) -> int:
    return main(["--data-root", str(paths.root), "--duckdb", str(paths.duckdb), "upload", *extra])


def test_cli_upload_with_options(
    tmp_path: Path, wired: Rig, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(wired, paths, manifest, contents)
    expect_cli_invalidation(wired, ["/data/*"])
    code = upload_cli(paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION)
    assert code == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        *[f"uploaded {key}" for key in file_keys(manifest)],
        "manifest -> data/manifest.json",
        "invalidation I2EXAMPLE for /data/*",
    ]
    assert wired.regions == ["ap-southeast-2"]  # type: ignore[attr-defined]
    wired.finish()


def test_cli_upload_region_option(tmp_path: Path, wired: Rig) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(wired, paths, manifest, contents)
    expect_cli_invalidation(wired, ["/data/*"])
    code = upload_cli(
        paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION, "--region", "us-east-1"
    )
    assert code == 0
    assert wired.regions == ["us-east-1"]  # type: ignore[attr-defined]
    wired.finish()


def test_cli_upload_env_only(
    tmp_path: Path,
    wired: Rig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ACCU_TRACKER_UPLOAD_BUCKET", BUCKET)
    monkeypatch.setenv("ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION", DISTRIBUTION)
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(wired, paths, manifest, contents)
    expect_cli_invalidation(wired, ["/data/*"])
    assert upload_cli(paths) == 0
    assert "invalidation I2EXAMPLE for /data/*" in capsys.readouterr().out
    wired.finish()


def test_cli_upload_prefix_env_and_option_override(
    tmp_path: Path,
    wired: Rig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ACCU_TRACKER_UPLOAD_PREFIX", "from-env/")
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(wired, paths, manifest, contents, "exports/")
    expect_cli_invalidation(wired, ["/exports/*"])
    code = upload_cli(
        paths,
        "--bucket",
        BUCKET,
        "--distribution-id",
        DISTRIBUTION,
        "--prefix",
        "exports/",
    )
    assert code == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"uploaded exports/{next(iter(manifest['files'].values()))['file']}"
    assert out[-2:] == [
        "manifest -> exports/manifest.json",
        "invalidation I2EXAMPLE for /exports/*",
    ]
    wired.finish()


def test_cli_upload_prefix_from_env(
    tmp_path: Path, wired: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACCU_TRACKER_UPLOAD_PREFIX", "from-env/")
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(wired, paths, manifest, contents, "from-env/")
    expect_cli_invalidation(wired, ["/from-env/*"])
    assert upload_cli(paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION) == 0
    wired.finish()


def test_cli_upload_missing_bucket(
    tmp_path: Path,
    wired: Rig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    forbid_clients(monkeypatch)
    paths, _manifest, _contents = make_export(tmp_path)
    assert upload_cli(paths, "--distribution-id", DISTRIBUTION) == 2
    err = capsys.readouterr().err
    assert "--bucket" in err and "ACCU_TRACKER_UPLOAD_BUCKET" in err
    assert wired.calls == []
    wired.finish()


def test_cli_upload_missing_distribution_id(
    tmp_path: Path,
    wired: Rig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    forbid_clients(monkeypatch)
    paths, _manifest, _contents = make_export(tmp_path)
    assert upload_cli(paths, "--bucket", BUCKET) == 2
    err = capsys.readouterr().err
    assert "--distribution-id" in err and "ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION" in err
    assert wired.calls == []
    wired.finish()


def test_cli_upload_invalidation_error(
    tmp_path: Path, wired: Rig, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, manifest, contents = make_export(tmp_path)
    queue_puts(wired, paths, manifest, contents)
    wired.cf_stub.add_client_error(
        "create_invalidation", service_error_code="AccessDenied", http_status_code=403
    )
    assert upload_cli(paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION) == 1
    assert capsys.readouterr().err.startswith("error: ")
    assert wired.put_keys == [*file_keys(manifest), "data/manifest.json"]
    wired.finish()


def test_cli_upload_put_error_never_puts_manifest(
    tmp_path: Path, wired: Rig, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, manifest, contents = make_export(tmp_path)
    first, second, *_ = manifest["files"].values()
    wired.expect_put(**data_params("data/", first, contents[first["file"]]))
    wired.s3_stub.add_client_error(
        "put_object", service_error_code="AccessDenied", http_status_code=403
    )
    assert upload_cli(paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION) == 1
    assert capsys.readouterr().err.startswith("error: ")
    assert "data/manifest.json" not in wired.put_keys
    assert "invalidate" not in wired.calls
    wired.finish()


def test_cli_upload_412_prints_skipped(
    tmp_path: Path, wired: Rig, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, manifest, contents = make_export(tmp_path)
    first, second, third, fourth = manifest["files"].values()
    wired.expect_put(**data_params("data/", first, contents[first["file"]]))
    wired.s3_stub.add_client_error(
        "put_object", service_error_code="PreconditionFailed", http_status_code=412
    )
    wired.expect_put(**data_params("data/", third, contents[third["file"]]))
    wired.expect_put(**data_params("data/", fourth, contents[fourth["file"]]))
    wired.expect_put(**manifest_params("data/", (paths.export_dir / "manifest.json").read_bytes()))
    expect_cli_invalidation(wired, ["/data/*"])
    assert upload_cli(paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION) == 0
    out = capsys.readouterr().out.splitlines()
    assert f"skipped data/{second['file']} (already present)" in out
    assert f"uploaded data/{first['file']}" in out
    wired.finish()


def test_cli_upload_missing_manifest(
    tmp_path: Path, wired: Rig, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    code = upload_cli(paths, "--bucket", BUCKET, "--distribution-id", DISTRIBUTION)
    assert code == 1
    assert capsys.readouterr().err.startswith("error: ")
    assert wired.calls == []
    wired.finish()
