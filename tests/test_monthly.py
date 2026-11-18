"""Tests for the monthly orchestration; every step is a fake, nothing touches the network."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest

from accu_tracker import cli, monthly
from accu_tracker.config import Paths
from accu_tracker.ingest import BOUNDARIES_RESOURCE_ID, CKAN_PACKAGE_URL, Fetch, Snapshot
from accu_tracker.monthly import (
    BUCKET_ENV,
    BUILD_MARKER,
    DISTRIBUTION_ENV,
    OFFSETS_BUILD_MARKER,
    OFFSETS_FAILED_EXIT,
    OFFSETS_STEPS,
    MonthlyError,
    MonthlySteps,
    OffsetsSteps,
    default_steps,
    run_monthly,
)
from accu_tracker.upload import UploadError, UploadResult
from tests.offsets_service import FakeService

ZIP_URL = "https://example.test/accu_projectareas.zip"
LATEST = "2026-09-30"


def make_latest_boundaries(tmp_path: Path, as_of: str = LATEST) -> None:
    folder = tmp_path / "raw" / "boundaries" / as_of
    folder.mkdir(parents=True)
    (folder / "accu_projectareas.zip").write_bytes(b"")
    curated = tmp_path / "curated" / "boundaries"
    curated.mkdir(parents=True, exist_ok=True)
    (curated / f"{as_of}.parquet").write_bytes(b"")


def write_marker(tmp_path: Path, boundaries: str | None = LATEST) -> None:
    """Record a completed build of the fake register snapshot and the latest boundaries."""
    manifest = tmp_path / "manifest"
    manifest.mkdir(parents=True, exist_ok=True)
    state = {"register": "2026-10-31", "boundaries": boundaries}
    (manifest / BUILD_MARKER).write_text(json.dumps(state))


def make_fetch(
    urls: list[str],
    *,
    last_modified: str | None = "2026-10-30T01:00:00",
    metadata_modified: str | None = None,
    fail_ckan: bool = False,
) -> Fetch:
    package = json.dumps(
        {
            "result": {
                "resources": [
                    {
                        "id": BOUNDARIES_RESOURCE_ID,
                        "url": ZIP_URL,
                        "last_modified": last_modified,
                        "metadata_modified": metadata_modified,
                    }
                ]
            }
        }
    ).encode()

    def fetch(url: str) -> tuple[bytes, dict[str, str]]:
        urls.append(url)
        if url == CKAN_PACKAGE_URL:
            if fail_ckan:
                raise RuntimeError("ckan down")
            return package, {}
        return b"zip", {}

    return fetch


def make_steps(
    tmp_path: Path,
    calls: list[str],
    *,
    register_created: bool = False,
    boundaries_created: bool = True,
    fail: str | None = None,
    post_build: tuple[tuple[str, Callable[[], None]], ...] = (),
) -> MonthlySteps:
    def record(name: str) -> None:
        calls.append(name)
        if fail == name:
            raise RuntimeError("boom")

    def ingest_register(fetch: Fetch) -> Snapshot:
        record("ingest register")
        return Snapshot("register", "2026-10-31", tmp_path / "r.csv", "x", register_created)

    def ingest_boundaries(fetch: Fetch) -> Snapshot:
        record("ingest boundaries")
        fetch(CKAN_PACKAGE_URL)
        fetch(ZIP_URL)
        return Snapshot("boundaries", "2026-10-30", tmp_path / "b.zip", "y", boundaries_created)

    def curate_boundaries(snapshot: Snapshot) -> None:
        record("curate boundaries")

    def simple(name: str) -> Callable[[], None]:
        return lambda: record(name)

    def build_step() -> Sequence[str]:
        record("dbt build")
        return ()

    return MonthlySteps(
        ingest_register=ingest_register,
        ingest_boundaries=ingest_boundaries,
        curate_boundaries=curate_boundaries,
        load=simple("load"),
        dbt_snapshot_all=simple("dbt snapshot-all"),
        dbt_build=build_step,
        post_build=post_build,
    )


FULL_RUN = [
    "ingest register",
    "ingest boundaries",
    "curate boundaries",
    "load",
    "dbt snapshot-all",
    "dbt build",
]


def test_no_change_does_nothing_further(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path)
    calls: list[str] = []
    urls: list[str] = []
    lines: list[str] = []
    fetch = make_fetch(urls, last_modified=f"{LATEST}T08:00:00")
    code = run_monthly(
        Paths(root=tmp_path), fetch=fetch, steps=make_steps(tmp_path, calls), out=lines.append
    )
    assert code == 0
    assert calls == ["ingest register"]
    assert ZIP_URL not in urls
    assert any("no change" in line for line in lines)


def test_register_only_change_skips_boundaries(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    urls: list[str] = []
    fetch = make_fetch(urls, last_modified=LATEST)
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=fetch,
        steps=make_steps(tmp_path, calls, register_created=True),
        out=lambda _: None,
    )
    assert code == 0
    assert calls == ["ingest register", "load", "dbt snapshot-all", "dbt build"]
    assert ZIP_URL not in urls


def test_ckan_date_change_downloads_zip_and_requests_ckan_once(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    urls: list[str] = []
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch(urls),
        steps=make_steps(tmp_path, calls),
        out=lambda _: None,
    )
    assert code == 0
    assert calls == FULL_RUN
    assert ZIP_URL in urls
    assert urls.count(CKAN_PACKAGE_URL) == 1


def test_boundaries_change_with_unchanged_register_runs_downstream(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([]),
        steps=make_steps(tmp_path, calls, register_created=False, boundaries_created=True),
        out=lambda _: None,
    )
    assert calls == FULL_RUN


def test_boundaries_ingest_finding_identical_bytes_is_no_change(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path)
    calls: list[str] = []
    lines: list[str] = []
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([]),
        steps=make_steps(tmp_path, calls, register_created=False, boundaries_created=False),
        out=lines.append,
    )
    assert code == 0
    assert calls == ["ingest register", "ingest boundaries"]
    assert any("no change" in line for line in lines)


@pytest.mark.parametrize(
    ("last_modified", "metadata_modified", "has_latest", "expect_download"),
    [
        (None, f"{LATEST}T00:00:00", True, False),
        (None, "2026-10-30T00:00:00", True, True),
        (None, None, True, True),
        (f"{LATEST}T00:00:00", None, False, True),
    ],
)
def test_remote_date_comparison(
    tmp_path: Path,
    last_modified: str | None,
    metadata_modified: str | None,
    has_latest: bool,
    expect_download: bool,
) -> None:
    if has_latest:
        make_latest_boundaries(tmp_path)
    calls: list[str] = []
    run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=last_modified, metadata_modified=metadata_modified),
        steps=make_steps(tmp_path, calls, boundaries_created=False),
        out=lambda _: None,
    )
    assert ("ingest boundaries" in calls) is expect_download


@pytest.mark.parametrize("failing", FULL_RUN + ["post"])
def test_failure_names_step_and_stops(tmp_path: Path, failing: str) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []

    def post_fail() -> None:
        calls.append("post")
        raise RuntimeError("boom")

    def post_after() -> None:
        calls.append("after post")

    steps = make_steps(
        tmp_path,
        calls,
        register_created=True,
        fail=failing,
        post_build=(("post", post_fail), ("after", post_after)),
    )
    with pytest.raises(MonthlyError, match=f"{failing}: boom"):
        run_monthly(Paths(root=tmp_path), fetch=make_fetch([]), steps=steps, out=lambda _: None)
    assert calls[-1] == failing
    assert "after post" not in calls


def test_ckan_failure_stops_before_ingest_boundaries(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    with pytest.raises(MonthlyError, match="ckan metadata"):
        run_monthly(
            Paths(root=tmp_path),
            fetch=make_fetch([], fail_ckan=True),
            steps=make_steps(tmp_path, calls, register_created=True),
            out=lambda _: None,
        )
    assert calls == ["ingest register"]


def test_post_build_steps_run_after_dbt_build_in_order(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    lines: list[str] = []
    steps = make_steps(
        tmp_path,
        calls,
        register_created=True,
        post_build=(
            ("export", lambda: calls.append("export")),
            ("upload", lambda: calls.append("upload")),
        ),
    )
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=LATEST),
        steps=steps,
        out=lines.append,
    )
    assert code == 0
    assert calls == ["ingest register", "load", "dbt snapshot-all", "dbt build", "export", "upload"]
    assert lines[-1] == "monthly: done"


def test_rerun_after_failed_downstream_step_still_runs_it(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    paths = Paths(root=tmp_path)
    first: list[str] = []
    with pytest.raises(MonthlyError, match="load: boom"):
        run_monthly(
            paths,
            fetch=make_fetch([], last_modified=LATEST),
            steps=make_steps(tmp_path, first, register_created=True, fail="load"),
            out=lambda _: None,
        )
    assert not (tmp_path / "manifest" / BUILD_MARKER).exists()

    # The retry sees identical bytes (created=False) but nothing was built yet.
    second: list[str] = []
    code = run_monthly(
        paths,
        fetch=make_fetch([], last_modified=LATEST),
        steps=make_steps(tmp_path, second, register_created=False),
        out=lambda _: None,
    )
    assert code == 0
    assert second == ["ingest register", "load", "dbt snapshot-all", "dbt build"]

    # Once built, the next unchanged run does nothing further.
    third: list[str] = []
    lines: list[str] = []
    run_monthly(
        paths,
        fetch=make_fetch([], last_modified=LATEST),
        steps=make_steps(tmp_path, third, register_created=False),
        out=lines.append,
    )
    assert third == ["ingest register"]
    assert any("no change" in line for line in lines)


def test_rerun_curates_when_latest_boundaries_parquet_is_missing(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path)
    (tmp_path / "curated" / "boundaries" / f"{LATEST}.parquet").unlink()
    calls: list[str] = []
    run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=LATEST),
        steps=make_steps(tmp_path, calls, register_created=False),
        out=lambda _: None,
    )
    assert calls == [
        "ingest register",
        "curate boundaries",
        "load",
        "dbt snapshot-all",
        "dbt build",
    ]


def test_marker_for_older_snapshots_triggers_a_build(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path, boundaries="2026-08-31")
    calls: list[str] = []
    run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=LATEST),
        steps=make_steps(tmp_path, calls, register_created=False),
        out=lambda _: None,
    )
    assert calls == ["ingest register", "load", "dbt snapshot-all", "dbt build"]


def test_default_steps_builds_callables_without_running_them(tmp_path: Path) -> None:
    steps = default_steps(Paths(root=tmp_path))
    for fn in (
        steps.ingest_register,
        steps.ingest_boundaries,
        steps.curate_boundaries,
        steps.load,
        steps.dbt_snapshot_all,
        steps.dbt_build,
    ):
        assert callable(fn)
    assert steps.post_build == ()
    assert not (tmp_path / "raw").exists()


def publish_steps_with_fakes(
    tmp_path: Path,
    calls: list[str],
    monkeypatch: pytest.MonkeyPatch,
    *,
    register_created: bool = True,
    boundaries_created: bool = True,
    export_error: Exception | None = None,
    upload_error: Exception | None = None,
) -> tuple[MonthlySteps, dict[str, Any]]:
    """Real ``--publish`` post_build over fake ingest/load/dbt steps and fake export/upload."""
    captured: dict[str, Any] = {}
    real = default_steps(
        Paths(root=tmp_path),
        sources_md=tmp_path / "S.md",
        publish=True,
        environ={BUCKET_ENV: "b", DISTRIBUTION_ENV: "E1"},
    )
    steps = dataclasses.replace(
        make_steps(
            tmp_path,
            calls,
            register_created=register_created,
            boundaries_created=boundaries_created,
        ),
        post_build=real.post_build,
    )

    def fake_export(paths: Paths, sources_md: Path) -> None:
        calls.append("export")
        captured["sources_md"] = sources_md
        if export_error is not None:
            raise export_error

    def fake_make_clients(region: str) -> tuple[object, object]:
        captured["region"] = region
        return ("s3-sentinel", "cf-sentinel")

    def fake_run_upload(paths: Paths, **kwargs: Any) -> UploadResult:
        calls.append("upload")
        captured["upload"] = kwargs
        if upload_error is not None:
            raise upload_error
        return UploadResult(["a", "b"], ["c"], "data/manifest.json", "I123")

    monkeypatch.setattr(monthly, "run_export", fake_export)
    monkeypatch.setattr(monthly.upload, "make_clients", fake_make_clients)
    monkeypatch.setattr(monthly.upload, "run_upload", fake_run_upload)
    return steps, captured


def test_publish_changed_sources_ends_in_dbt_build_export_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    lines: list[str] = []
    steps, captured = publish_steps_with_fakes(tmp_path, calls, monkeypatch)
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=LATEST),
        steps=steps,
        out=lines.append,
    )
    assert code == 0
    assert calls[-3:] == ["dbt build", "export", "upload"]
    assert captured["sources_md"] == tmp_path / "S.md"
    assert captured["upload"]["bucket"] == "b"
    assert captured["upload"]["distribution_id"] == "E1"
    assert captured["upload"]["prefix"] == "data/"
    assert captured["upload"]["s3"] == "s3-sentinel"
    assert captured["upload"]["cloudfront"] == "cf-sentinel"
    assert captured["region"] == "ap-southeast-2"
    assert "monthly: uploaded 2, skipped 1, invalidation I123" in capsys.readouterr().out


def test_publish_unchanged_sources_calls_neither_export_nor_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path)
    calls: list[str] = []
    steps, _ = publish_steps_with_fakes(
        tmp_path, calls, monkeypatch, register_created=False, boundaries_created=False
    )
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=f"{LATEST}T08:00:00"),
        steps=steps,
        out=lambda _: None,
    )
    assert code == 0
    assert calls == ["ingest register"]


def test_without_publish_never_calls_export_or_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert default_steps(Paths(root=tmp_path)).post_build == ()

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("must not be called without --publish")

    monkeypatch.setattr(monthly, "run_export", boom)
    monkeypatch.setattr(monthly.upload, "run_upload", boom)
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([]),
        steps=make_steps(tmp_path, calls),
        out=lambda _: None,
    )
    assert code == 0
    assert calls == FULL_RUN


def test_upload_failure_makes_monthly_exit_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    steps, _ = publish_steps_with_fakes(
        tmp_path, calls, monkeypatch, upload_error=UploadError("denied")
    )
    with pytest.raises(MonthlyError, match="upload:"):
        run_monthly(
            Paths(root=tmp_path),
            fetch=make_fetch([], last_modified=LATEST),
            steps=steps,
            out=lambda _: None,
        )
    assert not (tmp_path / "manifest" / BUILD_MARKER).exists()

    monkeypatch.setattr(cli, "default_steps", lambda *a, **k: steps)
    monkeypatch.setattr(cli, "http_fetch", make_fetch([], last_modified=LATEST))
    code = cli.main(["--data-root", str(tmp_path), "monthly", "--yes", "--publish"])
    assert code == 1
    err = capsys.readouterr().err
    assert "error:" in err
    assert "upload" in err


def test_export_failure_stops_before_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_latest_boundaries(tmp_path)
    calls: list[str] = []
    steps, _ = publish_steps_with_fakes(
        tmp_path, calls, monkeypatch, export_error=RuntimeError("no mart")
    )
    with pytest.raises(MonthlyError, match="export: no mart"):
        run_monthly(
            Paths(root=tmp_path),
            fetch=make_fetch([], last_modified=LATEST),
            steps=steps,
            out=lambda _: None,
        )
    assert "upload" not in calls
    assert not (tmp_path / "manifest" / BUILD_MARKER).exists()


def test_publish_without_bucket_or_distribution_fails_before_any_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(MonthlyError) as excinfo:
        default_steps(Paths(root=tmp_path), publish=True, environ={})
    assert BUCKET_ENV in str(excinfo.value)
    assert DISTRIBUTION_ENV in str(excinfo.value)
    with pytest.raises(MonthlyError) as only_bucket:
        default_steps(Paths(root=tmp_path), publish=True, environ={DISTRIBUTION_ENV: "E1"})
    assert BUCKET_ENV in str(only_bucket.value)
    assert DISTRIBUTION_ENV not in str(only_bucket.value)

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("must fail before any run")

    monkeypatch.delenv(BUCKET_ENV, raising=False)
    monkeypatch.delenv(DISTRIBUTION_ENV, raising=False)
    monkeypatch.setattr(cli, "run_monthly", boom)
    monkeypatch.setattr(cli, "http_fetch", boom)
    code = cli.main(["--data-root", str(tmp_path), "monthly", "--yes", "--publish"])
    assert code == 1
    assert BUCKET_ENV in capsys.readouterr().err


def test_cli_publish_flag_wires_post_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BUCKET_ENV, "b")
    monkeypatch.setenv(DISTRIBUTION_ENV, "E1")
    seen: list[MonthlySteps] = []

    def fake_run_monthly(paths: Paths, **kwargs: Any) -> int:
        seen.append(kwargs["steps"])
        return 0

    monkeypatch.setattr(cli, "run_monthly", fake_run_monthly)
    root = ["--data-root", str(tmp_path)]
    assert cli.main([*root, "monthly", "--yes", "--publish"]) == 0
    assert [n for n, _ in seen[0].post_build] == ["export", "upload"]
    assert cli.main([*root, "monthly", "--yes"]) == 0
    assert seen[1].post_build == ()
    assert cli.main([*root, "monthly", "--publish"]) == 2
    assert len(seen) == 2


def run_with_warned_build(
    tmp_path: Path,
    warned: list[str],
    post_build: tuple[tuple[str, Callable[[], None]], ...] = (),
) -> tuple[int, list[str]]:
    """Run a full monthly flow with a fake ``dbt_build`` that returns ``warned``."""
    make_latest_boundaries(tmp_path)
    lines: list[str] = []
    steps = dataclasses.replace(
        make_steps(tmp_path, [], post_build=post_build), dbt_build=lambda: warned
    )
    code = run_monthly(Paths(root=tmp_path), fetch=make_fetch([]), steps=steps, out=lines.append)
    return code, lines


def test_run_monthly_lists_warned_dbt_tests_between_build_and_done(tmp_path: Path) -> None:
    code, lines = run_with_warned_build(tmp_path, ["warn_a", "warn_b"])
    assert code == 0
    build_at = lines.index("monthly: dbt build")
    first = lines.index("monthly: dbt test warned: warn_a")
    second = lines.index("monthly: dbt test warned: warn_b")
    assert build_at < first < second < lines.index("monthly: done")


def test_run_monthly_prints_no_warned_line_when_the_build_returns_nothing(tmp_path: Path) -> None:
    code, lines = run_with_warned_build(tmp_path, [])
    assert code == 0
    assert not any("warned" in line for line in lines)


def test_run_monthly_lists_warned_dbt_tests_before_post_build_steps(tmp_path: Path) -> None:
    code, lines = run_with_warned_build(tmp_path, ["warn_a"], (("export", lambda: None),))
    assert code == 0
    assert lines.index("monthly: dbt test warned: warn_a") < lines.index("monthly: export")


def test_default_steps_dbt_build_reports_warnings_from_snapshots_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real wiring: ``default_steps`` hands ``snapshots.build``'s result to ``run_monthly``."""
    make_latest_boundaries(tmp_path)
    monkeypatch.setattr(monthly, "build", lambda paths, *, project_dir, **kwargs: ["warn_real"])
    steps = dataclasses.replace(
        make_steps(tmp_path, []), dbt_build=default_steps(Paths(root=tmp_path)).dbt_build
    )
    lines: list[str] = []
    code = run_monthly(Paths(root=tmp_path), fetch=make_fetch([]), steps=steps, out=lines.append)
    assert code == 0
    assert "monthly: dbt test warned: warn_real" in lines


