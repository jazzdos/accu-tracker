from datetime import UTC, datetime

import pytest
from shapely.geometry import box

from accu_tracker import budget


def test_pixels_for_one_hectare_at_ten_metres() -> None:
    assert budget.pixels_for(1.0) == 100
    assert budget.pixels_for(2.5, resolution_m=20) == 63


def test_bbox_pixels_counts_the_grid_cells_of_the_bounding_box() -> None:
    # A 1 km square in EPSG:3577 covers 100 x 100 cells at 10 m.
    square = box(-1_500_000, -3_500_000, -1_499_000, -3_499_000)
    assert budget.bbox_pixels(square, 3577, 10) == 10_000
    # In EPSG:7844 the same square is reprojected before counting, so it stays close.
    import geopandas as gpd

    lonlat = gpd.GeoSeries([square], crs=3577).to_crs(epsg=7844).iloc[0]
    assert 9_900 <= budget.bbox_pixels(lonlat, 7844, 10) <= 10_300


def test_window_and_estimate_bytes() -> None:
    assert budget.window(2020) == "2020-08-01/2020-10-31"
    assert budget.estimate_bytes(10_000, years=10, observations=25) == 12_500_000
    assert budget.format_bytes(12_500_000) == "11.9 MB"
    assert budget.format_bytes(512) == "512.0 B"
    assert budget.format_bytes(3 * 1024**3) == "3.0 GB"


def test_count_observations_counts_distinct_days() -> None:
    stamps = [
        datetime(2021, 8, 1, 2, 0, tzinfo=UTC),
        datetime(2021, 8, 1, 2, 1, tzinfo=UTC),
        datetime(2021, 8, 6, 2, 0, tzinfo=UTC),
        None,
    ]
    assert budget.count_observations(stamps) == 2


def test_estimate_flags_the_cap() -> None:
    small = budget.estimate([10_000, 10_000], years=range(2017, 2027), observations=25, cap_gb=10.0)
    assert small.project_count == 2
    assert small.pixels == 20_000
    assert small.total_bytes == 25_000_000
    assert small.over_cap is False
    assert "projects: 2" in small.summary()
    assert "cap 10.0 GB" in small.summary()
    large = budget.estimate([200_000_000], years=range(2017, 2027), observations=25, cap_gb=10.0)
    assert large.over_cap is True
    assert large.total_bytes == pytest.approx(2.5e11)
