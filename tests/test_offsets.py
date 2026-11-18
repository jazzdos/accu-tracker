"""WA Offsets Register ingest: request shape, append-only paged snapshots and the estimate."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from accu_tracker import offsets
from accu_tracker.config import Paths
from accu_tracker.ingest import existing_checksums
from accu_tracker.offsets import (
    EXPECTED_FIELDS,
    OFFSETS_CRS,
    OFFSETS_LAYER_URL,
    OFFSETS_QUERY_URL,
    OFFSETS_SOURCE,
    estimate_offsets,
    ingest_offsets,
)
from accu_tracker.sources import read_rows
from tests.offsets_service import (
    FIXTURES_OFFSETS,
    FakeService,
    compact,
    fixture_page_bytes,
    fixture_pages,
)

REPO_SOURCES = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"
TODAY = "2026-11-16"
FIRST = "2026-10-15"
SECOND = "2026-11-15"


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    return Paths(root=tmp_path / "data")


@pytest.fixture
def sources_md(tmp_path: Path) -> Path:
    return tmp_path / "SOURCES.md"


def run(
    paths: Paths,
    sources_md: Path,
    service: FakeService,
    *,
    page_size: int = 8,
    as_of: str | None = None,
    today: str = TODAY,
) -> offsets.OffsetsResult:
    return ingest_offsets(
        paths, sources_md=sources_md, fetch=service, page_size=page_size, as_of=as_of, today=today
    )


def manifest_lines(paths: Paths) -> list[dict[str, Any]]:
    if not paths.fetch_manifest.exists():
        return []
    return [json.loads(line) for line in paths.fetch_manifest.read_text().splitlines()]


def assert_nothing_written(paths: Paths) -> None:
    assert not paths.offsets_dir.exists() or not any(paths.offsets_dir.iterdir())
    assert not paths.fetch_manifest.exists()


def folder_bytes(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


# --- constants and fixture alignment ----------------------------------------------------


def test_expected_fields_match_the_fixture_in_order() -> None:
    assert len(EXPECTED_FIELDS) == 30
    assert EXPECTED_FIELDS == tuple(f["name"] for f in fixture_pages()[0]["fields"])


def test_query_urls() -> None:
    assert OFFSETS_QUERY_URL == OFFSETS_LAYER_URL + "/query"
    assert offsets.OFFSETS_EPSG == 7844
    assert OFFSETS_CRS == "EPSG:7844"
    assert offsets.MAX_PAGE_SIZE == 10000


# --- request URLs -----------------------------------------------------------------------


def test_count_url_and_page_url_text() -> None:
    assert offsets.count_url() == (OFFSETS_QUERY_URL + "?where=1%3D1&returnCountOnly=true&f=json")
    assert offsets.page_url(16, 8) == (
        OFFSETS_QUERY_URL
        + "?where=1%3D1&outFields=%2A&outSR=7844&f=json&orderByFields=objectid"
        + "&resultOffset=16&resultRecordCount=8"
    )


def test_requests_count_then_pages_that_advance_by_the_page_size(
    paths: Paths, sources_md: Path
) -> None:
    service = FakeService.from_fixture()
    run(paths, sources_md, service)
    assert len(service.calls) == 3
    assert all(call.startswith(OFFSETS_QUERY_URL + "?") for call in service.calls)
    count_params, *page_params = service.params()
    assert count_params == {"where": "1=1", "returnCountOnly": "true", "f": "json"}
    assert [p["resultOffset"] for p in page_params] == ["0", "8"]
    for params in page_params:
        assert params["f"] == "json"
        assert params["outSR"] == "7844"
        assert params["outFields"] == "*"
        assert params["orderByFields"] == "objectid"
        assert params["resultRecordCount"] == "8"
        assert params["where"] == "1=1"


def test_last_page_with_exceeded_transfer_limit_false_ends_cleanly(
    paths: Paths, sources_md: Path
) -> None:
    pages = fixture_pages()
    pages[1]["exceededTransferLimit"] = False
    service = FakeService.from_pages(pages, count=14, page_size=8)
    result = run(paths, sources_md, service)
    assert len(service.calls) == 3
    assert result.pages == 2
    assert result.count == 14


def test_total_a_multiple_of_the_page_size_may_end_on_an_empty_page(
    paths: Paths, sources_md: Path
) -> None:
    pages = fixture_pages()
    features = pages[0]["features"] + pages[1]["features"]
    envelope = {k: v for k, v in pages[0].items() if k not in ("features", "exceededTransferLimit")}
    first = {**envelope, "features": features[:7], "exceededTransferLimit": True}
    second = {**envelope, "features": features[7:], "exceededTransferLimit": True}
    empty = {**envelope, "features": []}
    service = FakeService.from_pages([first, second, empty], count=14, page_size=7)
    result = run(paths, sources_md, service, page_size=7)
    assert len(service.calls) == 4
    assert result.pages == 3
    assert result.snapshot.created
    assert sorted(p.name for p in offsets.page_files(result.snapshot.path)) == [
        "page-0001.json",
        "page-0002.json",
        "page-0003.json",
    ]


def test_runaway_paging_is_stopped(paths: Paths, sources_md: Path) -> None:
    pages = fixture_pages()
    again = copy.deepcopy(pages[0])
    service = FakeService.from_pages([pages[0], again, again, again, again], count=14, page_size=8)
    with pytest.raises(ValueError, match=r"count 14.*features"):
        run(paths, sources_md, service)
    assert len(service.calls) == 4  # count plus ceil(14/8)+1 pages
    assert_nothing_written(paths)


def test_other_page_sizes_work_with_the_sliced_service(paths: Paths, sources_md: Path) -> None:
    service = FakeService.sliced()
    result = run(paths, sources_md, service, page_size=5)
    assert result.pages == 3
    assert result.count == 14
    assert result.page_size == 5
    assert [p["resultOffset"] for p in service.params()[1:]] == ["0", "5", "10"]


# --- snapshot written -------------------------------------------------------------------


def test_snapshot_pages_are_the_fixture_bytes(paths: Paths, sources_md: Path) -> None:
    result = run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    folder = paths.offsets_dir / FIRST
    assert result.snapshot.path == folder
    assert result.snapshot.dataset == "offsets"
    assert result.snapshot.created is True
    assert (result.count, result.pages, result.page_size) == (14, 2, 8)
    assert sorted(p.name for p in folder.iterdir()) == [
        "page-0001.json",
        "page-0002.json",
        "snapshot.json",
    ]
    for name in ("page-0001.json", "page-0002.json"):
        assert (folder / name).read_bytes() == (FIXTURES_OFFSETS / FIRST / name).read_bytes()


def test_snapshot_json_and_checksum(paths: Paths, sources_md: Path) -> None:
    result = run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    folder = paths.offsets_dir / FIRST
    page_bytes = fixture_page_bytes(FIRST)
    expected = hashlib.sha256(b"".join(page_bytes)).hexdigest()
    assert result.snapshot.checksum == expected
    assert offsets.snapshot_checksum(page_bytes) == expected
    text = (folder / "snapshot.json").read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"
    record = json.loads(text)
    assert record["as_of"] == FIRST
    assert record["checksum"] == expected
    assert record["count"] == 14
    assert record["page_size"] == 8
    assert record["fetched_on"] == TODAY
    assert record["query_url"] == OFFSETS_QUERY_URL
    assert record["pages"] == [
        {"file": "page-0001.json", "sha256": hashlib.sha256(page_bytes[0]).hexdigest()},
        {"file": "page-0002.json", "sha256": hashlib.sha256(page_bytes[1]).hexdigest()},
    ]
    assert record["parameters"] == {
        "where": "1=1",
        "outFields": "*",
        "outSR": "7844",
        "f": "json",
        "orderByFields": "objectid",
    }


def test_manifest_line_and_default_as_of(paths: Paths, sources_md: Path) -> None:
    result = run(paths, sources_md, FakeService.from_fixture())
    assert result.snapshot.as_of == TODAY
    assert (paths.offsets_dir / TODAY).is_dir()
    assert manifest_lines(paths) == [
        {
            "dataset": "offsets",
            "as_of": TODAY,
            "fetched_on": TODAY,
            "url": OFFSETS_QUERY_URL,
            "checksum": result.snapshot.checksum,
            "path": f"raw/offsets/{TODAY}",
            "created": True,
        }
    ]


def test_explicit_as_of_names_the_folder(paths: Paths, sources_md: Path) -> None:
    result = run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    assert result.snapshot.as_of == FIRST
    assert [as_of for as_of, _ in paths.offsets_snapshots()] == [FIRST]
    assert manifest_lines(paths)[0]["as_of"] == FIRST


def test_fetch_none_is_refused(paths: Paths, sources_md: Path) -> None:
    with pytest.raises(ValueError, match="--yes"):
        ingest_offsets(paths, sources_md=sources_md, fetch=None, today=TODAY)
    assert_nothing_written(paths)


@pytest.mark.parametrize("size", [0, 10001, -1])
def test_bad_page_size_fails_before_any_request(paths: Paths, sources_md: Path, size: int) -> None:
    service = FakeService.from_fixture()
    with pytest.raises(ValueError, match=str(size)):
        run(paths, sources_md, service, page_size=size)
    assert service.calls == []
    assert_nothing_written(paths)


@pytest.mark.parametrize("as_of", ["not-a-date", "2026-13-40", "2026-1-5"])
def test_bad_as_of_fails_before_any_request(paths: Paths, sources_md: Path, as_of: str) -> None:
    service = FakeService.from_fixture()
    with pytest.raises(ValueError, match="as-of"):
        run(paths, sources_md, service, as_of=as_of)
    assert service.calls == []
    assert_nothing_written(paths)


# --- failures write nothing -------------------------------------------------------------


def test_count_larger_than_the_features_is_an_error(paths: Paths, sources_md: Path) -> None:
    service = FakeService.from_pages(fixture_pages(), count=20, page_size=8)
    with pytest.raises(ValueError, match=r"count 20 but pages hold 14 features"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_count_smaller_than_the_features_is_an_error(paths: Paths, sources_md: Path) -> None:
    service = FakeService.from_pages(fixture_pages(), count=10, page_size=8)
    with pytest.raises(ValueError, match=r"count 10 but pages hold 14 features"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_repeated_objectid_across_pages_is_an_error(paths: Paths, sources_md: Path) -> None:
    pages = fixture_pages()
    pages[1]["features"][0]["attributes"]["objectid"] = 1
    service = FakeService.from_pages(pages, count=14, page_size=8)
    with pytest.raises(ValueError, match=r"objectid.*\b1\b"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_count_zero_is_an_error(paths: Paths, sources_md: Path) -> None:
    service = FakeService.from_pages([], count=0, page_size=8)
    with pytest.raises(ValueError, match="count is 0"):
        run(paths, sources_md, service)
    assert len(service.calls) == 1
    assert_nothing_written(paths)


@pytest.mark.parametrize(
    "body", [b'{"count": "14"}', b'{"total": 14}', b"[14]", b'{"count": true}']
)
def test_count_body_must_be_an_integer_count(paths: Paths, sources_md: Path, body: bytes) -> None:
    service = FakeService.from_fixture().with_raw(0, body)
    with pytest.raises(ValueError, match="count"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


@pytest.mark.parametrize(
    "spatial_reference", [{"wkid": 4326}, {"wkid": 4326, "latestWkid": 4326}, {}, None]
)
def test_wrong_spatial_reference_is_an_error(
    paths: Paths, sources_md: Path, spatial_reference: Any
) -> None:
    pages = fixture_pages()
    pages[0]["spatialReference"] = spatial_reference
    service = FakeService.from_pages(pages, count=14, page_size=8)
    with pytest.raises(ValueError, match="spatialReference") as caught:
        run(paths, sources_md, service)
    assert json.dumps(spatial_reference) in str(caught.value)
    assert "page 1" in str(caught.value)
    assert_nothing_written(paths)


def test_latest_wkid_alone_is_enough(paths: Paths, sources_md: Path) -> None:
    pages = fixture_pages()
    pages[0]["spatialReference"] = {"wkid": 4326, "latestWkid": 7844}
    result = run(paths, sources_md, FakeService.from_pages(pages, count=14, page_size=8))
    assert result.snapshot.created


def test_error_body_on_a_page_names_the_page_and_message(paths: Paths, sources_md: Path) -> None:
    body = compact(
        {"error": {"code": 400, "message": "Unable to complete operation.", "details": []}}
    )
    service = FakeService.from_fixture().with_raw(2, body)
    with pytest.raises(ValueError, match=r"page 2.*Unable to complete operation") as caught:
        run(paths, sources_md, service)
    assert "Unable to complete operation." in str(caught.value)
    assert_nothing_written(paths)


def test_error_body_on_the_count_request_names_the_message(paths: Paths, sources_md: Path) -> None:
    body = compact({"error": {"code": 500, "message": "Service busy.", "details": ["x"]}})
    service = FakeService.from_fixture().with_raw(0, body)
    with pytest.raises(ValueError, match="Service busy."):
        run(paths, sources_md, service)
    assert len(service.calls) == 1
    assert_nothing_written(paths)


@pytest.mark.parametrize("page_index", [0, 1])
@pytest.mark.parametrize("missing", ["objectid", "p_id", "o_area", "o_del_agent"])
def test_page_without_an_expected_field_is_an_error(
    paths: Paths, sources_md: Path, missing: str, page_index: int
) -> None:
    pages = fixture_pages()
    pages[page_index]["fields"] = [f for f in pages[page_index]["fields"] if f["name"] != missing]
    service = FakeService.from_pages(pages, count=14, page_size=8)
    with pytest.raises(ValueError, match=r"missing fields.*" + missing):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_extra_fields_are_accepted(paths: Paths, sources_md: Path) -> None:
    pages = fixture_pages()
    pages[0]["fields"].append({"name": "extra", "type": "esriFieldTypeString"})
    result = run(paths, sources_md, FakeService.from_pages(pages, count=14, page_size=8))
    assert result.snapshot.created


def test_features_must_be_a_list(paths: Paths, sources_md: Path) -> None:
    pages = fixture_pages()
    pages[0]["features"] = {"not": "a list"}
    service = FakeService.from_pages(pages, count=14, page_size=8)
    with pytest.raises(ValueError, match="features"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


@pytest.mark.parametrize("objectid", [None, "3", 2.5, True])
def test_every_feature_needs_an_integer_objectid(
    paths: Paths, sources_md: Path, objectid: Any
) -> None:
    pages = fixture_pages()
    pages[0]["features"][2]["attributes"]["objectid"] = objectid
    service = FakeService.from_pages(pages, count=14, page_size=8)
    with pytest.raises(ValueError, match="objectid"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_feature_without_attributes_is_an_error(paths: Paths, sources_md: Path) -> None:
    pages = fixture_pages()
    del pages[0]["features"][0]["attributes"]
    service = FakeService.from_pages(pages, count=14, page_size=8)
    with pytest.raises(ValueError, match="attributes"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_non_json_page_names_the_page_number(paths: Paths, sources_md: Path) -> None:
    service = FakeService.from_fixture().with_raw(2, b"<html>Bad gateway</html>")
    with pytest.raises(ValueError, match=r"page 2.*JSON"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_non_json_count_is_an_error(paths: Paths, sources_md: Path) -> None:
    service = FakeService.from_fixture().with_raw(0, b"nope")
    with pytest.raises(ValueError, match="JSON"):
        run(paths, sources_md, service)
    assert_nothing_written(paths)


def test_fetch_failures_are_wrapped_with_the_url(paths: Paths, sources_md: Path) -> None:
    calls: list[str] = []

    def failing(url: str) -> tuple[bytes, dict[str, str]]:
        calls.append(url)
        raise OSError("connection reset")

    with pytest.raises(ValueError, match="connection reset") as caught:
        ingest_offsets(paths, sources_md=sources_md, fetch=failing, today=TODAY)
    assert OFFSETS_QUERY_URL in str(caught.value)
    assert_nothing_written(paths)


# --- duplicates and append-only ---------------------------------------------------------


def test_same_content_again_creates_nothing_and_logs_a_manifest_line(
    paths: Paths, sources_md: Path
) -> None:
    first = run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    before = folder_bytes(first.snapshot.path)
    second = run(
        paths, sources_md, FakeService.from_fixture(), as_of="2026-11-20", today="2026-11-20"
    )
    assert second.snapshot.created is False
    assert second.snapshot.as_of == FIRST
    assert second.snapshot.path == first.snapshot.path
    assert second.snapshot.checksum == first.snapshot.checksum
    assert [as_of for as_of, _ in paths.offsets_snapshots()] == [FIRST]
    assert folder_bytes(first.snapshot.path) == before
    lines = manifest_lines(paths)
    assert [line["created"] for line in lines] == [True, False]
    assert lines[1]["as_of"] == FIRST
    assert lines[1]["fetched_on"] == "2026-11-20"


def test_same_content_with_the_same_as_of_is_a_duplicate(paths: Paths, sources_md: Path) -> None:
    run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    again = run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST, today="2026-11-17")
    assert again.snapshot.created is False


def test_duplicate_is_found_from_the_pages_not_the_sidecar(paths: Paths, sources_md: Path) -> None:
    first = run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    sidecar = first.snapshot.path / "snapshot.json"
    record = json.loads(sidecar.read_text())
    record["checksum"] = "0" * 64
    sidecar.write_text(json.dumps(record))
    again = run(paths, sources_md, FakeService.from_fixture(), as_of="2026-11-20")
    assert again.snapshot.created is False
    assert again.snapshot.as_of == FIRST


def test_different_content_for_an_existing_as_of_is_refused(paths: Paths, sources_md: Path) -> None:
    first = run(paths, sources_md, FakeService.from_fixture(FIRST), as_of=SECOND)
    before = folder_bytes(first.snapshot.path)
    with pytest.raises(FileExistsError, match="append-only"):
        run(paths, sources_md, FakeService.from_fixture(SECOND), as_of=SECOND)
    assert folder_bytes(first.snapshot.path) == before
    assert [p.name for p in paths.offsets_dir.iterdir()] == [SECOND]  # no hidden temp folder
    assert len(manifest_lines(paths)) == 1


def test_different_content_under_a_new_as_of_makes_a_second_folder(
    paths: Paths, sources_md: Path
) -> None:
    run(paths, sources_md, FakeService.from_fixture(FIRST), as_of=FIRST)
    second = run(paths, sources_md, FakeService.from_fixture(SECOND), as_of=SECOND)
    assert second.snapshot.created is True
    assert [as_of for as_of, _ in paths.offsets_snapshots()] == [FIRST, SECOND]
    assert [p.name for p in paths.offsets_dir.iterdir() if p.name.startswith(".")] == []


def test_snapshots_list_oldest_first_and_ignore_hidden_folders(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    for name in ("2026-11-15", "2026-10-15", ".2026-12-01.abc"):
        folder = paths.offsets_dir / name
        folder.mkdir(parents=True)
        (folder / "snapshot.json").write_text("{}")
    (paths.offsets_dir / "2026-09-01").mkdir()  # no sidecar: ignored
    listed = paths.offsets_snapshots()
    assert [as_of for as_of, _ in listed] == ["2026-10-15", "2026-11-15"]
    assert listed[0][1] == paths.offsets_dir / "2026-10-15" / "snapshot.json"


def test_snapshots_list_is_empty_without_the_folder(tmp_path: Path) -> None:
    assert Paths(root=tmp_path).offsets_snapshots() == []


def test_a_failed_write_leaves_no_temp_folder(
    paths: Paths, sources_md: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(src: Any, dst: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(offsets.os, "replace", boom)
    monkeypatch.setattr(offsets.os, "rename", boom)
    with pytest.raises(OSError, match="disk full"):
        run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    assert list(paths.offsets_dir.iterdir()) == []
    assert not paths.fetch_manifest.exists()


def test_page_files_are_sorted(tmp_path: Path) -> None:
    for name in ("page-0002.json", "page-0001.json", "snapshot.json", "other.json"):
        (tmp_path / name).write_text("{}")
    assert [p.name for p in offsets.page_files(tmp_path)] == ["page-0001.json", "page-0002.json"]


def test_existing_checksums_rejects_offsets(paths: Paths) -> None:
    with pytest.raises(ValueError, match="offsets snapshots are not single files"):
        existing_checksums(paths, "offsets")


# --- SOURCES.md -------------------------------------------------------------------------


def test_committed_sources_row_is_left_untouched(paths: Paths, tmp_path: Path) -> None:
    copy_path = tmp_path / "SOURCES.md"
    shutil.copyfile(REPO_SOURCES, copy_path)
    before = copy_path.read_bytes()
    run(paths, copy_path, FakeService.from_fixture(), as_of=FIRST)
    assert copy_path.read_bytes() == before


def test_first_fetch_writes_the_row(paths: Paths, sources_md: Path) -> None:
    run(paths, sources_md, FakeService.from_fixture(), as_of=FIRST)
    (row,) = [r for r in read_rows(sources_md) if r.source == OFFSETS_SOURCE]
    assert row.url == OFFSETS_LAYER_URL
    assert row.crs == "EPSG:7844"
    assert row.redistribute_public == "false"
    assert row.fetch_date == TODAY
    assert row.licence == offsets.OFFSETS_LICENCE
    assert FIRST in row.notes
    assert "redistribute_public" in row.notes


def test_edited_terms_in_an_existing_row_are_kept(paths: Paths, tmp_path: Path) -> None:
    copy_path = tmp_path / "SOURCES.md"
    text = REPO_SOURCES.read_text(encoding="utf-8")
    row = next(r for r in read_rows(REPO_SOURCES) if r.source == OFFSETS_SOURCE)
    assert text.count("| EPSG:7844 | true | WA data catalogue record") == 1
    edited = text.replace(f"| {row.licence} |", "| Hand-written licence |").replace(
        "| EPSG:7844 | true | WA data catalogue record",
        "| EPSG:7844 | false | WA data catalogue record",
    )
    assert edited != text
    copy_path.write_text(edited, encoding="utf-8")
    run(paths, copy_path, FakeService.from_fixture(), as_of=FIRST)
    assert copy_path.read_text(encoding="utf-8") == edited


# --- estimate ---------------------------------------------------------------------------


def test_estimate_makes_two_requests_and_matches_a_one_page_total(
    paths: Paths, sources_md: Path
) -> None:
    service = FakeService.sliced()
    result = estimate_offsets(service, page_size=500)
    assert len(service.calls) == 2
    count_params, page_params = service.params()
    assert count_params == {"where": "1=1", "returnCountOnly": "true", "f": "json"}
    assert page_params["resultRecordCount"] == "25"
    assert page_params["resultOffset"] == "0"
    assert page_params["orderByFields"] == "objectid"
    sample_bytes = len(service(service.calls[1])[0])
    assert result.count == 14
    assert result.sample_features == 14
    assert result.sample_bytes == sample_bytes
    assert result.pages == 1
    assert result.page_size == 500
    assert result.estimated_bytes == sample_bytes


def test_estimate_scales_with_the_count() -> None:
    service = FakeService.sliced(count=1813)
    result = estimate_offsets(service, page_size=500)
    body = service(service.calls[1])[0]
    page = json.loads(body)
    features_bytes = len(compact(page["features"])) - 2
    envelope = len(body) - features_bytes
    per_feature = features_bytes / 14
    assert result.count == 1813
    assert result.pages == 4
    assert result.sample_bytes == len(body)
    assert result.estimated_bytes == round(4 * envelope + 1813 * per_feature)
    assert result.estimated_bytes > result.sample_bytes


def test_estimate_summary_has_the_count_and_a_size_and_no_em_dash() -> None:
    result = estimate_offsets(FakeService.sliced(count=1813), page_size=500)
    text = result.summary()
    assert "1813" in text
    assert "4 pages of up to 500" in text
    assert "KiB" in text or "MiB" in text
    assert "\u2014" not in text
    assert text.startswith("offsets:")


def test_estimate_writes_nothing(paths: Paths, sources_md: Path) -> None:
    estimate_offsets(FakeService.sliced(), page_size=500)
    assert not paths.root.exists()
    assert not sources_md.exists()


def test_estimate_applies_the_page_validation() -> None:
    pages = fixture_pages()
    pages[0]["spatialReference"] = {"wkid": 4326}
    service = FakeService.from_pages(pages, count=14, page_size=25)
    with pytest.raises(ValueError, match="spatialReference"):
        estimate_offsets(service, page_size=500)


def test_estimate_needs_at_least_one_feature() -> None:
    pages = fixture_pages()
    pages[0]["features"] = []
    del pages[0]["exceededTransferLimit"]
    service = FakeService.from_pages(pages, count=14, page_size=25)
    with pytest.raises(ValueError, match="no features"):
        estimate_offsets(service, page_size=500)


def test_estimate_rejects_count_zero() -> None:
    service = FakeService.from_pages([], count=0, page_size=25)
    with pytest.raises(ValueError, match="count is 0"):
        estimate_offsets(service, page_size=500)
    assert len(service.calls) == 1
