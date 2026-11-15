"""Offsets curation: rows file, dissolved geometry file, fingerprints and failure modes."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pyarrow.parquet as pq
import pytest
import shapely
from geoframe.crs import expect_epsg
from shapely.geometry import MultiPolygon, Polygon

from accu_tracker.cli import build_parser, main
from accu_tracker.config import Paths
from accu_tracker.offsets import (
    GEOMETRY_COLUMNS,
    ROWS_COLUMNS,
    OffsetsCurated,
    curate_offsets,
    geometry_fingerprint,
)
from tests.fixture_root import lay_offsets_snapshots
from tests.offsets_service import fixture_pages

AS_OFS = ("2026-10-15", "2026-11-15")

Curated = dict[str, tuple[Paths, OffsetsCurated]]


@pytest.fixture(scope="module")
def curated(tmp_path_factory: pytest.TempPathFactory) -> Curated:
    root = tmp_path_factory.mktemp("offsets_curate")
    lay_offsets_snapshots(root)
    paths = Paths(root=root)
    return {as_of: (paths, curate_offsets(paths, as_of)) for as_of in AS_OFS}


def _features(as_of: str) -> list[dict[str, Any]]:
    return [feature for page in fixture_pages(as_of) for feature in page["features"]]


def _geometry(curated: Curated, as_of: str) -> gpd.GeoDataFrame:
    paths, _ = curated[as_of]
    return gpd.read_parquet(paths.offsets_geometry_parquet(as_of))


SQUARE = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]
OTHER = [(5.0, 5.0), (5.0, 6.0), (6.0, 6.0), (6.0, 5.0), (5.0, 5.0)]


def test_fingerprint_is_equal_under_a_rotated_ring_start() -> None:
    rotated = [SQUARE[2], SQUARE[3], SQUARE[0], SQUARE[1], SQUARE[2]]
    assert geometry_fingerprint(Polygon(SQUARE)) == geometry_fingerprint(Polygon(rotated))


def test_fingerprint_is_equal_under_a_reversed_ring_direction() -> None:
    assert geometry_fingerprint(Polygon(SQUARE)) == geometry_fingerprint(Polygon(SQUARE[::-1]))


def test_fingerprint_is_equal_under_reordered_multipolygon_parts() -> None:
    one = MultiPolygon([Polygon(SQUARE), Polygon(OTHER)])
    two = MultiPolygon([Polygon(OTHER), Polygon(SQUARE)])
    assert geometry_fingerprint(one) == geometry_fingerprint(two)


def test_fingerprint_differs_when_one_vertex_moves() -> None:
    moved = [(0.0005, 0.0), *SQUARE[1:4], (0.0005, 0.0)]
    assert geometry_fingerprint(Polygon(SQUARE)) != geometry_fingerprint(Polygon(moved))


def test_fingerprint_is_64_hex_characters() -> None:
    value = geometry_fingerprint(Polygon(SQUARE))
    assert len(value) == 64
    assert set(value) <= set("0123456789abcdef")


@pytest.mark.parametrize("as_of", AS_OFS)
def test_rows_file_holds_every_attribute_in_page_order(curated: Curated, as_of: str) -> None:
    paths, result = curated[as_of]
    table = pq.read_table(result.rows_path)
    frame = table.to_pandas()
    assert result.rows_path == paths.offsets_rows_parquet(as_of)
    assert len(frame) == 14
    assert tuple(frame.columns) == ROWS_COLUMNS
    assert "geometry" not in frame.columns
    assert str(table.schema.field("objectid").type) == "int64"
    assert str(table.schema.field("id").type) == "int64"
    assert str(table.schema.field("o_id").type) == "string"
    assert (frame["as_of"] == as_of).all()
    for index, feature in enumerate(_features(as_of)):
        for name, value in feature["attributes"].items():
            assert frame.loc[index, name] == value, (index, name)


def test_rows_file_keeps_quotes_blanks_and_differing_text(curated: Curated) -> None:
    _, result = curated["2026-10-15"]
    frame = pq.read_table(result.rows_path).to_pandas()
    o_type = frame["o_type"].iloc[0]
    assert o_type.startswith("'")
    assert o_type.endswith("'")
    assert not o_type.startswith("''")
    assert not o_type.endswith("''")
    assert (frame["p_version"] == " ").all()
    texts = frame.loc[frame["o_id"] == "900009", "p_rimpact"]
    assert len(texts) == 2
    assert texts.iloc[0] != texts.iloc[1]


@pytest.mark.parametrize("as_of", AS_OFS)
def test_geometry_file_has_one_row_per_offset(curated: Curated, as_of: str) -> None:
    _, result = curated[as_of]
    gdf = _geometry(curated, as_of)
    expected = {feature["attributes"]["o_id"].strip() for feature in _features(as_of)}
    assert len(expected) == 10
    assert list(gdf["offset_id"]) == sorted(expected, key=int)
    assert tuple(gdf.columns) == GEOMETRY_COLUMNS
    expect_epsg(gdf.crs, 7844)
    assert (gdf["area_crs"] == "EPSG:3577").all()
    assert (gdf["as_of"] == as_of).all()
    assert result.offsets == 10
    assert result.polygon_rows == 14


@pytest.mark.parametrize("as_of", AS_OFS)
def test_polygon_count_matches_rows_per_offset(curated: Curated, as_of: str) -> None:
    gdf = _geometry(curated, as_of)
    counts = Counter(feature["attributes"]["o_id"].strip() for feature in _features(as_of))
    assert dict(zip(gdf["offset_id"], gdf["polygon_count"], strict=True)) == dict(counts)
    assert counts["900001"] == 3
    assert counts["900003"] == 2
    assert int(gdf["polygon_count"].sum()) == 14


def test_repair_flags_only_the_bow_tie(curated: Curated) -> None:
    _, result = curated["2026-10-15"]
    gdf = _geometry(curated, "2026-10-15")
    assert gdf.geometry.is_valid.all()
    assert not gdf.geometry.is_empty.any()
    repaired = dict(zip(gdf["offset_id"], gdf["repaired_count"], strict=True))
    assert repaired["900008"] == 1
    assert sum(count for offset, count in repaired.items() if offset != "900008") == 0
    assert result.repaired == 1


@pytest.mark.parametrize("as_of", AS_OFS)
def test_computed_area_is_measured_in_epsg_3577(curated: Curated, as_of: str) -> None:
    gdf = _geometry(curated, as_of)
    expected = gdf.to_crs(3577).area / 10_000
    assert (gdf["computed_area_ha"] > 0).all()
    assert gdf["computed_area_ha"].to_numpy() == pytest.approx(expected.to_numpy(), rel=1e-6)


def test_fingerprints_across_snapshots(curated: Curated) -> None:
    first = _geometry(curated, "2026-10-15").set_index("offset_id")["geometry_fingerprint"]
    second = _geometry(curated, "2026-11-15").set_index("offset_id")["geometry_fingerprint"]
    assert first["900001"] == second["900001"]
    assert first["900005"] == second["900005"]
    assert first["900003"] != second["900003"]


def _fresh_copy(tmp_path: Path) -> tuple[Paths, Path]:
    source_root = tmp_path / "source"
    lay_offsets_snapshots(source_root, as_ofs=("2026-11-15",))
    root = tmp_path / "root"
    folder = root / "raw" / "offsets" / "2026-11-15"
    shutil.copytree(source_root / "raw" / "offsets" / "2026-11-15", folder)
    return Paths(root=root), folder


def test_wrong_spatial_reference_raises_and_writes_nothing(tmp_path: Path) -> None:
    paths, folder = _fresh_copy(tmp_path)
    page = folder / "page-0002.json"
    data = json.loads(page.read_text())
    data["spatialReference"] = {"wkid": 4326, "latestWkid": 4326}
    page.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="4326") as error:
        curate_offsets(paths, "2026-11-15")
    assert "page-0002.json" in str(error.value)
    assert not paths.offsets_curated.exists()


def test_missing_spatial_reference_raises(tmp_path: Path) -> None:
    paths, folder = _fresh_copy(tmp_path)
    page = folder / "page-0001.json"
    data = json.loads(page.read_text())
    del data["spatialReference"]
    page.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="spatialReference"):
        curate_offsets(paths, "2026-11-15")
    assert not paths.offsets_curated.exists()


def test_snapshot_count_mismatch_raises(tmp_path: Path) -> None:
    paths, folder = _fresh_copy(tmp_path)
    snapshot = folder / "snapshot.json"
    data = json.loads(snapshot.read_text())
    data["count"] = 15
    snapshot.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=r"15.*14|14.*15"):
        curate_offsets(paths, "2026-11-15")
    assert not paths.offsets_curated.exists()


def test_blank_o_id_raises_naming_the_objectid(tmp_path: Path) -> None:
    paths, folder = _fresh_copy(tmp_path)
    page = folder / "page-0001.json"
    data = json.loads(page.read_text())
    data["features"][2]["attributes"]["o_id"] = " "
    objectid = data["features"][2]["attributes"]["objectid"]
    page.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=str(objectid)):
        curate_offsets(paths, "2026-11-15")
    assert not paths.offsets_curated.exists()


def test_missing_as_of_folder_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="2026-01-01"):
        curate_offsets(Paths(root=tmp_path), "2026-01-01")


def test_rerun_overwrites_with_an_identical_geometry_frame(curated: Curated) -> None:
    paths, _ = curated["2026-10-15"]
    before = _geometry(curated, "2026-10-15")
    curate_offsets(paths, "2026-10-15")
    after = gpd.read_parquet(paths.offsets_geometry_parquet("2026-10-15"))
    pd.testing.assert_frame_equal(
        pd.DataFrame(before.drop(columns="geometry")),
        pd.DataFrame(after.drop(columns="geometry")),
    )
    assert shapely.to_wkb(before.geometry.to_numpy()).tolist() == (
        shapely.to_wkb(after.geometry.to_numpy()).tolist()
    )
    assert list(paths.offsets_curated.rglob("*.tmp")) == []


def test_summary_is_flat_prose(curated: Curated) -> None:
    paths, result = curated["2026-11-15"]
    summary = result.summary()
    assert summary.startswith("offsets 2026-11-15: 14 polygon rows, 10 offsets, 1 repaired")
    assert str(paths.offsets_rows_parquet("2026-11-15")) in summary
    assert "—" not in summary


def test_paths_helpers_return_the_documented_locations(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    assert paths.offsets_curated == tmp_path / "curated" / "offsets"
    assert paths.offsets_rows_parquet("2026-11-15") == (
        tmp_path / "curated" / "offsets" / "rows" / "2026-11-15.parquet"
    )
    assert paths.offsets_geometry_parquet("2026-11-15") == (
        tmp_path / "curated" / "offsets" / "geometry" / "2026-11-15.parquet"
    )


FINDINGS = Path(__file__).resolve().parents[1] / "docs" / "research" / "framework-findings.md"


def _curated_files(root: Path, as_of: str) -> list[Path]:
    return [
        root / "curated" / "offsets" / "rows" / f"{as_of}.parquet",
        root / "curated" / "offsets" / "geometry" / f"{as_of}.parquet",
    ]


def test_cli_curate_offsets_defaults_to_the_latest_snapshot(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lay_offsets_snapshots(tmp_path)
    assert main(["--data-root", str(tmp_path), "curate", "offsets"]) == 0
    assert all(path.is_file() for path in _curated_files(tmp_path, "2026-11-15"))
    assert not any(path.exists() for path in _curated_files(tmp_path, "2026-10-15"))
    assert "1 repaired" in capsys.readouterr().out


def test_cli_curate_offsets_as_of_picks_that_snapshot(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lay_offsets_snapshots(tmp_path)
    args = ["--data-root", str(tmp_path), "curate", "offsets", "--as-of", "2026-10-15"]
    assert main(args) == 0
    assert all(path.is_file() for path in _curated_files(tmp_path, "2026-10-15"))
    assert not any(path.exists() for path in _curated_files(tmp_path, "2026-11-15"))
    assert "1 repaired" in capsys.readouterr().out


def test_cli_curate_offsets_unknown_as_of_names_the_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lay_offsets_snapshots(tmp_path)
    args = ["--data-root", str(tmp_path), "curate", "offsets", "--as-of", "2026-12-31"]
    assert main(args) == 1
    assert str(Path("raw") / "offsets" / "2026-12-31") in capsys.readouterr().err
    assert not (tmp_path / "curated").exists()


def test_cli_curate_offsets_without_raw_offsets_names_the_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-root", str(tmp_path), "curate", "offsets"]) == 1
    assert str(Path("raw") / "offsets") in capsys.readouterr().err
    assert not (tmp_path / "curated").exists()


def test_cli_curate_offsets_wrong_spatial_reference_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, folder = _fresh_copy(tmp_path)
    page = folder / "page-0002.json"
    data = json.loads(page.read_text())
    data["spatialReference"] = {"wkid": 4326, "latestWkid": 4326}
    page.write_text(json.dumps(data))
    assert main(["--data-root", str(paths.root), "curate", "offsets"]) == 1
    assert "4326" in capsys.readouterr().err
    assert not paths.offsets_curated.exists()


def test_cli_parser_accepts_curate_offsets_as_of() -> None:
    args = build_parser().parse_args(["curate", "offsets", "--as-of", "2026-10-15"])
    assert (args.group, args.dataset, args.as_of) == ("curate", "offsets", "2026-10-15")
    assert build_parser().parse_args(["curate", "offsets"]).as_of is None


def test_findings_file_has_one_st_5a39_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-5a39 |")
    ]
    assert len(rows) == 1
    for term in ("Esri JSON", "expect_epsg", "set_precision"):
        assert term in rows[0]