OFFSETS_RUN = [
    "ingest offsets",
    "curate offsets",
    "load offsets",
    "dbt snapshot-offsets",
    "dbt build offsets",
]
SLIP_HOST = "public-services.slip.wa.gov.au"


def make_offsets_steps(
    tmp_path: Path,
    calls: list[str],
    *,
    created: bool = True,
    fail: str | None = None,
    warned: Sequence[str] = (),
    as_of: str = "2026-11-15",
    probe_marker: bool = False,
) -> OffsetsSteps:
    def record(name: str) -> None:
        calls.append(name)
        if fail == name:
            raise RuntimeError("boom")

    def ingest(fetch: Fetch) -> Snapshot:
        if probe_marker:
            marker = tmp_path / "manifest" / BUILD_MARKER
            calls.append("marker written" if marker.is_file() else "marker missing")
        record("ingest offsets")
        return Snapshot("offsets", as_of, tmp_path / "raw" / "offsets" / as_of, "z", created)

    def simple(name: str) -> Callable[[], None]:
        return lambda: record(name)

    def build_step() -> Sequence[str]:
        record("dbt build offsets")
        return list(warned)

    return OffsetsSteps(
        ingest=ingest,
        curate=simple("curate offsets"),
        load=simple("load offsets"),
        history=simple("dbt snapshot-offsets"),
        dbt_build=build_step,
    )


