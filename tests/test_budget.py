import csv
from datetime import UTC, datetime
from pathlib import Path

import pytest
from geoframe import dea
from shapely.geometry import MultiPolygon, box
from shapely.geometry.base import BaseGeometry

from accu_tracker import budget, s2_trend
from accu_tracker.budget import MemoryBudget, plan_unit
from accu_tracker.load_units import LoadUnit


def test_pixels_for_one_hectare_at_ten_metres() -> None:
    assert budget.pixels_for(1.0) == 100
    assert budget.pixels_for(2.5, resolution_m=20) == 63


def test_window_and_estimate_bytes() -> None:
    assert budget.window(2020) == "2020-08-01/2020-10-31"
    assert budget.estimate_bytes(10_000, years=10, observations=25) == 12_500_000
    assert budget.format_bytes(12_500_000) == "11.9 MiB"
    assert budget.format_bytes(512) == "512.0 B"
    assert budget.format_bytes(3 * 1024**3) == "3.0 GiB"


def test_format_bytes_labels_match_binary_divisor() -> None:
    assert budget.format_bytes(2048) == "2.0 KiB"
    assert budget.format_bytes(5 * 1024**2) == "5.0 MiB"
    assert budget.format_bytes(866_058_240_000) == "806.6 GiB"


def test_count_observations_counts_distinct_days() -> None:
    stamps = [
        datetime(2021, 8, 1, 2, 0, tzinfo=UTC),
        datetime(2021, 8, 1, 2, 1, tzinfo=UTC),
        datetime(2021, 8, 6, 2, 0, tzinfo=UTC),
        None,
    ]
    assert budget.count_observations(stamps) == 2


def _unit(project_id: str, bbox: tuple[float, float, float, float]) -> LoadUnit:
    return LoadUnit(
        project_id=project_id,
        parcel_ids=(f"{project_id}:0000",),
        geometry=box(*bbox),
        bbox=bbox,
        crs_epsg=3577,
        units="metre",
    )


def test_defaults() -> None:
    assert budget.DEFAULT_CAP_GB == 1000
    assert budget.DEFAULT_BLOCK_PX == 512


def test_unit_inside_one_block_counts_one() -> None:
    assert budget.unit_blocks((100, 100, 900, 900)) == 1
    assert budget.unit_blocks((100, 100, 100, 100)) == 1  # zero area
    assert budget.unit_blocks((0, 0, 5120, 5120)) == 1  # max edge on a block boundary


def test_unit_crossing_a_block_edge_counts_two() -> None:
    assert budget.unit_blocks((5000, 100, 5200, 900)) == 2
    assert budget.unit_blocks((100, 5000, 900, 5200)) == 2
    assert budget.unit_blocks((-100, 100, 100, 900)) == 2  # negative coordinates


def test_unit_crossing_a_corner_counts_four() -> None:
    assert budget.unit_blocks((5000, 5000, 5200, 5200)) == 4


def test_block_size_is_configurable() -> None:
    bbox = (100, 100, 3000, 900)
    assert budget.unit_blocks(bbox, block_px=512) == 1
    assert budget.unit_blocks(bbox, block_px=256) == 2  # 2560 m edge, crosses x = 2560


def test_unit_blocks_rejects_a_block_below_one_pixel() -> None:
    with pytest.raises(ValueError):
        budget.unit_blocks((0, 0, 1, 1), block_px=0)


def test_project_total_is_the_sum_of_its_units() -> None:
    units = [
        _unit("A", (100, 100, 900, 900)),
        _unit("A", (5000, 100, 5200, 900)),
        _unit("B", (5000, 5000, 5200, 5200)),
    ]
    assert budget.project_blocks(units) == {"A": 3, "B": 4}
    result = budget.estimate(units, years=range(2017, 2027), observations=25)
    assert result.project_count == 2
    assert result.unit_count == 3
    assert result.blocks == 7
    assert result.total_bytes == 7 * 512**2 * 10 * 25 * budget.BYTES_PER_PIXEL_OBS


