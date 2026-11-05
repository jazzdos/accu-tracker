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
"""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import ceil, floor
from pathlib import Path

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
    value = float(n)
    units = ("B", "KB", "MB", "GB", "TB")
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
                f"(cap {cap_gb:.1f} GB, {verdict})",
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