def routed_fetch(urls: list[str], offsets_fetch: Fetch, base: Fetch) -> Fetch:
    """Record every URL; send the WA service host to ``offsets_fetch`` and the rest to ``base``."""

    def fetch(url: str) -> tuple[bytes, dict[str, str]]:
        urls.append(url)
        if urlparse(url).netloc == SLIP_HOST:
            return offsets_fetch(url)
        return base(url)

    return fetch


def with_offsets(steps: MonthlySteps, offsets: OffsetsSteps) -> MonthlySteps:
    return dataclasses.replace(steps, offsets=offsets)


def test_monthly_help_lists_offsets(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(["monthly", "--help"])
    assert raised.value.code == 0
    assert "--offsets" in capsys.readouterr().out


@pytest.mark.parametrize("flag", [False, True])
def test_offsets_flag_controls_requests_to_the_wa_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: bool
) -> None:
    calls: list[str] = []
    urls: list[str] = []
    seen: dict[str, Any] = {}
    data = tmp_path / "data"
    fake_root = tmp_path / "fake"
    fake_root.mkdir()

    def fake_default_steps(paths: Paths, **kwargs: Any) -> MonthlySteps:
        seen.update(kwargs)
        real = monthly.default_steps(paths, **kwargs)
        base = make_steps(fake_root, calls)
        if real.offsets is None:
            return dataclasses.replace(base, offsets=None)
        real_ingest = real.offsets.ingest

        def ingest(fetch: Fetch) -> Snapshot:
            calls.append("ingest offsets")
            return real_ingest(fetch)

        def recorder(name: str) -> Callable[[], None]:
            return lambda: calls.append(name)

        def build_step() -> Sequence[str]:
            calls.append("dbt build offsets")
            return ()

        return dataclasses.replace(
            base,
            offsets=dataclasses.replace(
                real.offsets,
                ingest=ingest,
                curate=recorder("curate offsets"),
                load=recorder("load offsets"),
                history=recorder("dbt snapshot-offsets"),
                dbt_build=build_step,
            ),
        )

    monkeypatch.setattr(cli, "default_steps", fake_default_steps)
    monkeypatch.setattr(cli, "http_fetch", routed_fetch(urls, FakeService.sliced(), make_fetch([])))
    argv = [
        "--data-root",
        str(data),
        "monthly",
        "--yes",
        "--sources",
        str(tmp_path / "S.md"),
        *(["--offsets"] if flag else []),
    ]
    assert cli.main(argv) == 0
    hosts = [urlparse(url).netloc for url in urls]
    if flag:
        assert seen["offsets"] is True
        assert SLIP_HOST in hosts
        assert calls[-len(OFFSETS_RUN) :] == OFFSETS_RUN
    else:
        assert seen["offsets"] is False
        assert calls == FULL_RUN
        assert SLIP_HOST not in hosts


