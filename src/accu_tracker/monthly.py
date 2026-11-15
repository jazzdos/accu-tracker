"""Monthly run: ingest the register and boundaries, then curate, load and build only on change.

The run asks CKAN for the boundaries resource dates once, downloads the boundaries zip only when
the remote date differs from the latest local snapshot, and stops at the first failing step.
Steps are injected through ``MonthlySteps`` so tests run the flow without network or dbt.
With ``publish`` the run also exports and uploads after ``dbt build``; a run with nothing to
build publishes nothing, and a failed export or upload fails the run before the build marker.
Warned dbt tests are listed in the output after ``dbt build``; they do not fail the run or alert.
The ACCU steps load with ``load_accu_tables`` and build with ``--exclude tag:offsets``, so an
offsets file or model cannot stop them.
With ``offsets`` the run then ingests, curates, loads, replays (``dbt snapshot-offsets``) and
builds (``--select tag:offsets``) the WA offsets register, in that order, after the ACCU steps
and after ``--publish``'s export and upload. The offsets steps are skipped, with one
``offsets unchanged`` line, when the ingest added no snapshot, the latest snapshot is curated and
``monthly-offsets-build.json`` matches the latest offsets snapshot and the ACCU state. An ACCU
failure raises ``MonthlyError`` and the run exits 1 without reaching the offsets steps. An offsets
failure skips the later offsets steps, leaves the ACCU outputs and build marker in place and the
run returns ``OFFSETS_FAILED_EXIT`` (4).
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
from accu_tracker.load import load_accu_tables, load_offsets_tables
from accu_tracker.offsets import curate_offset_accu_overlap, curate_offsets, ingest_offsets
from accu_tracker.snapshots import (
    OFFSETS_SELECTOR,
    PROJECT_DIR,
    build,
    snapshot_all,
    snapshot_offsets,
)

BUILD_MARKER = "monthly-build.json"
OFFSETS_BUILD_MARKER = "monthly-offsets-build.json"
OFFSETS_FAILED_EXIT = 4
OFFSETS_STEPS = (
    "ingest offsets",
    "curate offsets",
    "load offsets",
    "dbt snapshot-offsets",
    "dbt build offsets",
)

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
class OffsetsSteps:
    ingest: Callable[[Fetch], Snapshot]
    curate: Callable[[], None]
    load: Callable[[], None]
    history: Callable[[], None]
    dbt_build: Callable[[], Sequence[str]]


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
    # Set by ``--offsets``; runs after the ACCU steps and ``post_build``.
    offsets: OffsetsSteps | None = None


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


def offsets_steps(paths: Paths, *, sources_md: Path, project_dir: Path) -> OffsetsSteps:
    """Wire the real offsets functions. Builds closures only."""

    def ingest_step(fetch: Fetch) -> Snapshot:
        return ingest_offsets(paths, sources_md=sources_md, fetch=fetch).snapshot

    def curate_step() -> None:
        for as_of, _ in paths.offsets_snapshots():
            if not (
                paths.offsets_rows_parquet(as_of).is_file()
                and paths.offsets_geometry_parquet(as_of).is_file()
            ):
                curate_offsets(paths, as_of)
        curate_offset_accu_overlap(paths)

    def load_step() -> None:
        load_offsets_tables(paths)

    def history_step() -> None:
        snapshot_offsets(paths, project_dir=project_dir)

    def build_step() -> Sequence[str]:
        return build(paths, project_dir=project_dir, select=(OFFSETS_SELECTOR,))

    return OffsetsSteps(
        ingest=ingest_step,
        curate=curate_step,
        load=load_step,
        history=history_step,
        dbt_build=build_step,
    )


def default_steps(
    paths: Paths,
    *,
    sources_md: Path = SOURCES_MD,
    project_dir: Path = PROJECT_DIR,
    publish: bool = False,
    offsets: bool = False,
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
        load_accu_tables(paths)

    def snapshot_step() -> None:
        snapshot_all(paths, project_dir=project_dir)

    def build_step() -> Sequence[str]:
        return build(paths, project_dir=project_dir, exclude=(OFFSETS_SELECTOR,))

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
        offsets=(
            offsets_steps(paths, sources_md=sources_md, project_dir=project_dir)
            if offsets
            else None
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
    state = _run_accu(paths, fetch=fetch, steps=steps, out=out)
    if steps.offsets is None:
        return 0
    return _run_offsets(paths, fetch=fetch, steps=steps.offsets, accu_state=state, out=out)


def _run_offsets(
    paths: Paths,
    *,
    fetch: Fetch,
    steps: OffsetsSteps,
    accu_state: dict[str, str | None],
    out: Callable[[str], None],
) -> int:
    try:
        snap = _step("ingest offsets", lambda: steps.ingest(fetch), out)
        snapshots = paths.offsets_snapshots()
        latest = snapshots[-1][0] if snapshots else snap.as_of
        state: dict[str, str | None] = {
            "offsets": latest,
            "register": accu_state["register"],
            "boundaries": accu_state["boundaries"],
        }
        marker = paths.manifest_dir / OFFSETS_BUILD_MARKER
        curated = (
            paths.offsets_rows_parquet(latest).is_file()
            and paths.offsets_geometry_parquet(latest).is_file()
        )
        if not snap.created and curated and _read_marker(marker) == state:
            out(
                f"monthly: offsets unchanged: snapshot {latest} is already built; "
                "skipped the later offsets steps"
            )
            return 0
        _step("curate offsets", steps.curate, out)
        _step("load offsets", steps.load, out)
        _step("dbt snapshot-offsets", steps.history, out)
        warned = _step("dbt build offsets", steps.dbt_build, out)
        for name in warned:
            out(f"monthly: dbt test warned: {name}")
        _step("record offsets build", lambda: _write_marker(marker, state), out)
    except MonthlyError as exc:
        out(f"monthly: offsets failed, later offsets steps skipped: {exc}")
        return OFFSETS_FAILED_EXIT
    out("monthly: offsets done")
    return 0


def _run_accu(
    paths: Paths,
    *,
    fetch: Fetch,
    steps: MonthlySteps,
    out: Callable[[str], None],
) -> dict[str, str | None]:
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
        return state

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
    return state
