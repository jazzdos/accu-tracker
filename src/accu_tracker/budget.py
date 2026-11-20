"""Download budget for the Sentinel-2 trend run, estimated before anything is fetched.

Each annual window downloads two 10 m bands plus the fmask layer for every
observation. The estimate is made per load unit (a group of overlapping parcels of
one project, see ``load_units``): the unit's EPSG:3577 bounding box is rounded out to
whole COG blocks on a block grid aligned to the EPSG:3577 origin, because a COG read
fetches whole blocks. A fixed observation count keeps it coarse. DEA files are
UTM-tiled, not on the EPSG:3577 grid, so the figure is approximate. ``accu-tracker
s2 estimate`` prints it; ``s2 run`` refuses to start over the cap.

During ``s2 run`` the estimate is compared per project with the bytes actually
downloaded (``MeasuredBytes``, printed and written as CSV under ``<data root>/reports/``),
and the block size read from the first item's COG header is printed beside the
configured one (``block_size_line``). The cap also stops the run once the measured bytes
reach it (``s2_trend.Metering.cap_bytes``, the same ``cap_gb * 1024**3`` as ``estimate``).
``cap_gb`` is binary gibibytes (GiB, 1024**3 bytes) and byte counts are labelled in binary
units (KiB, MiB, GiB, TiB).
"""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import ceil, floor, isqrt
from pathlib import Path

from geoframe import dea

from accu_tracker.load_units import LoadUnit

ASSUMED_OBS_PER_WINDOW = 25
BYTES_PER_PIXEL_OBS = 5  # two uint16 reflectance bands + one uint8 fmask
WINDOW = ("08-01", "10-31")  # late winter to spring: low cloud, green plantings
YEARS = range(2017, 2027)  # Sentinel-2 A+B coverage over WA
DEFAULT_CAP_GB = 1000.0
# Block size in pixels of the COG tiles. 512 is provisional: to be confirmed by the
# pilot against DEA's real value.
DEFAULT_BLOCK_PX = 512
# Provisional grouping buffer in metres for load units; the design leaves it
# unspecified.
LOAD_UNIT_BUFFER_M = 100.0
# Memory model for chunking (see ``plan_unit``). Every figure derived from these is an
# estimate, not a measurement of a running process.
# Peak bytes per pixel-observation of an unchunked two-band ``load_ard``, measured with
# tracemalloc on synthetic data (geoframe.dea.estimate_bytes: 15, 23, 29 for 1, 2, 3 bands).
MEMORY_BYTES_PER_PIXEL_OBS = 23
# Interpreter, libraries and the results held while a unit loads.
BASE_MEMORY_BYTES = 1024**3
# Per unit pixel: float32 valid values (4 B) plus the 1 B boolean parcel mask, an upper bound.
RESULT_BYTES_PER_PIXEL = 5
DEFAULT_MEMORY_GB = 4.0


def pixels_for(area_ha: float, resolution_m: float = 10.0) -> int:
    """Pixels needed to cover ``area_ha`` at ``resolution_m``, rounding halves up.

    ``round`` is avoided because it rounds halves to even (62.5 becomes 62), which would
    undercount an estimate that is meant to err high.
    """
    return floor(area_ha * 10_000 / (resolution_m * resolution_m) + 0.5)


def unit_blocks(
    bbox: tuple[float, float, float, float],
    block_px: int = DEFAULT_BLOCK_PX,
    resolution_m: float = 10.0,
) -> int:
    """COG blocks touched by an EPSG:3577 bounding box (minx, miny, maxx, maxy) in metres.

    Blocks are ``block_px * resolution_m`` metres square and aligned to the grid
    origin (0, 0). A box whose max edge lies exactly on a block boundary does not
    touch the next block; a zero-area box still touches one.
    """
    if block_px < 1:
        raise ValueError(f"block_px must be at least 1, got {block_px}")
    edge = block_px * resolution_m
    minx, miny, maxx, maxy = bbox
    cols = max(1, ceil(maxx / edge) - floor(minx / edge))
    rows = max(1, ceil(maxy / edge) - floor(miny / edge))
    return cols * rows


def project_blocks(
    units: Iterable[LoadUnit],
    block_px: int = DEFAULT_BLOCK_PX,
    resolution_m: float = 10.0,
) -> dict[str, int]:
    """Blocks per project: the sum over the project's load units."""
    totals: dict[str, int] = defaultdict(int)
    for unit in units:
        totals[unit.project_id] += unit_blocks(unit.bbox, block_px, resolution_m)
    return dict(totals)


def window(year: int) -> str:
    """STAC datetime range for one annual window."""
    return f"{year}-{WINDOW[0]}/{year}-{WINDOW[1]}"


def estimate_bytes(pixels: int, *, years: int, observations: int = ASSUMED_OBS_PER_WINDOW) -> int:
    return pixels * years * observations * BYTES_PER_PIXEL_OBS