def test_offsets_steps_run_after_publish_and_the_build_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    make_latest_boundaries(tmp_path)
    steps, _ = publish_steps_with_fakes(tmp_path, calls, monkeypatch)
    steps = with_offsets(steps, make_offsets_steps(tmp_path, calls, probe_marker=True))
    lines: list[str] = []
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=LATEST),
        steps=steps,
        out=lines.append,
    )
    assert code == 0
    assert calls == [
        "ingest register",
        "load",
        "dbt snapshot-all",
        "dbt build",
        "export",
        "upload",
        "marker written",
        *OFFSETS_RUN,
    ]
    assert (
        lines.index("monthly: upload")
        < lines.index("monthly: record build")
        < lines.index("monthly: ingest offsets")
    )
    assert lines[-1] == "monthly: offsets done"


def test_offsets_steps_run_when_register_and_boundaries_are_unchanged(tmp_path: Path) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path)
    calls: list[str] = []
    lines: list[str] = []
    steps = with_offsets(make_steps(tmp_path, calls), make_offsets_steps(tmp_path, calls))
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=f"{LATEST}T08:00:00"),
        steps=steps,
        out=lines.append,
    )
    assert code == 0
    assert calls == ["ingest register", *OFFSETS_RUN]
    no_change = next(i for i, line in enumerate(lines) if line.startswith("no change"))
    assert no_change < lines.index("monthly: ingest offsets")


