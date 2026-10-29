"""Download budget for the Sentinel-2 trend run, estimated before anything is fetched.

Each annual window downloads two 10 m bands plus the fmask layer over a project's
bounding box for every observation. The estimate is coarse on purpose (bounding
box, not polygon; a fixed observation count) so it errs high. ``accu-tracker s2
estimate`` prints it; ``s2 run`` refuses to start over the cap.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import floor

import geopandas as gpd
from shapely.geometry.base import BaseGeometry

from accu_tracker.boundaries import AREA_EPSG

ASSUMED_OBS_PER_WINDOW = 25
BYTES_PER_PIXEL_OBS = 5  # two uint16 reflectance bands + one uint8 fmask
WINDOW = ("08-01", "10-31")  # late winter to spring: low cloud, green plantings
YEARS = range(2017, 2027)  # Sentinel-2 A+B coverage over WA
DEFAULT_CAP_GB = 10.0


def pixels_for(area_ha: float, resolution_m: float = 10.0) -> int:
    """Pixels needed to cover ``area_ha`` at ``resolution_m``, rounding halves up.

    ``round`` is avoided because it rounds halves to even (62.5 becomes 62), which would
    undercount an estimate that is meant to err high.
    """
    return floor(area_ha * 10_000 / (resolution_m * resolution_m) + 0.5)


def bbox_pixels(geometry: BaseGeometry, geometry_crs: int | str, resolution_m: float = 10.0) -> int:
    """Grid cells in the bounding box of ``geometry`` on the EPSG:3577 grid."""
    projected = gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(epsg=AREA_EPSG)
    minx, miny, maxx, maxy = (float(v) for v in projected.total_bounds)
    cols = max(1, -(-round(maxx - minx) // round(resolution_m)))
    rows = max(1, -(-round(maxy - miny) // round(resolution_m)))
    return int(cols * rows)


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
    pixels: int
    years: int
    observations_per_window: int
    total_bytes: int
    cap_bytes: int

    @property
    def over_cap(self) -> bool:
        return self.total_bytes > self.cap_bytes

    def summary(self) -> str:
        cap_gb = self.cap_bytes / 1024**3
        verdict = "OVER CAP" if self.over_cap else "within cap"
        return "\n".join(
            [
                f"projects: {self.project_count}",
                f"bounding-box pixels at 10 m: {self.pixels:,}",
                f"years: {self.years}, observations per window: {self.observations_per_window}",
                f"estimated download: {format_bytes(self.total_bytes)} "
                f"(cap {cap_gb:.1f} GB, {verdict})",
            ]
        )


def estimate(
    pixels_per_project: Sequence[int],
    *,
    years: Iterable[int] = YEARS,
    observations: int = ASSUMED_OBS_PER_WINDOW,
    cap_gb: float = DEFAULT_CAP_GB,
) -> Estimate:
    year_count = len(list(years))
    pixels = sum(pixels_per_project)
    return Estimate(
        project_count=len(pixels_per_project),
        pixels=pixels,
        years=year_count,
        observations_per_window=observations,
        total_bytes=estimate_bytes(pixels, years=year_count, observations=observations),
        cap_bytes=int(cap_gb * 1024**3),
    )