def format_bytes(n: int) -> str:
    """Format a byte count in binary units (divisor 1024), for example ``806.6 GiB``."""
    value = float(n)
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    return f"{value:.1f} {units[index]}"


def count_observations(stamps: Iterable[datetime | None]) -> int:
    """Distinct calendar days among STAC item datetimes (one observation per solar day)."""
    return len({stamp.date() for stamp in stamps if stamp is not None})


@dataclass(frozen=True)
class Estimate:
    project_count: int
    unit_count: int
    blocks: int
    block_px: int
    years: int
    observations_per_window: int
    total_bytes: int
    cap_bytes: int

    @property
    def pixels(self) -> int:
        return self.blocks * self.block_px**2

    @property
    def over_cap(self) -> bool:
        return self.total_bytes > self.cap_bytes

    def brief(self, label: str) -> str:
        """One line: projects, load units, blocks and download against the cap."""
        verdict = "OVER CAP" if self.over_cap else "within cap"
        return (
            f"{label}: projects {self.project_count}, load units {self.unit_count}, "
            f"blocks {self.blocks:,}, estimated download {format_gib(self.total_bytes)} "
            f"(cap {self.cap_bytes / 1024**3:.1f} GiB, {verdict})"
        )

    def summary(self) -> str:
        cap_gb = self.cap_bytes / 1024**3
        verdict = "OVER CAP" if self.over_cap else "within cap"
        metres = self.block_px * 10
        return "\n".join(
            [
                f"projects: {self.project_count}",
                f"load units: {self.unit_count}",
                f"blocks: {self.blocks:,}",
                f"block size: {self.block_px} px ({metres} m) on the EPSG:3577 10 m grid",
                f"years: {self.years}, observations per window: {self.observations_per_window}",
                f"estimated download: {format_bytes(self.total_bytes)} "
                f"(cap {cap_gb:.1f} GiB, {verdict})",
                "note: approximate; the estimate uses the EPSG:3577 block grid while DEA "
                "files are UTM-tiled",
            ]
        )


def estimate(
    units: Sequence[LoadUnit],
    *,
    block_px: int = DEFAULT_BLOCK_PX,
    years: Iterable[int] = YEARS,
    observations: int = ASSUMED_OBS_PER_WINDOW,
    cap_gb: float = DEFAULT_CAP_GB,
    project_count: int | None = None,
) -> Estimate:
    """Estimate download bytes for ``units``; ``cap_gb`` is binary GiB (1024**3 bytes each)."""
    year_count = len(list(years))
    blocks = sum(project_blocks(units, block_px).values())
    if project_count is None:
        project_count = len({unit.project_id for unit in units})
    return Estimate(
        project_count=project_count,
        unit_count=len(units),
        blocks=blocks,
        block_px=block_px,
        years=year_count,
        observations_per_window=observations,
        total_bytes=estimate_bytes(
            blocks * block_px**2, years=year_count, observations=observations
        ),
        cap_bytes=int(cap_gb * 1024**3),
    )


def project_bytes(
    units: Iterable[LoadUnit],
    *,
    block_px: int = DEFAULT_BLOCK_PX,
    years: int,
    observations: int = ASSUMED_OBS_PER_WINDOW,
    resolution_m: float = 10.0,
) -> dict[str, int]:
    """Estimated download bytes per project for ``years`` annual windows.

    Same formula as ``estimate``, so the per-project figures sum to
    ``estimate(...).total_bytes`` for the same units, block size, years and observations.
    """
    return {
        project_id: estimate_bytes(blocks * block_px**2, years=years, observations=observations)
        for project_id, blocks in project_blocks(units, block_px, resolution_m).items()
    }


MEASURED_COLUMNS = ("project_id", "years", "estimated_bytes", "measured_bytes", "ratio")


def _ratio_text(ratio: float | None) -> str:
    return "n/a" if ratio is None else f"{ratio:.3f}"


@dataclass(frozen=True)
class MeasuredBytes:
    """Estimated against measured download bytes for one project's pending years in ``s2 run``."""

    project_id: str
    years: int
    estimated_bytes: int
    measured_bytes: int

    @property
    def ratio(self) -> float | None:
        if self.estimated_bytes == 0:
            return None
        return self.measured_bytes / self.estimated_bytes

    def line(self) -> str:
        return (
            f"{self.project_id}: {self.years} years, "
            f"estimated {format_bytes(self.estimated_bytes)}, "
            f"measured {format_bytes(self.measured_bytes)}, ratio {_ratio_text(self.ratio)}"
        )