@pytest.mark.parametrize("failing", OFFSETS_RUN)
def test_offsets_failure_skips_the_rest_and_exits_with_its_own_code(
    tmp_path: Path, failing: str
) -> None:
    calls: list[str] = []
    lines: list[str] = []
    steps = with_offsets(
        make_steps(tmp_path, calls), make_offsets_steps(tmp_path, calls, fail=failing)
    )
    code = run_monthly(Paths(root=tmp_path), fetch=make_fetch([]), steps=steps, out=lines.append)
    assert code == OFFSETS_FAILED_EXIT == 4
    assert calls[-1] == failing
    assert not set(OFFSETS_RUN[OFFSETS_RUN.index(failing) + 1 :]) & set(calls)
    assert (tmp_path / "manifest" / BUILD_MARKER).is_file()
    assert not (tmp_path / "manifest" / OFFSETS_BUILD_MARKER).exists()
    failed = [line for line in lines if "offsets failed" in line]
    assert len(failed) == 1
    assert failing in failed[0]


def test_cli_exit_codes_for_accu_and_offsets_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "http_fetch", make_fetch([]))
    root = ["--data-root", str(tmp_path / "data"), "monthly", "--yes", "--offsets"]
    calls: list[str] = []
    offsets_failure = with_offsets(
        make_steps(tmp_path, calls), make_offsets_steps(tmp_path, calls, fail="load offsets")
    )
    monkeypatch.setattr(cli, "default_steps", lambda paths, **kwargs: offsets_failure)
    offsets_code = cli.main(root)
    assert offsets_code == 4

    calls.clear()
    accu_failure = with_offsets(
        make_steps(tmp_path, calls, register_created=True, fail="load"),
        make_offsets_steps(tmp_path, calls),
    )
    monkeypatch.setattr(cli, "default_steps", lambda paths, **kwargs: accu_failure)
    accu_code = cli.main(root)
    assert accu_code == 1
    assert not set(OFFSETS_RUN) & set(calls)
    assert accu_code != offsets_code


