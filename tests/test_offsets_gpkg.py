"""Tests for ``accu-tracker offsets gpkg``: one local GeoPackage for a desktop GIS."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyogrio
import pytest
import yaml
from geoframe.crs import expect_epsg

from accu_tracker import sources
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.offsets import OFFSETS_SOURCE
from accu_tracker.offsets_gpkg import (
    MIN_OBSERVATIONS,
    SMALL_SITE_MIN_PIXELS,
    TREND_ALPHA,
    TREND_MIN_YEARS,
    OffsetsGpkg,
    write_offsets_gpkg,
)
from accu_tracker.sources import SourceRow

AS_OF = "2026-11-15"
LICENCE = "Custom test licence"
OFFSET_COLUMNS = [
    "offset_id",
    "project_number",
    "project_name",
    "proponent",
    "statutory_part",
    "offset_type",
    "condition_status",
    "decision_date",
    "stated_area_ha",
    "computed_area_ha",
    "polygon_count",
    "offset_bioregions",
    "slope_per_year",
    "trend_class",
    "n_years",
    "mean_before",
    "mean_after",
    "pixel_count",
    "is_small_site",
    "no_trend_reason",
    "as_of",
]
ABOUT_KEYS = [
    "source_name",
    "source_url",
    "licence",
    "redistribute_public",
    "source_crs",
    "area_crs",
    "area_units",
    "ndvi_window",
    "ndvi_years",
    "slope_method",
    "trend_test",
    "trend_class_rule",
    "trend_alpha",
    "trend_min_fitted_years",
    "min_clear_observations_per_year",
    "small_site_min_pixels",
    "as_of",
    "written_at",
]
NOW = datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC)


def write_sources(path: Path, value: str = "false") -> Path:
    row = SourceRow(
        OFFSETS_SOURCE,
        "https://example.invalid/offsets",
        LICENCE,
        "2026-11-15",
        "n/a",
        "EPSG:7844",
        value,
        "",
    )
    sources.upsert(path, row)
    return path


@pytest.fixture(scope="module")
def copy(offsets_warehouse: Paths, tmp_path_factory: pytest.TempPathFactory) -> Paths:
    target = tmp_path_factory.mktemp("gpkg") / "root"
    shutil.copytree(offsets_warehouse.root, target)
    return Paths(root=target)


@pytest.fixture(scope="module")
def sources_md(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_sources(tmp_path_factory.mktemp("sources") / "SOURCES.md")


@pytest.fixture(scope="module")
def gpkg(copy: Paths, sources_md: Path) -> Path:
    return write_offsets_gpkg(copy, sources_md, now=NOW).path


def query(copy: Paths, sql: str) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(copy.duckdb), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_cli_writes_default_and_custom_paths(
    copy: Paths, sources_md: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--data-root", str(copy.root), "offsets", "gpkg", "--sources", str(sources_md)]
    assert main(base) == 0
    default = copy.reports / "offsets" / f"offsets-{AS_OF}.gpkg"
    assert default.is_file()
    assert f"offsets gpkg {AS_OF}:" in capsys.readouterr().out
    custom = tmp_path / "x" / "custom.gpkg"
    assert main([*base, "--out", str(custom)]) == 0
    assert custom.is_file()


def test_gpkg_has_exactly_the_three_layers(gpkg: Path) -> None:
    layers = pyogrio.list_layers(gpkg)
    assert {name for name, _ in layers} == {"offsets", "offset_accu_overlap", "about"}
    kinds = {name: kind for name, kind in layers}
    assert kinds["about"] is None
    assert kinds["offset_accu_overlap"] is None


def test_offsets_layer_has_one_multipolygon_per_current_offset(copy: Paths, gpkg: Path) -> None:
    gdf = pyogrio.read_dataframe(gpkg, layer="offsets")
    expect_epsg(gdf.crs, 7844)
    expected = query(copy, "select count(*) from marts.dim_offset where is_current")[0][0]
    assert len(gdf) == expected
    assert list(gdf.columns) == [*OFFSET_COLUMNS, "geometry"]
    assert set(gdf.geometry.geom_type) == {"MultiPolygon"}


def test_offsets_layer_values_match_the_marts(copy: Paths, gpkg: Path) -> None:
    gdf = pyogrio.read_dataframe(gpkg, layer="offsets").set_index("offset_id")
    untested = gdf.loc["900003"]
    assert untested["trend_class"] == "not_tested"
    assert untested["no_trend_reason"] == "fund_only"
    slope, trend, area, polygons = query(
        copy,
        "select v.slope_per_year, v.trend_class, a.computed_area_ha, a.polygon_count "
        "from marts.fct_offset_vegetation_summary v "
        f"join marts.fct_offset_area a on a.offset_id = v.offset_id and a.as_of = '{AS_OF}' "
        "where v.offset_id = '900001'",
    )[0]
    row = gdf.loc["900001"]
    assert row["slope_per_year"] == pytest.approx(slope)
    assert row["trend_class"] == trend
    assert row["computed_area_ha"] == pytest.approx(area)
    assert row["polygon_count"] == polygons
    assert row["as_of"] == AS_OF


def test_overlap_table_mirrors_the_mart(copy: Paths, gpkg: Path) -> None:
    table = pyogrio.read_dataframe(gpkg, layer="offset_accu_overlap")
    count = query(copy, "select count(*) from marts.fct_offset_accu_overlap")[0][0]
    assert count >= 1
    assert len(table) == count
    columns = [
        row[0] for row in query(copy, "describe select * from marts.fct_offset_accu_overlap")
    ]
    assert list(table.columns) == columns


def test_about_table_keys_are_in_order(gpkg: Path) -> None:
    about = pyogrio.read_dataframe(gpkg, layer="about")
    assert list(about["key"]) == ABOUT_KEYS


@pytest.mark.parametrize("value", ["false", "true"])
def test_about_table_carries_source_row_and_method(copy: Paths, tmp_path: Path, value: str) -> None:
    sources_path = write_sources(tmp_path / "SOURCES.md", value)
    out = tmp_path / "about.gpkg"
    write_offsets_gpkg(copy, sources_path, out=out, now=NOW)
    frame = pyogrio.read_dataframe(out, layer="about")
    about = dict(zip(frame["key"], frame["value"], strict=True))
    assert about["redistribute_public"] == value
    assert about["licence"] == LICENCE
    assert about["source_url"] == "https://example.invalid/offsets"
    assert about["source_name"] == OFFSETS_SOURCE
    assert about["source_crs"] == "EPSG:7844"
    assert about["area_crs"] == "EPSG:3577"
    assert about["area_units"] == "hectares"
    assert about["ndvi_window"] == "1 August to 31 October"
    assert about["ndvi_years"] == "2017 to 2026"
    assert "Theil-Sen" in about["slope_method"]
    assert "Mann-Kendall" in about["trend_test"]
    assert "Mann-Kendall" in about["trend_class_rule"]
    assert "alpha 0.10" in about["trend_class_rule"]
    assert "4 fitted years" in about["trend_class_rule"]
    assert about["trend_alpha"] == "0.10"
    assert about["trend_min_fitted_years"] == "4"
    assert about["as_of"] == AS_OF
    assert about["written_at"] == NOW.isoformat(timespec="seconds")


def test_summary_states_counts_and_path(copy: Paths, sources_md: Path, tmp_path: Path) -> None:
    result = write_offsets_gpkg(copy, sources_md, out=tmp_path / "s.gpkg", now=NOW)
    assert isinstance(result, OffsetsGpkg)
    assert result.summary() == (
        f"offsets gpkg {AS_OF}: {result.offsets} offsets, {result.overlaps} overlap rows "
        f"-> {result.path}"
    )


def test_second_run_leaves_one_file_and_no_sidecars(
    copy: Paths, sources_md: Path, tmp_path: Path
) -> None:
    out = tmp_path / "once" / "offsets.gpkg"
    write_offsets_gpkg(copy, sources_md, out=out)
    write_offsets_gpkg(copy, sources_md, out=out)
    assert sorted(path.name for path in out.parent.iterdir()) == [out.name]


def test_out_under_export_folder_is_refused(
    copy: Paths, sources_md: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = copy.export_dir / "offsets.gpkg"
    base = ["--data-root", str(copy.root), "offsets", "gpkg", "--sources", str(sources_md)]
    assert main([*base, "--out", str(target)]) == 1
    assert "reports/export" in capsys.readouterr().err
    assert not target.exists()
    assert not copy.export_dir.exists() or not any(copy.export_dir.iterdir())


def test_sources_file_without_offsets_row_is_refused(
    copy: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "SOURCES.md"
    empty.write_text("", encoding="utf-8")
    base = ["--data-root", str(copy.root), "offsets", "gpkg", "--sources", str(empty)]
    assert main([*base, "--out", str(tmp_path / "o.gpkg")]) == 1
    assert OFFSETS_SOURCE in capsys.readouterr().err
    assert not (tmp_path / "o.gpkg").exists()


def test_geometry_from_a_different_snapshot_than_the_warehouse_is_refused(
    copy: Paths, sources_md: Path, tmp_path: Path
) -> None:
    root = tmp_path / "root"
    shutil.copytree(copy.root, root)
    other = Paths(root=root)
    folder = other.offsets_curated / "geometry"
    shutil.copy(folder / f"{AS_OF}.parquet", folder / "2026-12-01.parquet")
    with pytest.raises(ValueError, match="different snapshots"):
        write_offsets_gpkg(other, sources_md, out=tmp_path / "d.gpkg")


def test_missing_curated_geometry_points_to_curate_offsets(
    tmp_path: Path, sources_md: Path
) -> None:
    with pytest.raises(FileNotFoundError, match="curate offsets"):
        write_offsets_gpkg(Paths(root=tmp_path / "empty"), sources_md)


def test_method_constants_match_the_dbt_vars() -> None:
    project = yaml.safe_load(Path("dbt/dbt_project.yml").read_text(encoding="utf-8"))
    dbt_vars = project["vars"]
    assert dbt_vars["offset_trend_alpha"] == TREND_ALPHA
    assert dbt_vars["offset_trend_min_years"] == TREND_MIN_YEARS
    assert "offset_trend_threshold" not in dbt_vars
    assert dbt_vars["min_observations"] == MIN_OBSERVATIONS
    assert dbt_vars["offset_min_pixels"] == SMALL_SITE_MIN_PIXELS
