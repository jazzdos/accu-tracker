"""The three live context map layers on the offsets page: their rows in data/SOURCES.md."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from accu_tracker.sources import SourceRow, read_rows

ROOT = Path(__file__).resolve().parents[1]
SOURCES_MD = ROOT / "data" / "SOURCES.md"
OFFSETS_JS = ROOT / "site" / "offsets.js"

MINING = "WA Mining Tenements (DMIRS-003)"
DBCA = "DBCA Legislated Lands and Waters (DBCA-011)"
LAND_COVER = "DEA Land Cover Collection 3 (Geoscience Australia)"

# source name -> (CONTEXT_LAYERS id, licence text, redistribute_public, native CRS)
EXPECTED = {
    MINING: ("mining", "CC BY 4.0", "true", "EPSG:7844"),
    DBCA: ("dbca", "CC BY-NC 4.0", "true", "EPSG:7844"),
    LAND_COVER: ("landcover", "CC BY 4.0", "true", "EPSG:3857"),
}


def context_row(source: str) -> SourceRow:
    rows = [row for row in read_rows(SOURCES_MD) if row.source == source]
    assert len(rows) == 1
    return rows[0]


def context_layer_urls() -> dict[str, str]:
    text = OFFSETS_JS.read_text(encoding="utf-8")
    block = text.split("const CONTEXT_LAYERS", 1)[1].split("const CONTEXT_OPACITY", 1)[0]
    urls = {}
    for match in re.finditer(r'id:\s*"([a-z]+)".*?url:\s*"([^"]+)"', block, re.DOTALL):
        urls[match.group(1)] = match.group(2)
    return urls


@pytest.mark.parametrize("source", list(EXPECTED))
def test_context_row_is_a_live_service_with_no_fetch(source: str) -> None:
    row = context_row(source)
    _, licence, redistribute, crs = EXPECTED[source]
    assert row.licence.startswith(licence + " ")
    assert "https://" in row.licence
    assert row.redistribute_public == redistribute
    assert row.fetch_date == "2026-11-19"
    assert row.checksum == "n/a (live map service, no fetch)"
    assert row.crs.startswith(crs)
    assert "drawn in EPSG:3857 by the page" in row.crs
    for phrase in ("live service", "no fetch", "off at load", "no copy kept or published"):
        assert phrase in row.notes, phrase
    assert "loaded by the browser from the custodian at view time" in row.notes


def test_licence_urls_name_the_catalogue_records() -> None:
    assert "catalogue.data.wa.gov.au/dataset/mining-tenements-dmirs-003" in (
        context_row(MINING).licence
    )
    assert "catalogue.data.wa.gov.au/dataset/dbca-legislated-lands-and-waters" in (
        context_row(DBCA).licence
    )
    assert "knowledge.dea.ga.gov.au/data/product/dea-land-cover-landsat" in (
        context_row(LAND_COVER).licence
    )


def test_dbca_row_is_redistributable_by_owner_ruling_and_matches_the_offsets_terms() -> None:
    row = context_row(DBCA)
    assert row.redistribute_public == "true"
    assert "CC BY-NC 4.0" in row.licence
    assert "match the offsets register" in row.notes
    assert "2026-11-20" in row.notes
    assert "held value" not in row.notes
    assert "pending" not in row.notes


def test_layer_identifiers_are_in_the_notes() -> None:
    assert "layer 3" in context_row(MINING).notes
    assert "layer 15" in context_row(DBCA).notes
    assert "ga_ls_landcover_c3" in context_row(LAND_COVER).notes


@pytest.mark.parametrize("source", list(EXPECTED))
def test_row_url_is_the_service_url_in_offsets_js(source: str) -> None:
    layer_id = EXPECTED[source][0]
    base = context_layer_urls()[layer_id]
    url = context_row(source).url
    if layer_id == "landcover":
        assert url == base == "https://ows.dea.ga.gov.au/"
    else:
        sublayer = {"mining": 3, "dbca": 15}[layer_id]
        assert url == f"{base}/{sublayer}"