@pytest.mark.parametrize("case", ["skip", "created", "uncurated", "marker differs"])
def test_offsets_skip_needs_no_new_snapshot_curated_files_and_a_matching_marker(
    tmp_path: Path, case: str
) -> None:
    make_latest_boundaries(tmp_path)
    write_marker(tmp_path)
    paths = Paths(root=tmp_path)
    paths.offsets_curated.mkdir(parents=True, exist_ok=True)
    paths.offsets_rows_parquet("2026-11-15").parent.mkdir(parents=True, exist_ok=True)
    paths.offsets_geometry_parquet("2026-11-15").parent.mkdir(parents=True, exist_ok=True)
    paths.offsets_rows_parquet("2026-11-15").write_bytes(b"")
    if case != "uncurated":
        paths.offsets_geometry_parquet("2026-11-15").write_bytes(b"")
    offsets_state = {"offsets": "2026-11-15", "register": "2026-10-31", "boundaries": LATEST}
    if case == "marker differs":
        offsets_state["offsets"] = "2026-11-01"
    (tmp_path / "manifest" / OFFSETS_BUILD_MARKER).write_text(json.dumps(offsets_state))
    calls: list[str] = []
    lines: list[str] = []
    steps = with_offsets(
        make_steps(tmp_path, calls),
        make_offsets_steps(tmp_path, calls, created=case == "created"),
    )
    code = run_monthly(
        Paths(root=tmp_path),
        fetch=make_fetch([], last_modified=f"{LATEST}T08:00:00"),
        steps=steps,
        out=lines.append,
    )
    assert code == 0
    if case == "skip":
        assert calls == ["ingest register", "ingest offsets"]
        assert len([line for line in lines if "offsets unchanged" in line]) == 1
    else:
        assert calls == ["ingest register", *OFFSETS_RUN]
        assert not any("offsets unchanged" in line for line in lines)