def measured_total_line(rows: Sequence[MeasuredBytes]) -> str:
    estimated = sum(row.estimated_bytes for row in rows)
    measured = sum(row.measured_bytes for row in rows)
    ratio = measured / estimated if estimated else None
    return (
        f"total: {len(rows)} projects, estimated {format_bytes(estimated)}, "
        f"measured {format_bytes(measured)}, ratio {_ratio_text(ratio)}"
    )


def write_measured_csv(rows: Sequence[MeasuredBytes], path: Path) -> None:
    """Write one row per project to ``path``, replacing any existing file; no total row."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(MEASURED_COLUMNS)
        for row in rows:
            ratio = row.ratio
            writer.writerow(
                [
                    row.project_id,
                    row.years,
                    row.estimated_bytes,
                    row.measured_bytes,
                    "" if ratio is None else f"{ratio:.6f}",
                ]
            )


def block_size_line(
    configured_px: int, read: tuple[int, int] | None, reason: str | None = None
) -> str:
    """One line comparing ``--block-size`` with the block shape read from the first item's COG."""
    prefix = f"block size: configured {configured_px} px"
    if read is None:
        return f"{prefix}, first item COG not read ({reason or 'no item found'})"
    rows, cols = read
    if rows == configured_px and cols == configured_px:
        return f"{prefix}, first item COG {rows}x{cols} px, match"
    return (
        f"{prefix}, first item COG {rows}x{cols} px, MISMATCH: "
        f"rerun s2 estimate with --block-size {max(rows, cols)}"
    )


def format_gib(n: int | float) -> str:
    """Binary gibibytes with one decimal, for example ``4.0 GiB``."""
    return f"{n / 1024**3:.1f} GiB"


@dataclass(frozen=True)
class MemoryBudget:
    """Memory available to one ``s2 run`` process: the limit, a fixed base and the COG block."""

    limit_bytes: int = int(DEFAULT_MEMORY_GB * 1024**3)
    base_bytes: int = BASE_MEMORY_BYTES
    block_px: int = DEFAULT_BLOCK_PX

    def __post_init__(self) -> None:
        if self.limit_bytes <= 0:
            raise ValueError(f"limit_bytes must be positive, got {self.limit_bytes}")
        if self.base_bytes < 0:
            raise ValueError(f"base_bytes must not be negative, got {self.base_bytes}")
        if self.block_px < 1:
            raise ValueError(f"block_px must be at least 1, got {self.block_px}")

    @classmethod
    def from_gb(cls, gb: float, block_px: int = DEFAULT_BLOCK_PX) -> MemoryBudget:
        """Budget of ``gb`` binary gigabytes (the same ``1024**3`` as the download cap)."""
        return cls(limit_bytes=int(gb * 1024**3), block_px=block_px)


DEFAULT_MEMORY = MemoryBudget()


def extra_read_factor(edge_px: int, block_px: int) -> float:
    """Read amplification of chunks ``edge_px`` square: ``(1 + block_px / edge_px) ** 2``.

    Arithmetic, not measured. A chunk whose edge is not block-aligned with the grid can
    straddle up to one extra block per axis, so reads are at most this multiple of the
    unchunked read.
    """
    return (1 + block_px / edge_px) ** 2


@dataclass(frozen=True)
class UnitMemoryPlan:
    """How one load unit will be loaded, from the memory model. All byte figures are estimates.

    ``peak_bytes`` is the peak of the path that will run: the unchunked peak when the unit
    fits, the chunked peak when it is chunked, and for a refused unit the chunked peak at
    one ``block_px`` chunk and one worker (the smallest possible).
    """

    pixels: int
    observations: int
    unchunked_peak_bytes: int
    limit_bytes: int
    chunked: bool
    refused: bool
    chunk_edge_px: int | None
    workers: int | None
    peak_bytes: int
    extra_read_factor: float | None
    block_px: int

    @property
    def fits(self) -> bool:
        """True when the unit loads unchunked inside the budget."""
        return not self.chunked and not self.refused

    def describe(self) -> str:
        """One line stating the plan; every figure is labelled as an estimate."""
        budget_text = f"{format_gib(self.limit_bytes)} budget"
        unchunked = f"unchunked peak {format_gib(self.unchunked_peak_bytes)} (estimate)"
        if self.fits:
            return f"{unchunked} fits the {budget_text}: loaded unchunked"
        if self.refused:
            return (
                f"{unchunked} over the {budget_text}: cannot fit one {self.block_px} px chunk "
                f"at one worker (peak {format_gib(self.peak_bytes)} (estimate)), "
                "so s2 run refuses it"
            )
        return (
            f"{unchunked} over the {budget_text}: chunked at {self.chunk_edge_px} px "
            f"with {self.workers} workers, peak {format_gib(self.peak_bytes)} (estimate), "
            f"extra reads about {self.extra_read_factor:.2f}x (arithmetic, not measured)"
        )