def test_estimate_flags_the_cap() -> None:
    small = [_unit("A", (100, 100, 900, 900)), _unit("B", (100, 100, 900, 900))]
    within = budget.estimate(small, years=range(2017, 2027), observations=25, cap_gb=1.0)
    assert within.pixels == 2 * 512**2
    assert within.over_cap is False
    assert "projects: 2" in within.summary()
    assert "within cap" in within.summary()
    # 1000 x 1000 blocks: 5.12e6 m square, about 1.3e12 pixels, far over 10 GB.
    large = [_unit("A", (0, 0, 5_120_000, 5_120_000))]
    over = budget.estimate(large, years=range(2017, 2027), observations=25, cap_gb=10.0)
    assert over.blocks == 1_000_000
    assert over.over_cap is True
    assert "OVER CAP" in over.summary()


def test_brief_is_one_line_with_the_cap_verdict() -> None:
    within = budget.Estimate(
        project_count=3,
        unit_count=4,
        blocks=12,
        block_px=512,
        years=10,
        observations_per_window=25,
        total_bytes=4 * 1024**3,
        cap_bytes=10 * 1024**3,
    )
    assert within.brief("offset_site") == (
        f"offset_site: projects 3, load units 4, blocks 12, "
        f"estimated download {budget.format_gib(4 * 1024**3)} (cap 10.0 GiB, within cap)"
    )
    over = budget.Estimate(
        project_count=5,
        unit_count=6,
        blocks=1234,
        block_px=512,
        years=10,
        observations_per_window=25,
        total_bytes=12 * 1024**3,
        cap_bytes=10 * 1024**3,
    )
    assert over.brief("offset_ring") == (
        f"offset_ring: projects 5, load units 6, blocks 1,234, "
        f"estimated download {budget.format_gib(12 * 1024**3)} (cap 10.0 GiB, OVER CAP)"
    )


def test_summary_states_block_size_cap_and_approximation() -> None:
    result = budget.estimate([_unit("A", (0, 0, 10, 10))], project_count=1)
    text = result.summary()
    assert "block size: 512 px (5120 m)" in text
    assert "cap 1000.0 GiB" in text
    note = text.lower()
    assert "approximate" in note
    assert "UTM" in text
    assert "EPSG:3577" in text


def _extent_project(extent: str, geometry: BaseGeometry) -> s2_trend.Project:
    return s2_trend.Project(
        project_id="P1",
        method_family=None,
        registration_year=2018,
        area_ha=100.0,
        geometry=geometry,
        geometry_crs=7844,
        extent=extent,
    )


def test_blocks_and_units_follow_the_extent_geometry() -> None:
    # Three parcels about 10 km apart (far beyond the 100 m load unit buffer) in WA, in
    # EPSG:7844 degrees; the CEA extent is a small sub-polygon of the first.
    parcels = MultiPolygon(
        [
            box(116.00, -32.00, 116.01, -31.99),
            box(116.10, -32.00, 116.11, -31.99),
            box(116.20, -32.00, 116.21, -31.99),
        ]
    )
    cea = box(116.002, -31.998, 116.004, -31.996)
    parcel_project = _extent_project(s2_trend.EXTENT_PROJECT_AREA, parcels)
    cea_project = _extent_project(s2_trend.EXTENT_CEA, cea)

    parcel_units = s2_trend.project_load_units(parcel_project)
    cea_units = s2_trend.project_load_units(cea_project)
    assert len(parcel_units) == 3
    assert len(cea_units) == 1

    parcel_blocks = budget.project_blocks(parcel_units)["P1"]
    cea_blocks = budget.project_blocks(cea_units)["P1"]
    assert cea_blocks < parcel_blocks

    parcel_estimate = budget.estimate(parcel_units, project_count=1)
    cea_estimate = budget.estimate(cea_units, project_count=1)
    assert (parcel_estimate.unit_count, parcel_estimate.blocks) == (3, parcel_blocks)
    assert (cea_estimate.unit_count, cea_estimate.blocks) == (1, cea_blocks)
    assert cea_estimate.total_bytes < parcel_estimate.total_bytes