def test_offsets_build_warnings_are_listed(tmp_path: Path) -> None:
    calls: list[str] = []
    lines: list[str] = []
    steps = with_offsets(
        make_steps(tmp_path, calls),
        make_offsets_steps(tmp_path, calls, warned=["warn_offset_mass_change"]),
    )
    code = run_monthly(Paths(root=tmp_path), fetch=make_fetch([]), steps=steps, out=lines.append)
    assert code == 0
    warned_at = lines.index("monthly: dbt test warned: warn_offset_mass_change")
    assert (
        lines.index("monthly: dbt build offsets") < warned_at < lines.index("monthly: offsets done")
    )


def test_offsets_step_names_match_the_documented_order() -> None:
    assert list(OFFSETS_STEPS) == OFFSETS_RUN


def test_default_steps_wires_the_offsets_flag(tmp_path: Path) -> None:
    assert default_steps(Paths(root=tmp_path)).offsets is None
    offsets = default_steps(Paths(root=tmp_path), offsets=True).offsets
    assert isinstance(offsets, OffsetsSteps)
    for fn in (offsets.ingest, offsets.curate, offsets.load, offsets.history, offsets.dbt_build):
        assert callable(fn)
    assert not (tmp_path / "raw").exists()


def test_default_steps_select_and_exclude_offsets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    builds: list[dict[str, Any]] = []
    loads: list[str] = []

    def fake_build(paths: Paths, *, project_dir: Path, **kwargs: Any) -> list[str]:
        builds.append(kwargs)
        return []

    def fake_load_accu(paths: Paths) -> dict[str, int]:
        loads.append("accu")
        return {}

    def fake_load_offsets(paths: Paths) -> dict[str, int]:
        loads.append("offsets")
        return {}

    monkeypatch.setattr(monthly, "build", fake_build)
    monkeypatch.setattr(monthly, "load_accu_tables", fake_load_accu)
    monkeypatch.setattr(monthly, "load_offsets_tables", fake_load_offsets)
    steps = default_steps(Paths(root=tmp_path), offsets=True)
    assert steps.offsets is not None
    steps.dbt_build()
    steps.offsets.dbt_build()
    assert builds == [{"exclude": ("tag:offsets",)}, {"select": ("tag:offsets",)}]
    steps.load()
    assert loads == ["accu"]
    steps.offsets.load()
    assert loads == ["accu", "offsets"]


def test_monthly_unit_passes_offsets() -> None:
    unit = Path(__file__).resolve().parents[1] / "system" / "accu-tracker.service"
    exec_lines = [ln for ln in unit.read_text().splitlines() if ln.startswith("ExecStart=")]
    assert len(exec_lines) == 1
    assert exec_lines[0].endswith("monthly --yes --publish --offsets")
