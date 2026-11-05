"""Monthly run: ingest the register and boundaries, then curate, load and build only on change.

The run asks CKAN for the boundaries resource dates once, downloads the boundaries zip only when
the remote date differs from the latest local snapshot, and stops at the first failing step.
Steps are injected through ``MonthlySteps`` so tests run the flow without network or dbt.
With ``publish`` the run also exports and uploads after ``dbt build``; a run with nothing to
build publishes nothing, and a failed export or upload fails the run before the build marker.
Warned dbt tests are listed in the output after ``dbt build``; they do not fail the run or alert.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from accu_tracker import upload
from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.export import run_export
from accu_tracker.ingest import (
    CKAN_PACKAGE_URL,
    Fetch,
    Snapshot,
    boundaries_resource,
    ingest_boundaries,
    ingest_register,
)
from accu_tracker.load import load_all
from accu_tracker.snapshots import PROJECT_DIR, build, snapshot_all

BUILD_MARKER = "monthly-build.json"

BUCKET_ENV = "ACCU_TRACKER_UPLOAD_BUCKET"
DISTRIBUTION_ENV = "ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION"
PREFIX_ENV = "ACCU_TRACKER_UPLOAD_PREFIX"
DEFAULT_PREFIX = "data/"
DEFAULT_REGION = "ap-southeast-2"

# The systemd unit has no WorkingDirectory, so a relative default would resolve wrongly.
SOURCES_MD = Path(__file__).resolve().parents[2] / "data" / "SOURCES.md"


class MonthlyError(RuntimeError):
    """A monthly step failed; the message starts with the step name."""


@dataclass(frozen=True)
class MonthlySteps:
    ingest_register: Callable[[Fetch], Snapshot]
    ingest_boundaries: Callable[[Fetch], Snapshot]
    curate_boundaries: Callable[[Snapshot], None]
    load: Callable[[], None]
    dbt_snapshot_all: Callable[[], None]
    dbt_build: Callable[[], Sequence[str]]
    # Holds export and upload when ``--publish`` is given; empty otherwise.
    post_build: tuple[tuple[str, Callable[[], None]], ...] = ()


def publish_steps(
    paths: Paths,
    *,
    sources_md: Path,
    environ: Mapping[str, str] | None = None,
    region: str = DEFAULT_REGION,
) -> tuple[tuple[str, Callable[[], None]], ...]:
    """Export and upload steps. Raises ``MonthlyError`` now, not mid-run, if the target is unset."""
    env = os.environ if environ is None else environ
    bucket = env.get(BUCKET_ENV, "")
    distribution_id = env.get(DISTRIBUTION_ENV, "")
    missing = [
        name
        for name, value in ((BUCKET_ENV, bucket), (DISTRIBUTION_ENV, distribution_id))
        if not value
    ]
    if missing:
        raise MonthlyError(f"publish: set {', '.join(missing)}")
    prefix = env.get(PREFIX_ENV) or DEFAULT_PREFIX

    def export_step() -> None:
        run_export(paths, sources_md)

    def upload_step() -> None:
        s3, cloudfront = upload.make_clients(region)
        result = upload.run_upload(
            paths,
            s3=s3,
            cloudfront=cloudfront,
            bucket=bucket,
            distribution_id=distribution_id,
            prefix=prefix,
        )
        print(
            f"monthly: uploaded {len(result.uploaded)}, skipped {len(result.skipped)}, "
            f"invalidation {result.invalidation_id}"
        )

    return (("export", export_step), ("upload", upload_step))


def default_steps(
    paths: Paths,
    *,
    sources_md: Path = SOURCES_MD,
    project_dir: Path = PROJECT_DIR,
    publish: bool = False,
    environ: Mapping[str, str] | None = None,
) -> MonthlySteps:
    """Wire the real functions. Builds closures only; nothing runs until ``run_monthly``."""

    def register_step(fetch: Fetch) -> Snapshot:
        return ingest_register(paths, sources_md=sources_md, fetch=fetch)

    def boundaries_step(fetch: Fetch) -> Snapshot:
        return ingest_boundaries(paths, sources_md=sources_md, fetch=fetch)

    def curate_step(snap: Snapshot) -> None:
        curate(snap.path, snap.as_of, paths.boundaries_parquet(snap.as_of))

    def load_step() -> None:
        load_all(paths)

    def snapshot_step() -> None:
        snapshot_all(paths, project_dir=project_dir)

    def build_step() -> Sequence[str]:
        return build(paths, project_dir=project_dir)

    return MonthlySteps(
        ingest_register=register_step,
        ingest_boundaries=boundaries_step,
        curate_boundaries=curate_step,
        load=load_step,
        dbt_snapshot_all=snapshot_step,
        dbt_build=build_step,
        post_build=(
            publish_steps(paths, sources_md=sources_md, environ=environ) if publish else ()
        ),
    )


def _step[T](name: str, fn: Callable[[], T], out: Callable[[str], None]) -> T:
    out(f"monthly: {name}")
    try:
        return fn()
    except Exception as exc:
        raise MonthlyError(f"{name}: {exc}") from exc


def _caching_fetch(fetch: Fetch) -> Fetch:
    """Answer ``CKAN_PACKAGE_URL`` from a one-slot cache; delegate every other URL."""
    cache: list[tuple[bytes, dict[str, str]]] = []

    def cached(url: str) -> tuple[bytes, dict[str, str]]:
        if url != CKAN_PACKAGE_URL:
            return fetch(url)
        if not cache:
            cache.append(fetch(url))
        return cache[0]

    return cached


def _read_marker(path: Path) -> dict[str, str | None] | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_marker(path: Path, state: dict[str, str | None]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, sort_keys=True) + "\n")


def run_monthly(
    paths: Paths,
    *,
    fetch: Fetch,
    steps: MonthlySteps,
    out: Callable[[str], None] = print,
) -> int:
    cached = _caching_fetch(fetch)
    register = _step("ingest register", lambda: steps.ingest_register(cached), out)

    def remote_date() -> str:
        body, _ = cached(CKAN_PACKAGE_URL)
        resource = boundaries_resource(json.loads(body))
        return (resource.get("last_modified") or resource.get("metadata_modified") or "")[:10]

    remote = _step("ckan metadata", remote_date, out)
    local = paths.boundary_snapshots()
    latest = local[-1][0] if local else None
    changed = remote == "" or remote != latest

    bounds: Snapshot | None = None
    if changed:
        bounds = _step("ingest boundaries", lambda: steps.ingest_boundaries(cached), out)

    new_bounds = bounds if bounds is not None and bounds.created else None

    # Decide from state, not only from this run's ``created`` flags: a run that ingested a new
    # snapshot and then failed leaves bytes on disk that the next run will report as unchanged.
    regs = paths.register_snapshots()
    bnds = paths.boundary_snapshots()
    state = {
        "register": regs[-1][0] if regs else register.as_of,
        "boundaries": bnds[-1][0] if bnds else (bounds.as_of if bounds is not None else None),
    }
    marker = paths.manifest_dir / BUILD_MARKER
    uncurated = bool(bnds) and not paths.boundaries_parquet(bnds[-1][0]).is_file()
    pending = (
        register.created or new_bounds is not None or uncurated or _read_marker(marker) != state
    )
    if not pending:
        out("no change: register and boundaries are unchanged and already built; nothing to do")
        return 0

    to_curate = new_bounds
    if to_curate is None and uncurated:
        to_curate = Snapshot("boundaries", bnds[-1][0], bnds[-1][1], "", created=False)
    if to_curate is not None:
        snap = to_curate
        _step("curate boundaries", lambda: steps.curate_boundaries(snap), out)
    _step("load", steps.load, out)
    _step("dbt snapshot-all", steps.dbt_snapshot_all, out)
    warned = _step("dbt build", steps.dbt_build, out)
    for name in warned:
        out(f"monthly: dbt test warned: {name}")
    for name, fn in steps.post_build:
        _step(name, fn, out)
    _step("record build", lambda: _write_marker(marker, state), out)
    out("monthly: done")
    return 0