def test_project_bytes_follows_the_block_formula() -> None:
    units = [
        _unit("A", (100, 100, 900, 900)),  # 1 block
        _unit("A", (5000, 100, 5200, 900)),  # 2 blocks
        _unit("B", (5000, 5000, 5200, 5200)),  # 4 blocks
    ]
    per_block = 512**2 * 3 * 25 * 5
    assert budget.project_bytes(units, years=3, observations=25) == {
        "A": 3 * per_block,
        "B": 4 * per_block,
    }
    blocks_256 = budget.project_blocks(units, 256)
    per_block_256 = 256**2 * 3 * 25 * 5
    assert budget.project_bytes(units, block_px=256, years=3, observations=25) == {
        project: count * per_block_256 for project, count in blocks_256.items()
    }
    total = sum(budget.project_bytes(units, years=3, observations=25).values())
    assert total == budget.estimate(units, years=range(3), observations=25).total_bytes


def test_measured_bytes_ratio_and_line() -> None:
    row = budget.MeasuredBytes("A", 2, 1000, 500)
    assert row.ratio == 0.5
    assert row.line() == "A: 2 years, estimated 1000.0 B, measured 500.0 B, ratio 0.500"
    empty = budget.MeasuredBytes("B", 1, 0, 10)
    assert empty.ratio is None
    assert empty.line().endswith("ratio n/a")


def test_measured_total_line_sums_the_projects() -> None:
    rows = [budget.MeasuredBytes("A", 2, 1000, 500), budget.MeasuredBytes("B", 1, 3000, 1500)]
    assert budget.measured_total_line(rows) == (
        f"total: 2 projects, estimated {budget.format_bytes(4000)}, "
        f"measured {budget.format_bytes(2000)}, ratio 0.500"
    )
    assert budget.measured_total_line([]) == (
        "total: 0 projects, estimated 0.0 B, measured 0.0 B, ratio n/a"
    )


def test_block_size_line_flags_a_mismatch_on_one_line() -> None:
    mismatch = budget.block_size_line(512, (1024, 1024))
    assert "\n" not in mismatch
    for part in ("configured 512 px", "1024x1024", "MISMATCH", "--block-size 1024"):
        assert part in mismatch
    match = budget.block_size_line(512, (512, 512))
    assert match.endswith("match")
    assert "MISMATCH" not in match
    assert "not read (no search returned items)" in budget.block_size_line(
        512, None, "no search returned items"
    )


