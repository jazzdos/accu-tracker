"""Monthly run: ingest the register and boundaries, then curate, load and build only on change.

The run asks CKAN for the boundaries resource dates once, downloads the boundaries zip only when
the remote date differs from the latest local snapshot, and stops at the first failing step.
Steps are injected through ``MonthlySteps`` so tests run the flow without network or dbt.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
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
    dbt_build: Callable[[], None]
    # Seam for Milestone 3 (separate story): export and upload run here, after dbt build,
    # behind a flag. Nothing is wired now.
    post_build: tuple[tuple[str, Callable[[], None]], ...] = ()


def default_steps(
    paths: Paths, *, sources_md: Path = SOURCES_MD, project_dir: Path = PROJECT_DIR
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

    def build_step() -> None:
        build(paths, project_dir=project_dir)

    return MonthlySteps(
        ingest_register=register_step,
        ingest_boundaries=boundaries_step,
        curate_boundaries=curate_step,
        load=load_step,
        dbt_snapshot_all=snapshot_step,
        dbt_build=build_step,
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
    _step("dbt build", steps.dbt_build, out)
    for name, fn in steps.post_build:
        _step(name, fn, out)
    _step("record build", lambda: _write_marker(marker, state), out)
    out("monthly: done")
    return 0
