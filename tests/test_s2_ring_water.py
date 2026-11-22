"""Water-dominated offset rings: flagged from the local ring results and land fractions."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from accu_tracker.config import Paths
from accu_tracker.s2_trend import (
    LAND_FRACTION_THRESHOLD,
    RING_LAND_FRACTION_COLUMNS,
    WATER_FLAG_COLUMNS,
    WATER_NDVI_CUTOFF,
    WATER_YEAR_SHARE,
    water_dominated_rings,
    write_ring_land_fractions,
)


def _land(fractions: dict[str, float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "offset_id": list(fractions),
            "ring_area_ha": 100.0,
            "land_area_ha": [f * 100 for f in fractions.values()],
            "land_fraction": list(fractions.values()),
            "site_land_fraction": 1.0,
            "boundary_as_of": "2026-11-20",
            "source_crs": "EPSG:7844",
            "operation_crs": "EPSG:3577",
            "area_unit": "ha",
        },
        columns=list(RING_LAND_FRACTION_COLUMNS),
    )


def _rows(
    project_id: str,
    medians: list[float | None],
    *,
    status: str = "ok",
    extent: str = "offset_ring",
    first_year: int = 2018,
) -> list[dict[str, object]]:
    return [
        {
            "project_id": project_id,
            "year": first_year + i,
            "extent": extent,
            "status": status,
            "ndvi_median": m,
        }
        for i, m in enumerate(medians)
    ]


def _write(
    paths: Paths, fractions: dict[str, float] | None, rows: list[dict[str, object]] | None
) -> None:
    if fractions is not None:
        write_ring_land_fractions(paths, _land(fractions))
    if rows is not None:
        paths.curated.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_parquet(paths.offset_ring_vegetation_trend)


def test_negative_medians_flagged_positive_and_low_land_not(
    tmp_path: Path, no_network: None
) -> None:
    paths = Paths(root=tmp_path)
    rows = (
        _rows("1", [-0.2, -0.1, -0.3, 0.1])
        + _rows("2", [0.4, 0.5, 0.6, 0.5])
        + _rows("3", [-0.2, -0.1, -0.3, -0.4])
    )
    _write(paths, {"1": 0.95, "2": 0.95, "3": LAND_FRACTION_THRESHOLD - 0.01}, rows)
    assert water_dominated_rings(paths)["offset_id"].tolist() == ["1"]


def test_land_fraction_exactly_at_threshold_is_eligible(tmp_path: Path, no_network: None) -> None:
    paths = Paths(root=tmp_path)
    _write(paths, {"1": 0.9}, _rows("1", [-0.1, -0.2]))
    assert water_dominated_rings(paths)["offset_id"].tolist() == ["1"]


def test_share_boundary_and_strict_cutoff(tmp_path: Path, no_network: None) -> None:
    paths = Paths(root=tmp_path)
    rows = (
        _rows("1", [-0.1, -0.1, 0.2, 0.2])
        + _rows("2", [-0.1, 0.2, 0.2, 0.2])
        + _rows("3", [0.0, 0.0, 0.0, 0.0])
    )
    _write(paths, {"1": 1.0, "2": 1.0, "3": 1.0}, rows)
    assert water_dominated_rings(paths)["offset_id"].tolist() == ["1"]


def test_only_ok_ring_rows_with_a_median_count(tmp_path: Path, no_network: None) -> None:
    paths = Paths(root=tmp_path)
    rows = (
        _rows("1", [-0.1, -0.2, 0.3])
        + _rows("1", [-0.5] * 5, status="failed", first_year=2000)
        + _rows("1", [None, None], first_year=2010)
        + _rows("1", [-0.9] * 5, extent="offset_site", first_year=2030)
        + _rows("2", [-0.5] * 3, status="failed")
        + _rows("3", [-0.5] * 3)
        + _rows("4", [-0.5] * 3)
    )
    _write(paths, {"1": 1.0, "2": 1.0, "3": 1.0, "5": 1.0}, rows)
    out = water_dominated_rings(paths)
    assert out["offset_id"].tolist() == ["1", "3"]
    assert out.loc[0, "fitted_years"] == 3


def test_columns_order_dtypes_and_values(tmp_path: Path, no_network: None) -> None:
    paths = Paths(root=tmp_path)
    rows = _rows("20", [-0.2, -0.1, 0.3, 0.5]) + _rows("3", [-0.4, 0.2]) + _rows("9", [0.5, 0.5])
    _write(paths, {"20": 0.96, "3": 0.92, "9": 1.0}, rows)
    out = water_dominated_rings(paths)
    assert tuple(out.columns) == WATER_FLAG_COLUMNS
    assert out["offset_id"].tolist() == ["20", "3"]
    assert out.index.tolist() == [0, 1]
    assert out["offset_id"].map(type).eq(str).all()
    assert str(out["fitted_years"].dtype) == "int64"
    assert str(out["low_years"].dtype) == "int64"
    for column in ("land_fraction", "low_share", "median_ndvi"):
        assert str(out[column].dtype) == "float64"
    first = out.iloc[0]
    assert first["fitted_years"] == 4
    assert first["low_years"] == 2
    assert first["low_share"] == pytest.approx(0.5)
    assert first["median_ndvi"] == pytest.approx(0.1)
    assert first["land_fraction"] == pytest.approx(0.96)
    second = out.iloc[1]
    assert (second["fitted_years"], second["low_years"]) == (2, 1)
    assert second["median_ndvi"] == pytest.approx(-0.1)


def test_constants_and_keyword_overrides(tmp_path: Path, no_network: None) -> None:
    assert WATER_NDVI_CUTOFF == 0.0
    assert WATER_YEAR_SHARE == 0.5
    paths = Paths(root=tmp_path)
    _write(paths, {"1": 0.5, "2": 1.0}, _rows("1", [-0.1, -0.1]) + _rows("2", [0.1, 0.1, 0.3]))
    assert water_dominated_rings(paths)["offset_id"].tolist() == []
    assert water_dominated_rings(paths, threshold=0.5)["offset_id"].tolist() == ["1"]
    assert water_dominated_rings(paths, cutoff=0.2)["offset_id"].tolist() == ["2"]
    assert water_dominated_rings(paths, cutoff=0.2, share=0.9)["offset_id"].tolist() == []


def test_missing_files_raise(tmp_path: Path, no_network: None) -> None:
    paths = Paths(root=tmp_path)
    _write(paths, {"1": 1.0}, None)
    with pytest.raises(FileNotFoundError, match="ring"):
        water_dominated_rings(paths)
    other = Paths(root=tmp_path / "other")
    _write(other, None, _rows("1", [-0.1]))
    with pytest.raises(FileNotFoundError, match="ring-land-fraction"):
        water_dominated_rings(other)


def test_read_only(tmp_path: Path, no_network: None) -> None:
    paths = Paths(root=tmp_path)
    _write(paths, {"1": 1.0}, _rows("1", [-0.1, -0.2]))

    def stamp() -> tuple[object, ...]:
        files = (paths.offset_ring_vegetation_trend, paths.offset_ring_land_fraction)
        listing = sorted(
            (str(p.relative_to(tmp_path)), p.stat().st_size, p.stat().st_mtime_ns)
            for p in tmp_path.rglob("*")
        )
        return ([(f.read_bytes(), f.stat().st_mtime_ns) for f in files], listing)

    before = stamp()
    assert len(water_dominated_rings(paths)) == 1
    assert stamp() == before
