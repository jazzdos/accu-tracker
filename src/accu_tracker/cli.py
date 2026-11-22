"""Command line entry point: ``accu-tracker [--data-root DIR] [--duckdb FILE] <group> <command>``.

Nothing downloads without ``--yes``. The `--yes` gate in AGENTS.md
applies to ``ingest`` without ``--from-file`` (``ingest cea``, ``ingest offsets`` and
``ingest abs-states`` always download, and ``ingest offsets --estimate`` requests a count and
one small page), to ``ingest wayback``, to ``monthly`` and to ``s2 run``; ``s2 estimate``
prints the download budget first so the decision is informed. ``s2 run`` exits 2 when it refuses to
start (no ``--yes``, estimate over the cap, a load unit that cannot fit even one block-sized
chunk at one worker inside ``--memory-gb``, or ``--threads`` above 1 with a ``load_ard`` that
has no ``pool`` parameter) and 3 when measured downloads reach ``--cap-gb``.
``--subject offsets`` runs the same engine on current WA offset sites and writes
``curated/offset_vegetation_trend.parquet`` instead of the ACCU results file.
``s2 estimate --subject offsets`` also prints the site, ring and combined estimate lines for
the 500 m context ring, reading local data only. ``s2 run --subject offsets --ring`` measures
the ring instead of the site and writes ``curated/offset_ring_vegetation_trend.parquet``.
``s2 ring-land-fraction [--threshold T]`` reads local data only, writes
``curated/offset_ring_land_fraction.parquet`` and lists the rings whose share inside the ABS WA
boundary is under T (default 0.9; no download, no ``--yes``).
``s2 ring-water [--threshold T]`` reads the ring results and the land-fraction file, lists the
rings at or above T whose own NDVI reads as water, local data only, writes nothing.
``monthly --offsets`` exits 4 when an offsets step fails.
``site preview-data`` copies an export's manifest and the files it names into ``site/data``.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from geoframe import dea

from accu_tracker import budget, preflip, preview, s2_trend, upload
from accu_tracker.abs_states import ingest_abs_states
from accu_tracker.boundaries import curate
from accu_tracker.cea import curate_cea, ingest_cea, subset_project_ids
from accu_tracker.config import Paths
from accu_tracker.export import run_export
from accu_tracker.ingest import Snapshot, http_fetch, ingest_boundaries, ingest_register
from accu_tracker.load import load_tables
from accu_tracker.load_units import LoadUnit
from accu_tracker.monthly import SOURCES_MD, MonthlyError, default_steps, run_monthly
from accu_tracker.offsets import (
    DEFAULT_PAGE_SIZE,
    curate_offset_accu_overlap,
    curate_offsets,
    estimate_offsets,
    ingest_offsets,
)
from accu_tracker.offsets_gpkg import write_offsets_gpkg
from accu_tracker.snapshots import PROJECT_DIR, DbtError, build, snapshot_all, snapshot_offsets
from accu_tracker.wayback import ingest_wayback

DOWNLOAD_GATE_MESSAGE = "refusing to download without --yes"
S2_SUBJECTS = ("accu", "offsets")


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not value > 0 or value == float("inf"):
        raise argparse.ArgumentTypeError(f"must be a positive number, got {text}")
    return value


def _unit_fraction(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError(f"must be above 0 and at most 1, got {text}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="accu-tracker", description=__doc__)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="data root (default $ACCU_TRACKER_DATA or ~/data/accu-tracker)",
    )
    parser.add_argument(
        "--duckdb",
        type=Path,
        default=None,
        help="DuckDB file (default $ACCU_TRACKER_DUCKDB or <data-root>/curated)",
    )
    groups = parser.add_subparsers(dest="group", required=True)

    ingest = groups.add_parser("ingest", help="store a register, boundaries or CEA snapshot")
    datasets = ingest.add_subparsers(dest="dataset", required=True)
    for dataset in ("register", "boundaries"):
        sub = datasets.add_parser(dataset)
        sub.add_argument(
            "--from-file",
            type=Path,
            default=None,
            help="store this local file instead of downloading",
        )
        sub.add_argument(
            "--as-of", default=None, help="snapshot date YYYY-MM-DD (with --from-file)"
        )
        sub.add_argument("--yes", action="store_true", help="allow the download")
        sub.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))
    wayback = datasets.add_parser(
        "wayback", help="backfill register snapshots from Internet Archive captures"
    )
    wayback.add_argument("--yes", action="store_true", help="allow the download")
    wayback.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))
    cea = datasets.add_parser("cea", help="download CEA zips for the WA plantings subset")
    cea.add_argument("--yes", action="store_true", help="allow the download")
    cea.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))
    offsets = datasets.add_parser(
        "offsets", help="download the WA Offsets Register (layer 58) as a raw snapshot"
    )
    offsets.add_argument("--yes", action="store_true", help="allow the download")
    offsets.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))
    offsets.add_argument(
        "--as-of", default=None, help="snapshot date YYYY-MM-DD, default today UTC"
    )
    offsets.add_argument(
        "--page-size",
        type=_positive_int,
        default=DEFAULT_PAGE_SIZE,
        help="features per request (default %(default)s; the service maximum is 10000)",
    )
    offsets.add_argument(
        "--estimate",
        action="store_true",
        help="with --yes, request the row count and one page of at most 25 features, "
        "print the estimated download size, store nothing",
    )

    abs_states = datasets.add_parser(
        "abs-states",
        help="download the ABS ASGS 2021 Western Australia state boundary as a raw snapshot",
    )
    abs_states.add_argument("--yes", action="store_true", help="allow the download")
    abs_states.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))
    abs_states.add_argument(
        "--as-of", default=None, help="snapshot date YYYY-MM-DD, default today UTC"
    )

    curate_group = groups.add_parser("curate").add_subparsers(dest="dataset", required=True)
    curate_sub = curate_group.add_parser("boundaries", help="zip shapefile to GeoParquet + areas")
    curate_sub.add_argument("--as-of", default=None, help="raw snapshot to curate (default latest)")
    curate_group.add_parser("cea", help="CEA zips to one GeoParquet with EPSG:3577 areas")
    curate_offsets_sub = curate_group.add_parser(
        "offsets",
        help=(
            "raw offsets pages to one repaired geometry, EPSG:3577 area and fingerprint per "
            "offset, then the offset and ACCU project overlap table"
        ),
    )
    curate_offsets_sub.add_argument(
        "--as-of", default=None, help="raw snapshot to curate (default latest)"
    )

    groups.add_parser("load", help="load every raw snapshot into DuckDB schema raw")

    dbt = groups.add_parser("dbt").add_subparsers(dest="command", required=True)
    for command in ("snapshot-all", "snapshot-offsets", "build"):
        dbt.add_parser(command).add_argument("--project-dir", type=Path, default=PROJECT_DIR)

    monthly = groups.add_parser(
        "monthly",
        help=(
            "refresh everything: ingest, curate, load, dbt snapshot-all, dbt build, "
            "optionally export and upload and the WA offsets register"
        ),
    )
    monthly.add_argument("--yes", action="store_true", help="allow the downloads")
    monthly.add_argument(
        "--publish",
        action="store_true",
        help="after dbt build, export and upload "
        "(needs ACCU_TRACKER_UPLOAD_BUCKET and ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION)",
    )
    monthly.add_argument(
        "--offsets",
        action="store_true",
        help="after the ACCU steps (and export and upload with --publish) ingest, curate, load, "
        "replay and build the WA offsets register; an offsets failure exits 4 and the ACCU "
        "outputs of the run stand",
    )
    monthly.add_argument("--sources", type=Path, default=SOURCES_MD)
    monthly.add_argument("--project-dir", type=Path, default=PROJECT_DIR)

    export = groups.add_parser("export", help="write versioned mart files and a manifest")
    export.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))

    up = groups.add_parser("upload", help="upload the export and invalidate the CDN cache")
    up.add_argument(
        "--bucket", default=None, help="S3 bucket (default env ACCU_TRACKER_UPLOAD_BUCKET)"
    )
    up.add_argument(
        "--prefix",
        default=None,
        help="key prefix (default env ACCU_TRACKER_UPLOAD_PREFIX, else data/)",
    )
    up.add_argument(
        "--distribution-id",
        default=None,
        help="CloudFront distribution (default env ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION)",
    )
    up.add_argument("--region", default="ap-southeast-2")

    pre = groups.add_parser(
        "preflip", help="check the site bundle and export before var.public = true"
    )
    pre.add_argument("--site", type=Path, required=True)
    pre.add_argument("--export", type=Path, required=True, dest="export_dir")
    pre.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))
    pre.add_argument(
        "--deny",
        action="append",
        default=[],
        metavar="TERM",
        help="owner user name or local hostname to forbid; repeatable; "
        f"also read from comma-separated env {preflip.DENY_ENV}",
    )

    offsets_group = groups.add_parser("offsets", help="local files for viewing WA offsets")
    gpkg = offsets_group.add_subparsers(dest="command", required=True).add_parser(
        "gpkg", help="write one GeoPackage of the offsets for a desktop GIS"
    )
    gpkg.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output path, default <data root>/reports/offsets/offsets-<as_of>.gpkg",
    )
    gpkg.add_argument("--sources", type=Path, default=Path("data/SOURCES.md"))

    site_group = groups.add_parser("site", help="local files for previewing the site")
    preview_data = site_group.add_subparsers(dest="command", required=True).add_parser(
        "preview-data",
        help="copy an export's manifest.json and only the files it names into a local folder",
    )
    preview_data.add_argument(
        "--from",
        dest="source",
        type=Path,
        required=True,
        help="export folder holding manifest.json",
    )
    preview_data.add_argument(
        "--to",
        type=Path,
        default=Path("site/data"),
        help="folder to fill, default site/data; copies only what the manifest names",
    )

    s2 = groups.add_parser("s2").add_subparsers(dest="command", required=True)
    ring_land = s2.add_parser(
        "ring-land-fraction",
        help="share of each 500 m offset context ring inside the ABS WA boundary (local data)",
    )
    ring_land.add_argument(
        "--threshold",
        type=_unit_fraction,
        default=s2_trend.LAND_FRACTION_THRESHOLD,
        metavar="T",
        help="list rings with a land fraction under T, above 0 and at most 1 (default %(default)s)",
    )
    ring_water = s2.add_parser(
        "ring-water",
        help="offset context rings over inland water by their own NDVI, from local files only",
    )
    ring_water.add_argument(
        "--threshold",
        type=_unit_fraction,
        default=s2_trend.LAND_FRACTION_THRESHOLD,
        metavar="T",
        help="rings with a land fraction under T are not listed, above 0 and at most 1 "
        "(default %(default)s)",
    )
    for command in ("estimate", "run"):
        sub = s2.add_parser(command)
        sub.add_argument(
            "--subject",
            choices=S2_SUBJECTS,
            default="accu",
            help="accu is WA ACCU projects (the default); offsets is current WA offset sites "
            "from marts.dim_offset that are not fund-only and have a curated polygon, with "
            "results in curated/offset_vegetation_trend.parquet; s2 estimate with offsets also "
            "prints the ring, offset_site, offset_ring and combined lines for the 500 m ring",
        )
        selection = sub.add_mutually_exclusive_group()
        selection.add_argument("--sample", type=int, default=20, help="stratified sample size")
        selection.add_argument("--full", action="store_true", help="every project in the subset")
        selection.add_argument(
            "--only",
            nargs="+",
            default=None,
            metavar="ID",
            help="project IDs, or offset IDs with --subject offsets",
        )
        sub.add_argument("--years", nargs="+", type=int, default=list(budget.YEARS))
        sub.add_argument(
            "--cap-gb",
            type=float,
            default=budget.DEFAULT_CAP_GB,
            help="download cap in GiB (binary, 1024**3 bytes; default %(default)s). s2 run "
            "refuses to start when the estimate is over it (exit 2) and stops when measured "
            "downloads reach it (exit 3). The measured check is per invocation, so a rerun "
            "starts a fresh count; it counts GDAL raster bytes, not STAC searches; a "
            "project-year in flight finishes, so a run may overshoot by one project-year",
        )
        sub.add_argument("--observations", type=int, default=budget.ASSUMED_OBS_PER_WINDOW)
        sub.add_argument(
            "--block-size",
            type=_positive_int,
            default=budget.DEFAULT_BLOCK_PX,
            metavar="PIXELS",
            help="COG block edge in pixels used to round each load unit out "
            f"(default {budget.DEFAULT_BLOCK_PX}, pending the pilot against DEA's real value)",
        )
        sub.add_argument(
            "--memory-gb",
            type=_positive_float,
            default=budget.DEFAULT_MEMORY_GB,
            metavar="GB",
            help="memory budget for one load in GiB (default %(default)s, matching "
            "luminosity's MemoryMax=4G). Units whose estimated peak exceeds it are loaded in "
            "dask chunks, the others unchunked; s2 run refuses to start (exit 2) when a unit "
            "cannot fit one --block-size chunk at one worker",
        )
        sub.add_argument(
            "--threads",
            type=_positive_int,
            default=1,
            metavar="N",
            help="read threads per load (default %(default)s); passed to geoframe load_ard "
            "as pool for units that fit the memory budget, and used as the dask worker count "
            "for chunked units. On s2 estimate it makes the printed chunk edge and workers "
            "match the run. It sets the read threads per load only: the cap, the bytes report "
            "and the results are unchanged. A value above 1 makes s2 run refuse to start "
            "(exit 2) when load_ard has no pool parameter",
        )
        if command == "run":
            sub.add_argument("--yes", action="store_true", help="allow the download")
            sub.add_argument(
                "--retry-failed",
                action="store_true",
                help="rerun only the project-years recorded as failed, replacing their rows, "
                "and skip everything else; still needs --yes",
            )
            sub.add_argument(
                "--ring",
                action="store_true",
                help="with --subject offsets, measure the 500 m ring around each selected site "
                "(buffered in EPSG:3577, minus every offset polygon, extent offset_ring) instead "
                "of the site, and write curated/offset_ring_vegetation_trend.parquet and "
                "reports/offset_ring_s2_bytes_<UTC>.csv; the site results are not read or "
                "written; still needs --yes",
            )
    return parser


def _ingest_wayback(args: argparse.Namespace, paths: Paths) -> int:
    if not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2
    try:
        result = ingest_wayback(paths, sources_md=args.sources, fetch=http_fetch)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for snapshot in result.created:
        print(f"stored {snapshot.as_of} {snapshot.path}")
    for snapshot in result.duplicates:
        print(f"unchanged {snapshot.as_of}")
    for capture, reason in result.skipped:
        print(f"skipped {capture.timestamp} {reason}")
    print(f"wayback: {result.summary()}")
    return 0


def _ingest_cea(args: argparse.Namespace, paths: Paths) -> int:
    if not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2

    def report(snapshot: Snapshot) -> None:
        state = "stored" if snapshot.created else "unchanged"
        print(f"cea {snapshot.as_of} {state} {snapshot.path.stem}: {snapshot.path}", flush=True)

    result = ingest_cea(
        paths,
        sources_md=args.sources,
        fetch=http_fetch,
        project_ids=subset_project_ids(paths),
        progress=report,
    )
    print(
        f"cea: {result.created} stored, {result.unchanged} unchanged, "
        f"subset projects without a CEA URL {result.without_url}"
    )
    return 0


def _ingest_offsets(args: argparse.Namespace, paths: Paths) -> int:
    if not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2
    if args.estimate:
        print(estimate_offsets(http_fetch, page_size=args.page_size).summary())
        return 0
    result = ingest_offsets(
        paths,
        sources_md=args.sources,
        fetch=http_fetch,
        page_size=args.page_size,
        as_of=args.as_of,
    )
    snapshot = result.snapshot
    state = "stored" if snapshot.created else "unchanged"
    print(
        f"offsets {snapshot.as_of} {state}: {snapshot.path} ({result.count} features, "
        f"{result.pages} pages of up to {result.page_size})"
    )
    return 0


def _ingest_abs_states(args: argparse.Namespace, paths: Paths) -> int:
    if not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2
    snapshot = ingest_abs_states(paths, sources_md=args.sources, fetch=http_fetch, as_of=args.as_of)
    state = "stored" if snapshot.created else "unchanged"
    print(f"abs-states {snapshot.as_of} {state}: {snapshot.path}")
    return 0


def _ingest(args: argparse.Namespace, paths: Paths) -> int:
    if args.dataset == "wayback":
        return _ingest_wayback(args, paths)
    if args.dataset == "cea":
        return _ingest_cea(args, paths)
    if args.dataset == "offsets":
        return _ingest_offsets(args, paths)
    if args.dataset == "abs-states":
        return _ingest_abs_states(args, paths)
    if args.from_file is None and not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2
    ingest = ingest_register if args.dataset == "register" else ingest_boundaries
    snapshot = ingest(
        paths,
        sources_md=args.sources,
        fetch=http_fetch if args.from_file is None else None,
        from_file=args.from_file,
        as_of=args.as_of,
    )
    state = "stored" if snapshot.created else "unchanged"
    print(f"{snapshot.dataset} {snapshot.as_of} {state}: {snapshot.path}")
    return 0


def _curate(args: argparse.Namespace, paths: Paths) -> int:
    if args.dataset == "cea":
        return _curate_cea(paths)
    if args.dataset == "offsets":
        return _curate_offsets(args, paths)
    return _curate_boundaries(args, paths)


def _curate_cea(paths: Paths) -> int:
    print(curate_cea(paths).summary())
    return 0


def _curate_offsets(args: argparse.Namespace, paths: Paths) -> int:
    snapshots = paths.offsets_snapshots()
    if not snapshots:
        print(
            f"no raw offsets snapshot under {paths.offsets_dir}; "
            "run `accu-tracker ingest offsets` first",
            file=sys.stderr,
        )
        return 1
    if args.as_of is None:
        as_of = snapshots[-1][0]
    elif any(a == args.as_of for a, _ in snapshots):
        as_of = args.as_of
    else:
        print(
            f"no raw offsets snapshot in {paths.offsets_dir / args.as_of}",
            file=sys.stderr,
        )
        return 1
    print(curate_offsets(paths, as_of).summary())
    print(curate_offset_accu_overlap(paths).summary())
    return 0


def _curate_boundaries(args: argparse.Namespace, paths: Paths) -> int:
    snapshots = paths.boundary_snapshots()
    if not snapshots:
        print(
            "no raw boundaries snapshot; run `accu-tracker ingest boundaries` first",
            file=sys.stderr,
        )
        return 1
    if args.as_of is None:
        as_of, zip_path = snapshots[-1]
    else:
        matches = [(a, p) for a, p in snapshots if a == args.as_of]
        if not matches:
            print(f"no raw boundaries snapshot for {args.as_of}", file=sys.stderr)
            return 1
        as_of, zip_path = matches[0]
    out = paths.boundaries_parquet(as_of)
    gdf = curate(zip_path, as_of, out)
    print(f"boundaries {as_of}: {len(gdf)} polygons -> {out}")
    return 0


def _load(paths: Paths) -> int:
    for name, count in load_tables(paths).items():
        print(f"{name}: {count}")
    return 0


def _dbt(args: argparse.Namespace, paths: Paths) -> int:
    if args.command == "snapshot-all":
        as_ofs = snapshot_all(paths, project_dir=args.project_dir)
        print(f"snapshotted {len(as_ofs)} register dates: {', '.join(as_ofs)}")
    elif args.command == "snapshot-offsets":
        as_ofs = snapshot_offsets(paths, project_dir=args.project_dir)
        print(f"snapshotted {len(as_ofs)} offsets dates: {', '.join(as_ofs)}")
    else:
        for name in build(paths, project_dir=args.project_dir):
            print(f"dbt test warned: {name}")
        print("dbt build passed")
    return 0


def _monthly(args: argparse.Namespace, paths: Paths) -> int:
    if not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2
    steps = default_steps(
        paths,
        sources_md=args.sources,
        project_dir=args.project_dir,
        publish=args.publish,
        offsets=args.offsets,
    )
    return run_monthly(paths, fetch=http_fetch, steps=steps)


def _export(args: argparse.Namespace, paths: Paths) -> int:
    manifest = run_export(paths, args.sources)
    for logical, entry in manifest["files"].items():
        print(f"{logical} -> {paths.export_dir / entry['file']}")
    print(f"manifest -> {paths.export_dir / 'manifest.json'}")
    return 0


def _offsets(args: argparse.Namespace, paths: Paths) -> int:
    print(write_offsets_gpkg(paths, args.sources, out=args.out).summary())
    return 0


def _site(args: argparse.Namespace, paths: Paths) -> int:
    names = preview.copy_preview_data(args.source, args.to)
    print(f"copied {len(names)} files and manifest.json to {args.to}")
    return 0


def _upload(args: argparse.Namespace, paths: Paths) -> int:
    bucket = args.bucket or os.environ.get("ACCU_TRACKER_UPLOAD_BUCKET")
    distribution_id = args.distribution_id or os.environ.get("ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION")
    prefix = args.prefix or os.environ.get("ACCU_TRACKER_UPLOAD_PREFIX") or "data/"
    if not bucket:
        print("error: no bucket; pass --bucket or set ACCU_TRACKER_UPLOAD_BUCKET", file=sys.stderr)
        return 2
    if not distribution_id:
        print(
            "error: no distribution id; pass --distribution-id or set "
            "ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION",
            file=sys.stderr,
        )
        return 2
    s3, cloudfront = upload.make_clients(args.region)
    result = upload.run_upload(
        paths,
        s3=s3,
        cloudfront=cloudfront,
        bucket=bucket,
        distribution_id=distribution_id,
        prefix=prefix,
    )
    for key in result.uploaded:
        print(f"uploaded {key}")
    for key in result.skipped:
        print(f"skipped {key} (already present)")
    print(f"manifest -> {result.manifest_key}")
    invalidated = "/" + result.manifest_key.removesuffix("manifest.json") + "*"
    print(f"invalidation {result.invalidation_id} for {invalidated}")
    return 0


def _select_projects(args: argparse.Namespace, paths: Paths) -> list[s2_trend.Project]:
    offsets = args.subject == "offsets"
    projects = s2_trend.load_offset_subset(paths) if offsets else s2_trend.load_subset(paths)
    if args.only:
        wanted = set(args.only)
        projects = [p for p in projects if p.project_id in wanted]
        missing = wanted - {p.project_id for p in projects}
        if missing:
            label = "offsets subset" if offsets else "subset"
            raise ValueError(f"not in the {label}: {', '.join(sorted(missing))}")
        return projects
    if args.full:
        return projects
    return s2_trend.stratified_sample(projects, args.sample)


def _unit_name(unit: LoadUnit) -> str:
    return f"{unit.project_id} ({', '.join(unit.parcel_ids)})"


def _refusal_message(
    refused: Sequence[tuple[LoadUnit, budget.UnitMemoryPlan]], args: argparse.Namespace
) -> str:
    shown = refused[:5]
    lines = [
        f"{len(refused)} load unit(s) cannot fit the {args.memory_gb} GiB memory budget "
        f"(observations used: {args.observations}, from --observations; s2 run uses each "
        "unit's searched count):"
    ]
    for unit, plan in shown:
        lines.append(
            f"  {unit.project_id}, parcels {', '.join(unit.parcel_ids)}, "
            f"{plan.observations} observations: {plan.describe()}"
        )
    if len(refused) > len(shown):
        lines.append(f"  and {len(refused) - len(shown)} more")
    lines.append(
        "raise --memory-gb, reduce --block-size, or shrink the selection "
        "(--threads cannot help: one worker is already the floor)"
    )
    return "\n".join(lines)


def _ring_land_fraction(args: argparse.Namespace, paths: Paths) -> int:
    table = s2_trend.ring_land_fraction_table(paths)
    s2_trend.write_ring_land_fractions(paths, table)
    threshold: float = args.threshold
    low = table[table["land_fraction"] < threshold].sort_values("land_fraction", kind="stable")
    sites = table["site_land_fraction"]
    as_of = table["boundary_as_of"].iloc[0] if len(table) else "none"
    print(
        "source CRS EPSG:7844, operation CRS EPSG:3577, area unit ha, "
        f"boundary as_of {as_of}, ring width {s2_trend.RING_WIDTH_M:g} m"
    )
    print(f"rings: {len(table)}, under {threshold:g}: {len(low)}")
    print(f"sites under 0.99 land fraction: {int((sites < 0.99).sum())} (lowest {sites.min():.4f})")
    print(f"wrote {paths.offset_ring_land_fraction}")
    if len(low):
        print("offset_id  land_fraction")
        for offset_id, fraction in zip(low["offset_id"], low["land_fraction"], strict=True):
            print(f"{offset_id}  {fraction:.4f}")
    return 0


def _ring_water(args: argparse.Namespace, paths: Paths) -> int:
    threshold: float = args.threshold
    flagged = s2_trend.water_dominated_rings(paths, threshold=threshold)
    print(
        "source CRS EPSG:7844, operation CRS EPSG:3577, units NDVI unitless, land fraction 0 to 1"
    )
    print(
        f"rule: land fraction at or above {threshold:g}, yearly ring NDVI median below "
        f"{s2_trend.WATER_NDVI_CUTOFF:g} in at least {s2_trend.WATER_YEAR_SHARE:g} "
        "of fitted years"
    )
    print(f"flagged rings: {len(flagged)}")
    if len(flagged):
        print("offset_id  land_fraction  fitted_years  low_years  median_ndvi")
        for row in flagged.itertuples(index=False):
            print(
                f"{row.offset_id}  {row.land_fraction:.4f}  {row.fitted_years}  "
                f"{row.low_years}  {row.median_ndvi:.4f}"
            )
    return 0


def _s2(args: argparse.Namespace, paths: Paths) -> int:
    if args.command == "ring-land-fraction":
        return _ring_land_fraction(args, paths)
    if args.command == "ring-water":
        return _ring_water(args, paths)
    offsets = args.subject == "offsets"
    if getattr(args, "ring", False) and not offsets:
        print("error: --ring needs --subject offsets", file=sys.stderr)
        return 2
    ring_run = offsets and getattr(args, "ring", False)
    sites = _select_projects(args, paths)
    rings: list[s2_trend.Project] = []
    if offsets and (args.command == "estimate" or ring_run):
        wanted = {site.project_id for site in sites}
        site_order = {site.project_id: i for i, site in enumerate(sites)}
        rings = sorted(
            (
                ring
                for ring in s2_trend.load_offset_subset(paths, extent=s2_trend.EXTENT_OFFSET_RING)
                if ring.project_id in wanted
            ),
            key=lambda ring: site_order[ring.project_id],
        )
    projects = rings if ring_run else sites
    if ring_run:
        out = paths.offset_ring_vegetation_trend
    elif offsets:
        out = paths.offset_vegetation_trend
    else:
        out = paths.vegetation_trend
    site_units = [unit for project in sites for unit in s2_trend.project_load_units(project)]
    ring_units = [unit for project in rings for unit in s2_trend.project_load_units(project)]
    units = ring_units if ring_run else site_units
    options = {
        "block_px": args.block_size,
        "years": args.years,
        "observations": args.observations,
        "cap_gb": args.cap_gb,
    }
    # s2_trend.run loads one load unit at a time and builds them with the same function
    # (project_load_units, so the same extent geometry and default buffer): the per-unit
    # estimate is the footprint the cap guards.
    estimate = budget.estimate(units, **options, project_count=len(projects))
    print(estimate.summary())
    if offsets:
        print(f"subject: offsets, results to {out}")
        extent = s2_trend.EXTENT_OFFSET_RING if ring_run else s2_trend.EXTENT_OFFSET_SITE
        print(f"extent: {len(projects)} {extent}")
    else:
        n_cea = sum(p.extent == s2_trend.EXTENT_CEA for p in projects)
        print(f"extent: {n_cea} cea, {len(projects) - n_cea} project_area")
    if offsets and (args.command == "estimate" or ring_run):
        site_est = budget.estimate(site_units, **options, project_count=len(sites))
        ring_est = budget.estimate(ring_units, **options, project_count=len(rings))
        both_est = budget.estimate([*site_units, *ring_units], **options, project_count=len(sites))
        print(
            f"ring: {s2_trend.RING_WIDTH_M:g} m around each {s2_trend.EXTENT_OFFSET_SITE} "
            "polygon, buffered in EPSG:3577, minus every offset polygon; "
            f"{len(sites) - len(rings)} of {len(sites)} sites have no ring"
        )
        print(site_est.brief(s2_trend.EXTENT_OFFSET_SITE))
        print(ring_est.brief(s2_trend.EXTENT_OFFSET_RING))
        print(both_est.brief(f"{s2_trend.EXTENT_OFFSET_SITE} + {s2_trend.EXTENT_OFFSET_RING}"))
    memory = budget.MemoryBudget.from_gb(args.memory_gb, block_px=args.block_size)

    def plan_units(
        unit_list: Sequence[LoadUnit],
    ) -> list[tuple[LoadUnit, budget.UnitMemoryPlan]]:
        return [
            (
                unit,
                budget.plan_unit(
                    s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
                    observations=args.observations,
                    threads=args.threads,
                    memory=memory,
                ),
            )
            for unit in unit_list
        ]

    observations_note = f"the configured --observations {args.observations}"
    plans = plan_units(units)
    for line in budget.memory_summary_lines(
        [(_unit_name(unit), plan) for unit, plan in plans],
        memory,
        observations_note=observations_note,
    ):
        print(line)
    if args.command == "estimate":
        if rings:
            ring_plans = plan_units(ring_units)
            ring_lines = budget.memory_summary_lines(
                [(_unit_name(unit), plan) for unit, plan in ring_plans],
                memory,
                observations_note=observations_note,
            )[1:]
            for line in ring_lines:
                print(f"ring {line}")
        return 0
    if not args.yes:
        print(DOWNLOAD_GATE_MESSAGE, file=sys.stderr)
        return 2
    if estimate.over_cap:
        print(
            f"estimate {budget.format_bytes(estimate.total_bytes)} exceeds the cap of "
            f"{args.cap_gb} GiB; raise --cap-gb or shrink the selection",
            file=sys.stderr,
        )
        return 2
    refused = [(unit, plan) for unit, plan in plans if plan.refused]
    if refused:
        print(_refusal_message(refused, args), file=sys.stderr)
        return 2
    if args.threads > 1:
        try:
            s2_trend.require_pool(dea.load_ard)
        except s2_trend.PoolUnsupported as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    if ring_run:
        prefix = "offset_ring_s2_bytes"
    else:
        prefix = "offset_s2_bytes" if offsets else "s2_bytes"
    metering = s2_trend.Metering(
        counter=s2_trend.gdal_network_counter(),
        block_size=s2_trend.read_cog_block_size,
        report=paths.reports / f"{prefix}_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv",
        block_px=args.block_size,
        observations=args.observations,
        cap_bytes=estimate.cap_bytes,
    )
    kwargs: dict[str, Any] = {"metering": metering, "threads": args.threads, "memory": memory}
    if args.retry_failed:
        kwargs["retry_failed"] = True
    if offsets:
        kwargs["out"] = out
    try:
        written = s2_trend.run(paths, projects, args.years, **kwargs)
    except s2_trend.CapReached as stop:
        print(f"wrote {stop.written} project-year rows to {out}")
        print(
            f"stopped: measured {budget.format_bytes(stop.measured_bytes)} reached the cap of "
            f"{args.cap_gb} GiB; {stop.not_started} project-years not started; rerun to continue",
            file=sys.stderr,
        )
        return 3
    print(f"wrote {written} project-year rows to {out}")
    return 0


def _preflip(args: argparse.Namespace, paths: Paths) -> int:
    deny = preflip.parse_deny(args.deny, os.environ.get(preflip.DENY_ENV))
    failures = preflip.run_preflip(args.site, args.export_dir, args.sources, deny)
    for failure in failures:
        print(failure.render(), file=sys.stderr)
    if failures:
        print(f"preflip: {len(failures)} check(s) failed", file=sys.stderr)
        return 1
    print(f"preflip: pass (site {args.site}, export {args.export_dir})")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = Paths.from_env(root=args.data_root, duckdb=args.duckdb)
    try:
        if args.group == "ingest":
            return _ingest(args, paths)
        if args.group == "curate":
            return _curate(args, paths)
        if args.group == "load":
            return _load(paths)
        if args.group == "dbt":
            return _dbt(args, paths)
        if args.group == "monthly":
            return _monthly(args, paths)
        if args.group == "export":
            return _export(args, paths)
        if args.group == "upload":
            return _upload(args, paths)
        if args.group == "preflip":
            return _preflip(args, paths)
        if args.group == "offsets":
            return _offsets(args, paths)
        if args.group == "site":
            return _site(args, paths)
        return _s2(args, paths)
    except (DbtError, MonthlyError, ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