def plan_unit(
    bbox: tuple[float, float, float, float],
    *,
    observations: int,
    threads: int,
    memory: MemoryBudget = DEFAULT_MEMORY,
    resolution_m: float = 10.0,
) -> UnitMemoryPlan:
    """Decide from the memory model whether a unit loads unchunked, chunked or not at all.

    ``bbox`` is the unit's projected box in metres. The unchunked peak is the base plus
    ``geoframe.dea.estimate_bytes`` grid bytes at ``MEMORY_BYTES_PER_PIXEL_OBS``; a peak
    equal to the limit fits. Otherwise the results (``RESULT_BYTES_PER_PIXEL`` per unit
    pixel) are held throughout and each of ``workers`` dask workers holds one chunk of
    ``edge_px`` square at ``observations * MEMORY_BYTES_PER_PIXEL_OBS`` bytes per pixel.
    Workers are tried from ``threads`` down to one, taking the first count whose largest
    block-multiple edge is at least ``memory.block_px``, so workers shrink before the edge
    drops below one block. When none works the unit is refused. These are estimates from
    the model, not measurements.
    """
    if observations < 1:
        raise ValueError(f"observations must be at least 1, got {observations}")
    if threads < 1:
        raise ValueError(f"threads must be at least 1, got {threads}")
    block = memory.block_px
    feature = dea.estimate_bytes(
        {"unit": bbox},
        windows=1,
        observations_per_window=observations,
        bytes_per_pixel_observation=BYTES_PER_PIXEL_OBS,
        memory_bytes_per_pixel_observation=MEMORY_BYTES_PER_PIXEL_OBS,
        block_px=block,
        resolution_m=resolution_m,
    ).features[0]
    pixels = feature.grid_pixels
    unchunked_peak = memory.base_bytes + feature.grid_bytes

    def plan(
        *, chunked: bool, refused: bool, edge: int | None, workers: int | None, peak: int
    ) -> UnitMemoryPlan:
        return UnitMemoryPlan(
            pixels=pixels,
            observations=observations,
            unchunked_peak_bytes=unchunked_peak,
            limit_bytes=memory.limit_bytes,
            chunked=chunked,
            refused=refused,
            chunk_edge_px=edge,
            workers=workers,
            peak_bytes=peak,
            extra_read_factor=extra_read_factor(edge, block) if chunked and edge else None,
            block_px=block,
        )

    if unchunked_peak <= memory.limit_bytes:
        return plan(chunked=False, refused=False, edge=None, workers=None, peak=unchunked_peak)

    results = RESULT_BYTES_PER_PIXEL * pixels
    cost = observations * MEMORY_BYTES_PER_PIXEL_OBS
    available = memory.limit_bytes - memory.base_bytes - results
    if available > 0:
        for workers in range(threads, 0, -1):
            edge = isqrt(available // (workers * cost)) // block * block
            if edge >= block:
                peak = memory.base_bytes + results + workers * edge**2 * cost
                return plan(chunked=True, refused=False, edge=edge, workers=workers, peak=peak)
    refused_peak = memory.base_bytes + results + block**2 * cost
    return plan(chunked=False, refused=True, edge=None, workers=None, peak=refused_peak)


def memory_summary_lines(
    plans: Sequence[tuple[str, UnitMemoryPlan]],
    memory: MemoryBudget,
    *,
    observations_note: str,
) -> list[str]:
    """Lines for ``s2 estimate``: the budget, the largest unit and counts by outcome.

    ``plans`` pairs a unit name with its plan. Pure: returns the lines, prints nothing.
    Every byte figure is an estimate from the memory model.
    """
    lines = [
        f"memory budget: {format_gib(memory.limit_bytes)} with a base of "
        f"{format_gib(memory.base_bytes)} (estimate), block {memory.block_px} px"
    ]
    if not plans:
        lines.append("load units: 0")
        return lines
    name, largest = max(plans, key=lambda item: item[1].pixels)
    lines.append(
        f"largest unit: {name}, {largest.pixels / 1e6:.1f} Mpx, {largest.observations} "
        f"observations ({observations_note}; the estimate runs without network and "
        "s2 run uses the searched count)"
    )
    lines.append(f"largest unit memory: {largest.describe()}")
    fit = sum(1 for _, p in plans if p.fits)
    chunked = [p for _, p in plans if p.chunked]
    refused = sum(1 for _, p in plans if p.refused)
    lines.append(
        f"load units: {len(plans)}, fit unchunked: {fit}, chunked: {len(chunked)}, "
        f"refused by s2 run: {refused}"
    )
    if chunked:
        smallest = min(p.chunk_edge_px or 0 for p in chunked)
        factors = [p.extra_read_factor for p in chunked if p.extra_read_factor is not None]
        lines.append(
            f"smallest chunk edge: {smallest} px, largest extra-read factor: "
            f"{max(factors):.2f}x (estimates, arithmetic not measured)"
        )
    return lines