def test_write_measured_csv_writes_one_row_per_project(tmp_path: Path) -> None:
    path = tmp_path / "reports" / "nested" / "b.csv"
    rows = [budget.MeasuredBytes("A", 2, 1000, 500), budget.MeasuredBytes("B", 1, 0, 10)]
    budget.write_measured_csv(rows, path)
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(budget.MEASURED_COLUMNS)
        written = list(reader)
    assert [r["project_id"] for r in written] == ["A", "B"]
    assert [int(r["years"]) for r in written] == [2, 1]
    assert [int(r["estimated_bytes"]) for r in written] == [1000, 0]
    assert [int(r["measured_bytes"]) for r in written] == [500, 10]
    assert float(written[0]["ratio"]) == pytest.approx(0.5)
    assert written[1]["ratio"] == ""
    budget.write_measured_csv(rows[:1], path)
    with path.open(newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 1


# --- memory model for chunking ---


def _sq_m(side_m: float) -> tuple[float, float, float, float]:
    return (0.0, 0.0, side_m, side_m)


def _sq_px(pixels: float) -> tuple[float, float, float, float]:
    return _sq_m(round(pixels**0.5) * 10.0)


def _grid(bbox: tuple[float, float, float, float], observations: int, block_px: int = 512):
    est = dea.estimate_bytes(
        {"unit": bbox},
        windows=1,
        observations_per_window=observations,
        bytes_per_pixel_observation=budget.BYTES_PER_PIXEL_OBS,
        memory_bytes_per_pixel_observation=23,
        block_px=block_px,
        resolution_m=10.0,
    )
    return est.features[0]


def test_constants() -> None:
    assert budget.MEMORY_BYTES_PER_PIXEL_OBS == 23
    assert budget.BASE_MEMORY_BYTES == 1024**3
    assert budget.RESULT_BYTES_PER_PIXEL == 5
    assert budget.DEFAULT_MEMORY_GB == 4.0
    assert budget.DEFAULT_MEMORY == MemoryBudget()
    assert MemoryBudget().limit_bytes == 4 * 1024**3
    assert MemoryBudget.from_gb(2.0, block_px=256) == MemoryBudget(
        limit_bytes=2 * 1024**3, block_px=256
    )


def test_small_unit_fits_unchunked() -> None:
    bbox = _sq_m(10_000.0)
    plan = plan_unit(bbox, observations=25, threads=8)
    feature = _grid(bbox, 25)
    assert plan.pixels == feature.grid_pixels == 1_000_000
    assert plan.chunked is False and plan.refused is False and plan.fits
    assert plan.chunk_edge_px is None and plan.workers is None and plan.extra_read_factor is None
    assert plan.peak_bytes == plan.unchunked_peak_bytes
    assert plan.peak_bytes == budget.BASE_MEMORY_BYTES + 1_000_000 * 25 * 23
    assert plan.peak_bytes == budget.BASE_MEMORY_BYTES + feature.grid_bytes
    assert plan.observations == 25 and plan.limit_bytes == budget.DEFAULT_MEMORY.limit_bytes


def test_limit_equal_to_peak_fits_one_byte_less_chunks() -> None:
    bbox = _sq_m(1_600.0)  # 160 x 160 px
    peak = 160 * 160 * 2 * 23
    fits = plan_unit(
        bbox, observations=2, threads=1, memory=MemoryBudget(peak, base_bytes=0, block_px=16)
    )
    assert fits.chunked is False and fits.peak_bytes == peak
    over = plan_unit(
        bbox, observations=2, threads=1, memory=MemoryBudget(peak - 1, base_bytes=0, block_px=16)
    )
    assert over.chunked is True or over.refused is True
    assert over.unchunked_peak_bytes == peak
    assert not over.fits


def test_over_budget_edge_is_largest_block_multiple_that_fits() -> None:
    bbox = _sq_px(139_500_000)
    plan = plan_unit(bbox, observations=25, threads=1)
    assert plan.chunked and not plan.refused and plan.fits is False
    assert plan.chunk_edge_px is not None and plan.workers == 1
    block = plan.block_px
    assert plan.chunk_edge_px % block == 0
    assert plan.chunk_edge_px >= block
    assert plan.peak_bytes <= plan.limit_bytes
    cost = 25 * budget.MEMORY_BYTES_PER_PIXEL_OBS
    bigger = (
        budget.BASE_MEMORY_BYTES
        + budget.RESULT_BYTES_PER_PIXEL * plan.pixels
        + (plan.chunk_edge_px + block) ** 2 * cost
    )
    assert bigger > plan.limit_bytes
    assert plan.unchunked_peak_bytes > plan.limit_bytes


def test_more_threads_do_not_grow_the_edge() -> None:
    bbox = _sq_px(20_000_000)
    one = plan_unit(bbox, observations=20, threads=1)
    eight = plan_unit(bbox, observations=20, threads=8)
    assert one.chunk_edge_px is not None and eight.chunk_edge_px is not None
    assert eight.chunk_edge_px <= one.chunk_edge_px
    assert eight.chunk_edge_px >= eight.block_px
    assert eight.workers == 8
    assert eight.peak_bytes <= eight.limit_bytes


def test_workers_drop_before_edge_goes_below_block() -> None:
    # 160 x 160 px unit, 2 observations, block 16: one chunk is 16*16*2*23 = 11,776 B.
    bbox = _sq_m(1_600.0)
    results = 160 * 160 * budget.RESULT_BYTES_PER_PIXEL
    chunk = 16 * 16 * 2 * 23
    memory = MemoryBudget(limit_bytes=results + 3 * chunk + 10, base_bytes=0, block_px=16)
    plan = plan_unit(bbox, observations=2, threads=8, memory=memory)
    assert plan.chunked and not plan.refused
    assert plan.workers == 3
    assert plan.chunk_edge_px == 16
    assert plan.peak_bytes == results + 3 * chunk
    assert plan.peak_bytes <= memory.limit_bytes


def test_refused_when_one_block_cannot_fit() -> None:
    plan = plan_unit(_sq_m(10_000.0), observations=100_000, threads=8)
    assert plan.refused and not plan.chunked and not plan.fits
    assert plan.chunk_edge_px is None and plan.workers is None
    assert plan.extra_read_factor is None
    assert "cannot fit" in plan.describe()

    low = plan_unit(
        _sq_m(10_000.0),
        observations=25,
        threads=1,
        memory=MemoryBudget(limit_bytes=budget.BASE_MEMORY_BYTES // 2),
    )
    assert low.refused and low.chunk_edge_px is None
    assert low.peak_bytes == (
        budget.BASE_MEMORY_BYTES
        + budget.RESULT_BYTES_PER_PIXEL * low.pixels
        + low.block_px**2 * 25 * 23
    )


def test_extra_read_factor() -> None:
    assert budget.extra_read_factor(1024, 512) == 2.25
    assert budget.extra_read_factor(512, 512) == 4.0
    assert budget.extra_read_factor(128, 512) == 25.0
    plan = plan_unit(_sq_px(139_500_000), observations=25, threads=1)
    assert plan.chunk_edge_px is not None
    assert plan.extra_read_factor == budget.extra_read_factor(plan.chunk_edge_px, plan.block_px)


def test_story_figures_at_default_budget() -> None:
    huge = plan_unit(_sq_px(139_500_000), observations=25, threads=8)
    assert huge.chunked
    mid = plan_unit(_sq_m(20_860.0), observations=37, threads=8)
    assert 4_300_000 < mid.pixels < 4_400_000
    assert mid.chunked and mid.chunk_edge_px == 512 and mid.workers == 8
    assert plan_unit(_sq_px(1_000_000), observations=21, threads=8).fits
    assert plan_unit(_sq_px(1_600_000), observations=25, threads=8).fits


def test_describe_labels_estimates() -> None:
    chunked = plan_unit(_sq_m(20_860.0), observations=37, threads=8).describe()
    assert "chunked at 512 px with 8 workers" in chunked
    assert chunked.count("(estimate)") >= 2
    assert "4.0 GiB budget" in chunked
    assert "arithmetic, not measured" in chunked
    fits = plan_unit(_sq_m(10_000.0), observations=25, threads=8).describe()
    assert "estimate" in fits and "fits" in fits


def test_format_gib() -> None:
    assert budget.format_gib(4 * 1024**3) == "4.0 GiB"
    assert budget.format_gib(1024**3 // 2) == "0.5 GiB"


def test_memory_summary_lines() -> None:
    plans = [
        ("small", plan_unit(_sq_m(10_000.0), observations=25, threads=8)),
        ("big", plan_unit(_sq_px(139_500_000), observations=25, threads=8)),
        ("mid", plan_unit(_sq_m(20_860.0), observations=37, threads=8)),
        ("refused", plan_unit(_sq_m(10_000.0), observations=100_000, threads=8)),
    ]
    lines = budget.memory_summary_lines(
        plans, budget.DEFAULT_MEMORY, observations_note="the configured --observations 25"
    )
    text = "\n".join(lines)
    assert "big" in text
    assert "estimate" in text
    assert "the configured --observations 25" in text
    assert "load units: 4, fit unchunked: 1, chunked: 2, refused by s2 run: 1" in text
    assert "smallest chunk edge" in text and "largest extra-read factor" in text
    assert "4.0 GiB" in text


def test_memory_summary_lines_without_chunked_units() -> None:
    plans = [("a", plan_unit(_sq_m(10_000.0), observations=25, threads=8))]
    text = "\n".join(
        budget.memory_summary_lines(plans, budget.DEFAULT_MEMORY, observations_note="note")
    )
    assert "load units: 1, fit unchunked: 1, chunked: 0, refused by s2 run: 0" in text
    assert "smallest chunk edge" not in text


def test_validation_errors() -> None:
    with pytest.raises(ValueError):
        plan_unit(_sq_m(10_000.0), observations=25, threads=0)
    with pytest.raises(ValueError):
        plan_unit(_sq_m(10_000.0), observations=0, threads=1)
    with pytest.raises(ValueError):
        MemoryBudget(limit_bytes=0)
    with pytest.raises(ValueError):
        MemoryBudget(base_bytes=-1)
    with pytest.raises(ValueError):
        MemoryBudget(block_px=0)
