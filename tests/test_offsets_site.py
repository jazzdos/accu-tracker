"""Static and node checks for the offsets page in site/ (offsets.html and offsets.js).

The node checks skip when node is missing; nothing touches the network.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import statistics
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from accu_tracker import export, sources
from accu_tracker.config import Paths
from accu_tracker.export import (
    AREAS_SOURCE,
    DEA_S2_SOURCE,
    OFFSET_FEATURE_FIELDS,
    OFFSET_LOGICALS,
    OFFSET_OVERLAP_FIELDS,
    OFFSET_TREND_FIELDS,
    REGISTER_SOURCE,
    run_export,
)
from accu_tracker.offsets import OFFSETS_SOURCE
from tests.test_site import (
    JS_PRELUDE,
    KEY_PATTERNS,
    PageParser,
    committable_site_files,
    css_rgb,
    sdk_version,
)

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
SDK_PIN = "https://js.arcgis.com/5.1.27/"
TREND_CLASSES = ("rising", "falling", "no_clear_trend", "not_tested")
OFFSET_PAGE_IDS = (
    "offsets-as-of",
    "offsets-notice",
    "data-error",
    "offsets-content",
    "basemap-notice",
    "map-notice",
    "map-controls",
    "basemap-control",
    "basemap-select",
    "context-layers",
    "context-notice",
    "map",
    "legend",
    "legend-rule",
    "sensitivity",
    "offsets-summary",
    "detail-hint",
    "offset-detail",
    "offset-ndvi-table",
    "offsets-table",
    "overlap-table",
    "crs-note",
    "imagery-years",
    "ndvi-limits",
    "detail-panel",
    "zoom-to-site",
    "offset-chart",
    "data-files",
    "surroundings-method",
    "surroundings-counts",
    "surroundings-sides-method",
    "surroundings-sides",
)


@pytest.fixture(scope="session")
def node() -> str:
    path = shutil.which("node")
    if path is None:
        pytest.skip("node is not on PATH")
    return path


OFFSETS_FAKES = r"""
FakeElement.prototype.scrollIntoView = function (options) {
  (this.scrolls = this.scrolls || []).push(options === undefined ? null : options);
};
function offsetsDocument(ids) {
  const doc = fakeDocument(ids);
  doc.createElementNS = (ns, tag) => {
    const el = new FakeElement(tag);
    el.namespaceURI = ns;
    return el;
  };
  return doc;
}
"""

OFFSETS_PRELUDE = (
    JS_PRELUDE
    + 'const O = require(path.join(SITE, "offsets.js"));\n'
    + "const PAGE_IDS = "
    + json.dumps(list(OFFSET_PAGE_IDS))
    + ";\n"
    + OFFSETS_FAKES
)


def run_js(node: str, tmp_path: Path, body: str, export_dir: Path | None = None) -> Any:
    script = tmp_path / "harness.js"
    script.write_text(
        OFFSETS_PRELUDE
        + "\n(async () => {\n"
        + body
        + "\n})().catch((error) => {\n"
        + "  console.error(error && error.stack ? error.stack : error);\n"
        + "  process.exit(1);\n"
        + "});\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [node, str(script), str(SITE), str(export_dir) if export_dir else ""],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# A stub export: the offsets files with the contract's shapes, no pipeline needed.

STUB_AS_OF = "2026-11-15"
STUB_HASH = "0123abcd"
# The required files the page fetches; the map files are optional.
PAGE_LOGICALS = ("offsets", "offset-trend", "offset-overlap", "offset-trend-sensitivity")
# The optional map files: fetched when the manifest lists them, skipped otherwise.
MAP_LOGICALS = ("offset-points", "wa-boundary")
STUB_POINTS_NAME = f"offset-points-{STUB_HASH}.geojson"
STUB_BOUNDARY_NAME = f"wa-boundary-{STUB_HASH}.geojson"
STUB_TRANSFORMATION = "EPSG:7844 to EPSG:4326 (fixture)"


def _square(x: float, y: float) -> dict[str, Any]:
    side = 0.01
    ring = [[x, y], [x + side, y], [x + side, y + side], [x, y + side], [x, y]]
    return {"type": "Polygon", "coordinates": [ring]}


def _stub_features() -> list[dict[str, Any]]:
    rows: list[tuple[dict[str, Any], tuple[float, float]]] = [
        (
            {
                "offset_id": "12",
                "offset_type": "Direct",
                "statutory_part": "Part IV",
                "offset_bioregions": "Swan Coastal Plain",
                "stated_area_ha": 10.0,
                "computed_area_ha": 9.75,
                "decision_year": 2015,
                "trend_class": "rising",
                "slope_per_year": 0.012,
                "mk_p_value": 0.004,
                "fitted_years": 6,
                "is_small_site": False,
                "surroundings_class": "greener",
                "surroundings_reason": None,
                "surroundings_slope": 0.004,
                "surroundings_p": 0.02,
                "surroundings_ring_class": "falling",
            },
            (115.80, -32.00),
        ),
        (
            {
                "offset_id": "3",
                "offset_type": "Direct",
                "statutory_part": "Part V",
                "offset_bioregions": None,
                "stated_area_ha": None,
                "computed_area_ha": 2.5,
                "decision_year": None,
                "trend_class": "not_tested",
                "slope_per_year": None,
                "mk_p_value": None,
                "fitted_years": 0,
                "is_small_site": True,
                "surroundings_class": "not_compared",
                "surroundings_reason": "no_ring",
                "surroundings_slope": None,
                "surroundings_p": None,
                "surroundings_ring_class": None,
            },
            (115.82, -32.00),
        ),
        (
            {
                "offset_id": "100",
                "offset_type": "Indirect",
                "statutory_part": "Part IV",
                "offset_bioregions": "Jarrah Forest",
                "stated_area_ha": 20.0,
                "computed_area_ha": 18.5,
                "decision_year": 2012,
                "trend_class": "falling",
                "slope_per_year": -0.02,
                "mk_p_value": 0.01,
                "fitted_years": 5,
                "is_small_site": False,
                "surroundings_class": "browner",
                "surroundings_reason": None,
                "surroundings_slope": -0.006,
                "surroundings_p": 0.03,
                "surroundings_ring_class": "rising",
            },
            (115.84, -32.00),
        ),
        (
            {
                "offset_id": "7",
                "offset_type": "Direct",
                "statutory_part": "Part IV",
                "offset_bioregions": "Warren",
                "stated_area_ha": 5.0,
                "computed_area_ha": 4.0,
                "decision_year": 2018,
                "trend_class": "no_clear_trend",
                "slope_per_year": 0.001,
                "mk_p_value": 0.6,
                "fitted_years": 4,
                "is_small_site": False,
                "surroundings_class": "no_clear_difference",
                "surroundings_reason": None,
                "surroundings_slope": 0.001,
                "surroundings_p": 0.7,
                "surroundings_ring_class": "no_clear_trend",
            },
            (115.86, -32.00),
        ),
    ]
    features = []
    for properties, (x, y) in rows:
        assert tuple(properties) == OFFSET_FEATURE_FIELDS
        features.append({"type": "Feature", "geometry": _square(x, y), "properties": properties})
    return features


def _stub_points() -> dict[str, Any]:
    """One Point per stub offset, in the same order, at the centre of its square."""
    features = []
    for feature in _stub_features():
        ring = feature["geometry"]["coordinates"][0]
        centre = [(ring[0][0] + ring[2][0]) / 2, (ring[0][1] + ring[2][1]) / 2]
        properties = {
            "offset_id": feature["properties"]["offset_id"],
            "trend_class": feature["properties"]["trend_class"],
        }
        point = {"type": "Point", "coordinates": centre}
        features.append({"type": "Feature", "geometry": point, "properties": properties})
    return {"type": "FeatureCollection", "features": features}


# GeoJSON exterior rings run counter-clockwise. The island sits inside the mainland's bounds.
STUB_MAINLAND = [[113.0, -35.0], [129.0, -35.0], [129.0, -14.0], [113.0, -14.0], [113.0, -35.0]]
STUB_ISLAND = [[114.0, -21.0], [114.2, -21.0], [114.2, -20.8], [114.0, -20.8], [114.0, -21.0]]


def _stub_boundary() -> dict[str, Any]:
    geometry = {"type": "MultiPolygon", "coordinates": [[STUB_MAINLAND], [STUB_ISLAND]]}
    feature = {"type": "Feature", "geometry": geometry, "properties": {"state_name": "WA"}}
    return {"type": "FeatureCollection", "features": [feature]}


def _stub_trend() -> list[dict[str, Any]]:
    series = (
        ("12", range(2017, 2021), 0.4),
        ("100", range(2018, 2021), 0.6),
        ("7", range(2019, 2021), 0.5),
    )
    rows = []
    for offset_id, years, base in series:
        for step, year in enumerate(years):
            row = {
                "offset_id": offset_id,
                "year": year,
                "ndvi_median": round(base + 0.01 * step, 2),
                "valid_fraction": 0.9,
                "observation_count": 12 + step,
                "ring_ndvi_median": round(base - 0.05, 2),
            }
            assert tuple(row) == OFFSET_TREND_FIELDS
            rows.append(row)
    return sorted(rows, key=lambda row: (row["offset_id"], row["year"]))


# Counts per setting for the stub's four offsets. The 0.10 Mann-Kendall row matches the stub
# offsets' own classes (one in each class), as the dbt mart's does for the page's classes.
STUB_MK_COUNTS: dict[float, tuple[int, int, int, int]] = {
    0.05: (1, 0, 2, 1),
    0.10: (1, 1, 1, 1),
    0.20: (2, 1, 0, 1),
}
STUB_SLOPE_COUNTS: dict[float, tuple[int, int, int, int]] = {
    0.003: (2, 1, 1, 0),
    0.005: (1, 1, 1, 1),
    0.0075: (1, 0, 2, 1),
    0.01: (0, 0, 3, 1),
}
MK_CLASSES = ("rising", "falling", "no_clear_trend", "not_tested")
SLOPE_CLASSES = ("rising", "falling", "flat", "none")


def _stub_sensitivity() -> list[dict[str, Any]]:
    rows = []
    for method, classes, table in (
        ("mann_kendall", MK_CLASSES, STUB_MK_COUNTS),
        ("slope_cutoff", SLOPE_CLASSES, STUB_SLOPE_COUNTS),
    ):
        for parameter, counts in table.items():
            for trend_class, count in zip(classes, counts, strict=True):
                rows.append(
                    {
                        "method": method,
                        "parameter": parameter,
                        "trend_class": trend_class,
                        "offset_count": count,
                    }
                )
    return rows


def _stub_overlap() -> list[dict[str, Any]]:
    values = [
        ("12", "ERF101339", "Fixture project", 1.25, 0.125, 0.5, True, False),
        ("100", "ERF100000", "<b>Name</b>", 0.01, 0.00001, 0.0001, None, True),
    ]
    rows = [dict(zip(OFFSET_OVERLAP_FIELDS, value, strict=True)) for value in values]
    for row in rows:
        assert tuple(row) == OFFSET_OVERLAP_FIELDS
    return rows


def write_stub_export(
    dest: Path,
    *,
    published: bool = True,
    drop: str | None = None,
    unsafe: str | None = None,
    format_version: int = 1,
    map_files: bool = True,
) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    features = _stub_features()
    trend = _stub_trend()
    overlap = _stub_overlap()
    sensitivity = _stub_sensitivity()
    summary_name = f"summary-{STUB_HASH}.json"
    (dest / summary_name).write_text("{}", encoding="utf-8")
    files: dict[str, dict[str, Any]] = {
        "summary.json": {
            "file": summary_name,
            "sha256": "0" * 64,
            "rows": 1,
            "as_of": "2026-11-01",
            "generated_at": "2026-11-16T00:00:00Z",
        }
    }
    skipped: dict[str, str] = {}
    if published:
        common = {
            "sha256": "0" * 64,
            "as_of": "2026-11-01",
            "generated_at": "2026-11-16T00:00:00Z",
            "offsets_as_of": STUB_AS_OF,
            "source_crs": "EPSG:7844",
            "target_crs": "EPSG:4326",
            "area_crs": "EPSG:3577",
            "area_unit": "ha",
            "licence": export.OFFSETS_LICENCE,
            "attribution": export.OFFSETS_ATTRIBUTION,
        }
        collection = {"type": "FeatureCollection", "features": features}
        payloads: dict[str, tuple[str, Any, int]] = {
            "offsets": (f"offsets-{STUB_HASH}.geojson", collection, len(features)),
            "offset-trend": (f"offset-trend-{STUB_HASH}.json", trend, len(trend)),
            "offset-overlap": (f"offset-overlap-{STUB_HASH}.json", overlap, len(overlap)),
            "offset-trend-sensitivity": (
                f"offset-trend-sensitivity-{STUB_HASH}.json",
                sensitivity,
                len(sensitivity),
            ),
        }
        if map_files:
            points = _stub_points()
            payloads["offset-points"] = (STUB_POINTS_NAME, points, len(points["features"]))
            payloads["wa-boundary"] = (STUB_BOUNDARY_NAME, _stub_boundary(), 1)
        for logical, (name, payload, row_count) in payloads.items():
            (dest / name).write_text(json.dumps(payload), encoding="utf-8")
            files[logical] = {"file": name, "rows": row_count, **common}
        files["offsets"].update(
            {
                "transformation": STUB_TRANSFORMATION,
                "simplify_tolerance": 0.0001,
                "simplify_unit": "degree",
                "simplify_crs": "EPSG:7844",
                "fund_only_offsets": 2,
            }
        )
        files["offset-trend"].update(
            {
                "crs": ["EPSG:3577"],
                "resolution_m": [10.0],
                "resolution_unit": "metre",
                "window_start": "2017-01-01",
                "window_end": "2020-12-31",
            }
        )
        if drop is not None:
            del files[drop]
        if unsafe is not None:
            files[unsafe]["file"] = "../" + files[unsafe]["file"]
    else:
        skipped["offsets"] = "offsets files skipped: fixture"
    manifest = {
        "format_version": format_version,
        "as_of": "2026-11-01",
        "generated_at": "2026-11-16T00:00:00Z",
        "files": files,
        "skipped": skipped,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return dest


@pytest.fixture(scope="module")
def stub_export(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_stub_export(tmp_path_factory.mktemp("offsets-stub"))


@pytest.fixture(scope="module")
def offsets_export(offsets_warehouse: Paths, tmp_path_factory: pytest.TempPathFactory) -> Path:
    work = tmp_path_factory.mktemp("offsets-site-export")
    shutil.copytree(offsets_warehouse.boundaries_curated, work / "curated" / "boundaries")
    shutil.copytree(offsets_warehouse.offsets_curated, work / "curated" / "offsets")
    paths = Paths(root=work, duckdb_override=offsets_warehouse.duckdb)
    sources_md = work / "SOURCES.md"
    for source, licence in (
        (REGISTER_SOURCE, "CC BY 4.0"),
        (AREAS_SOURCE, "CC BY 4.0"),
        (DEA_S2_SOURCE, "CC BY 4.0"),
        (OFFSETS_SOURCE, "CC BY-NC 4.0"),
    ):
        sources.upsert(
            sources_md,
            sources.SourceRow(
                source,
                "https://example.invalid",
                licence,
                "2026-11-01",
                "0" * 64,
                "n/a",
                "true",
                "fixture only",
            ),
        )
    manifest = run_export(paths, sources_md)
    assert set(OFFSET_LOGICALS) <= set(manifest["files"])
    return paths.export_dir


# Static checks


def site_text(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def test_offsets_page_words_the_observation_rule_like_the_method() -> None:
    """The year filter counts observation times in the window, not clear observations."""
    assert "fewer than 3 Sentinel-2 observation times in the August to October window" in site_text(
        "offsets.html"
    )
    for name in ("offsets.html", "offsets.js"):
        assert "clear observations" not in site_text(name), name


def parse(name: str) -> PageParser:
    parser = PageParser()
    parser.feed(site_text(name))
    return parser


def links_to(name: str, href: str) -> list[dict[str, str | None]]:
    return [attrs for tag, attrs in parse(name).tags if tag == "a" and attrs.get("href") == href]


def test_offsets_files_exist_and_the_pages_link_each_other() -> None:
    assert (SITE / "offsets.html").is_file()
    assert (SITE / "offsets.js").is_file()
    assert len(links_to("index.html", "offsets.html")) == 1
    assert len(links_to("offsets.html", "index.html")) >= 2


def test_offsets_page_loads_the_pinned_sdk_then_config_then_offsets_js() -> None:
    tags = parse("offsets.html").tags
    scripts = [attrs for tag, attrs in tags if tag == "script"]
    assert [attrs.get("src") for attrs in scripts] == [SDK_PIN, "config.js", "offsets.js"]
    assert scripts[0].get("type") == "module"
    assert all("defer" in attrs for attrs in scripts[1:])
    styles = [
        attrs["href"] for tag, attrs in tags if tag == "link" and attrs.get("rel") == "stylesheet"
    ]
    assert styles == [SDK_PIN + "esri/themes/light/main.css", "style.css"]
    assert sdk_version(SDK_PIN) is not None
    assert sdk_version(styles[0]) is not None
    pattern = r"https://js\.arcgis\.com/[0-9.]+/"
    assert set(re.findall(pattern, site_text("offsets.html"))) == set(
        re.findall(pattern, site_text("index.html"))
    )


def test_offsets_page_carries_no_arcgis_key() -> None:
    committable = committable_site_files()
    for name in ("offsets.html", "offsets.js"):
        assert SITE / name in committable, name
        for pattern in KEY_PATTERNS:
            assert not pattern.search(site_text(name)), (name, pattern.pattern)
    assert "arcgisApiKey" not in site_text("offsets.html")


def test_offsets_footer_credits() -> None:
    credits = parse("offsets.html").credits
    footer = " ".join(credits)
    for needle in (
        "Department of Water and Environmental Regulation",
        "CC BY-NC 4.0",
        "https://creativecommons.org/licenses/by-nc/4.0/",
        "Based on Clean Energy Regulator material",
        "Digital Earth Australia",
        "Contains modified Copernicus Sentinel data",
        "Powered by Esri",
        "Based on Australian Bureau of Statistics data (CC BY 4.0)",
        "Australian Bureau of Statistics",
    ):
        assert needle in footer, needle
    abs_paragraphs = [p for p in credits if "Australian Statistical Geography Standard" in p]
    assert len(abs_paragraphs) == 1
    assert "Based on Australian Bureau of Statistics data (CC BY 4.0)" in abs_paragraphs[0]
    dwer = [paragraph for paragraph in credits if "DWER-078" in paragraph]
    assert len(dwer) == 1
    for needle in (
        export.OFFSETS_LICENCE,
        "© Government of Western Australia",
        "simplified",
        "derived",
    ):
        assert needle in dwer[0], needle
    raw_footer = site_text("offsets.html").split('<footer id="credits">')[1]
    assert 'href="https://creativecommons.org/licenses/by-nc/4.0/"' in raw_footer
    assert 'href="https://creativecommons.org/licenses/by/4.0/"' in raw_footer
    index_credits = parse("index.html").credits
    for marker in (
        "Based on Clean Energy Regulator material",
        "Digital Earth Australia",
        "Powered by Esri",
    ):
        ours = [paragraph for paragraph in credits if marker in paragraph]
        theirs = [paragraph for paragraph in index_credits if marker in paragraph]
        assert len(ours) == 1, marker
        assert ours == theirs, marker
    land_cover = [p for p in credits if "DEA Land Cover (Landsat, Collection 3)" in p]
    assert len(land_cover) == 1
    assert "\u00a9 Commonwealth of Australia (Geoscience Australia)" in land_cover[0]
    assert "Department of Energy, Mines, Industry Regulation and Safety" in footer
    dea = next(paragraph for paragraph in credits if "Digital Earth Australia" in paragraph)
    assert dea.endswith("Contains modified Copernicus Sentinel data 2015-present.")


def test_offsets_page_has_every_element_the_script_fills() -> None:
    by_id = {attrs["id"]: attrs for _, attrs in parse("offsets.html").tags if attrs.get("id")}
    for element_id in (*OFFSET_PAGE_IDS, "credits"):
        assert element_id in by_id, element_id
    for element_id in ("offsets-notice", "data-error", "basemap-notice", "map-notice"):
        assert "hidden" in by_id[element_id], element_id
    for element_id in ("offsets-notice", "basemap-notice"):
        assert by_id[element_id].get("role") == "status", element_id
    for element_id in ("data-error", "map-notice"):
        assert by_id[element_id].get("role") == "alert", element_id


def test_offsets_page_panel_and_trust_cue_markup() -> None:
    by_id = {
        attrs["id"]: (tag, attrs) for tag, attrs in parse("offsets.html").tags if attrs.get("id")
    }
    assert by_id["imagery-years"][0] == "span"
    assert by_id["ndvi-limits"][0] == "p"
    assert by_id["detail-panel"][0] == "section"
    assert by_id["detail-panel"][1].get("tabindex") == "0"
    assert by_id["zoom-to-site"][0] == "button"
    assert by_id["zoom-to-site"][1].get("type") == "button"
    assert "hidden" in by_id["zoom-to-site"][1]
    assert by_id["offset-chart"][0] == "figure"
    assert "hidden" in by_id["offset-chart"][1]
    assert by_id["data-files"][0] == "ul"
    text = site_text("offsets.html")
    header = text[text.index("<header>") : text.index("</header>")]
    for needle in (
        'id="offsets-as-of"',
        'id="imagery-years"',
        'id="ndvi-limits"',
        "1 August to 31 October",
    ):
        assert needle in header, needle
    limits = re.search(r'<p id="ndvi-limits"[^>]*>(.*?)</p>', text, re.DOTALL)
    assert limits is not None
    for word in (
        "greenness",
        "species",
        "condition",
        "cause",
        "not why",
        "passed the trend test",
        "a few hundredths of NDVI",
        "aerial photos",
    ):
        assert word in limits.group(1), word
    budget = (ROOT / "src" / "accu_tracker" / "budget.py").read_text(encoding="utf-8")
    assert re.search(r'WINDOW = \("08-01", "10-31"\)', budget)
    order = [
        'id="map-notice"',
        'class="map-row"',
        'id="map"',
        'id="detail-panel"',
        'id="zoom-to-site"',
        'id="offset-detail"',
        'id="offset-chart"',
        'id="offset-ndvi-table"',
    ]
    positions = [text.index(marker) for marker in order]
    assert positions == sorted(positions)
    tail = [
        "Data and coordinate systems",
        'id="data-files"',
        '<footer id="credits">',
    ]
    positions = [text.index(marker) for marker in tail]
    assert positions == sorted(positions)


def test_offsets_layout_css() -> None:
    css = site_text("style.css")
    assert "--map-height: clamp(320px, 60vh, 640px);" in css
    assert re.search(r"\.map \{[^}]*height: var\(--map-height\);", css)
    start = css.index("@media (min-width: 900px) {")
    block = css[start : css.index("\n}\n", start)]
    for needle in (
        ".map-row",
        "grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);",
        ".detail-panel",
        "height: var(--map-height);",
        "overflow-y: auto;",
    ):
        assert needle in block, needle


def test_offsets_panel_year_table_does_not_break_words() -> None:
    # Found in the real-data browser check: the global `overflow-wrap: anywhere` on cells
    # let the narrow panel table break "Year" and "2017" mid-word. The panel table keeps
    # words whole; its .table-wrap scrolls sideways if it ever needs more room.
    css = site_text("style.css")
    rule = re.search(r"#offset-ndvi-table th,\s*#offset-ndvi-table td \{([^}]*)\}", css)
    assert rule, "no #offset-ndvi-table cell rule"
    assert "overflow-wrap: normal;" in rule.group(1)


def test_offsets_page_hard_codes_no_data_file_but_the_manifest() -> None:
    found: set[str] = set()
    for name in ("offsets.html", "offsets.js"):
        found |= set(re.findall(r"(?<![A-Za-z0-9_./-])data/[A-Za-z0-9_.-]+", site_text(name)))
    assert found <= {"data/manifest.json"}
    assert "data/manifest.json" in site_text("offsets.js")


def test_offsets_js_is_a_classic_script_without_html_injection() -> None:
    text = site_text("offsets.js")
    module_lines = [
        line for line in text.splitlines() if line.lstrip().startswith(("import ", "export "))
    ]
    assert module_lines == []
    assert "module.exports" in text
    assert "AccuOffsets" in text
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert banned not in text, banned
    assert not re.search(r"\.remove(All|Many)?\(", text)
    assert not re.search(r"\bui\s*[.:]", text, re.IGNORECASE)
    patterns = (
        r"hide-?attribution",
        r"attribution-?mode",
        r"esri-attribution",
        r"attribution\s*[:=]\s*false",
    )
    for name in ("offsets.js", "offsets.html"):
        for pattern in patterns:
            assert not re.search(pattern, site_text(name), re.IGNORECASE), (name, pattern)


def test_offsets_js_source_reads_the_manifest_entries_and_checks_file_names() -> None:
    text = site_text("offsets.js")
    for needle in (
        '"data/manifest.json"',
        'cache: "no-cache"',
        '"offsets"',
        '"offset-trend"',
        '"offset-overlap"',
        '"offset-points"',
        '"wa-boundary"',
        "/^[A-Za-z0-9][A-Za-z0-9._-]*$/",
        'includes("..")',
    ):
        assert needle in text, needle


def css_block(selector: str) -> str:
    css = site_text("style.css")
    block = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert block is not None, selector
    return block.group(1)


def css_declaration_rgb(selector: str, prop: str) -> list[int]:
    """The rgb() triple in the first `prop` declaration of the selector's block."""
    found = re.search(
        r"(?:^|[\s;])" + re.escape(prop) + r":[^;]*?rgb\((\d+)\s+(\d+)\s+(\d+)\)",
        css_block(selector),
    )
    assert found is not None, (selector, prop)
    return [int(n) for n in found.groups()]


def test_offsets_trend_colours_and_labels_in_source() -> None:
    text = site_text("offsets.js")
    assert "TREND_FILL_ALPHA = 0.9;" in text
    colours_block = re.search(r"TREND_COLOURS = Object\.freeze\(\{(.*?)\}\);", text, re.DOTALL)
    outlines_block = re.search(r"TREND_OUTLINES = Object\.freeze\(\{(.*?)\}\);", text, re.DOTALL)
    assert colours_block is not None
    assert outlines_block is not None
    pattern = (
        r"(rising|falling|no_clear_trend|not_tested): Object\.freeze\(\[(\d+), (\d+), (\d+)\]\)"
    )

    def triples_of(block: str) -> dict[str, list[int]]:
        found = re.findall(pattern, block)
        assert sorted(match[0] for match in found) == sorted(TREND_CLASSES)
        return {match[0]: [int(number) for number in match[1:]] for match in found}

    triples = triples_of(colours_block.group(1))
    outlines = triples_of(outlines_block.group(1))
    assert len({tuple(rgb) for rgb in triples.values()}) == 4
    assert triples == {
        "rising": [0, 158, 115],
        "falling": [204, 121, 167],
        "no_clear_trend": [220, 220, 220],
        "not_tested": [40, 40, 40],
    }
    assert outlines == {
        "rising": [0, 158, 115],
        "falling": [204, 121, 167],
        "no_clear_trend": [90, 90, 90],
        "not_tested": [40, 40, 40],
    }
    for cls in ("rising", "falling", "no_clear_trend"):
        assert css_rgb(f".swatch-offset-{cls}") == triples[cls], cls
    assert "background: transparent" in css_block(".swatch-offset-not_tested")
    assert css_declaration_rgb(".swatch-offset-not_tested", "border") == triples["not_tested"]
    assert (
        css_declaration_rgb(".swatch-offset-no_clear_trend", "border-color")
        == outlines["no_clear_trend"]
    )
    labels = re.search(r"TREND_LABELS = Object\.freeze\(\{(.*?)\}\)", text, re.DOTALL)
    assert labels is not None
    for label in ("Rising", "Falling", "No clear trend", "Not tested"):
        assert f'"{label}"' in labels.group(1), label


def test_offsets_trend_alpha_and_min_years_match_the_dbt_vars() -> None:
    text = site_text("offsets.js")
    alpha = re.search(r"TREND_ALPHA = ([0-9.]+);", text)
    years = re.search(r"TREND_MIN_YEARS = (\d+);", text)
    assert alpha is not None
    assert years is not None
    project = yaml.safe_load((ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8"))
    assert float(alpha.group(1)) == project["vars"]["offset_trend_alpha"]
    assert int(years.group(1)) == project["vars"]["offset_trend_min_years"]
    sql = (ROOT / "dbt/models/marts/fct_offset_vegetation_summary.sql").read_text(encoding="utf-8")
    sql_alpha = re.search(r"var\('offset_trend_alpha',\s*([0-9.]+)\)", sql)
    sql_years = re.search(r"var\('offset_trend_min_years',\s*(\d+)\)", sql)
    assert sql_alpha is not None
    assert sql_years is not None
    assert float(alpha.group(1)) == float(sql_alpha.group(1))
    assert int(years.group(1)) == int(sql_years.group(1))
    assert "TREND_THRESHOLD" not in text
    assert "0.005" not in text


def test_offsets_min_observations_matches_the_dbt_var() -> None:
    text = site_text("offsets.js")
    found = re.search(r"MIN_OBSERVATIONS = (\d+);", text)
    assert found is not None
    project = yaml.safe_load((ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8"))
    assert int(found.group(1)) == project["vars"]["min_observations"]
    sql = (ROOT / "dbt/models/marts/fct_offset_vegetation_summary.sql").read_text(encoding="utf-8")
    sql_min = re.search(r"var\('min_observations',\s*(\d+)\)", sql)
    assert sql_min is not None
    assert int(found.group(1)) == int(sql_min.group(1))


def test_offsets_chart_styles() -> None:
    css = site_text("style.css")
    dark_start = css.index("@media (prefers-color-scheme: dark)")
    dark_end = css.index("\n}\n", dark_start)
    light, dark = css[:dark_start], css[dark_start:dark_end]
    assert "--chart-fitted: #2a78d6;" in light
    assert "--chart-excluded: #55626e;" in light
    assert "--chart-fitted: #3987e5;" in dark
    assert "--chart-excluded: #a3afb9;" in dark
    for selector in (".point-fitted", ".point-excluded", ".fit-line", ".decision-line"):
        assert selector in css, selector
    decision = re.search(r"\.ndvi-chart \.decision-line \{([^}]*)\}", css)
    assert decision is not None
    assert "stroke-dasharray" in decision.group(1)


def test_site_workflow_invalidates_the_offsets_files() -> None:
    text = (ROOT / ".github" / "workflows" / "site.yml").read_text(encoding="utf-8")
    assert '"/offsets.html"' in text
    assert '"/offsets.js"' in text


# Node checks on the stub export

LOAD = r"""
const log = { calls: [], early: [], manifestDone: false };
const data = await O.loadOffsets(exportFetch(EXPORT_DIR, log));
"""

HELPERS = r"""
function bodyRows(doc, id) {
  return doc.elements[id].children[1].children;
}
function cellText(td) {
  return textOf(td).trim();
}
function rowTexts(doc, id) {
  return bodyRows(doc, id).map((tr) => tr.children.map(cellText));
}
function headerCells(doc, id) {
  return doc.elements[id].children[0].children[0].children;
}
function offsetIdButton(doc, id) {
  return bodyRows(doc, "offsets-table")
    .map((tr) => tr.children[0].children[0])
    .find((button) => cellText(button) === id);
}
function allTags(el, found = []) {
  found.push(el.tagName);
  for (const child of el.children) allTags(child, found);
  return found;
}
"""


def test_load_offsets_reads_the_manifest_then_the_offsets_files(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + r"""
out({
  calls: log.calls,
  early: log.early,
  published: data.published,
  features: data.offsets.features.length,
  trend: data.trend.length,
  overlap: data.overlap.length,
  sensitivity: data.sensitivity.length,
  points: data.points.features.length,
  boundary: data.boundary.features.length,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["calls"][0] == {"url": "data/manifest.json", "cache": "no-cache"}
    assert result["early"] == []
    assert len(result["calls"]) == 7
    assert {call["url"] for call in result["calls"][1:]} == {
        f"data/offsets-{STUB_HASH}.geojson",
        f"data/offset-trend-{STUB_HASH}.json",
        f"data/offset-overlap-{STUB_HASH}.json",
        f"data/offset-trend-sensitivity-{STUB_HASH}.json",
        f"data/{STUB_POINTS_NAME}",
        f"data/{STUB_BOUNDARY_NAME}",
    }
    assert all(call["cache"] is None for call in result["calls"][1:])
    assert result["published"] is True
    assert result["features"] == 4
    assert result["trend"] == len(_stub_trend())
    assert result["overlap"] == 2
    assert result["sensitivity"] == len(_stub_sensitivity())
    assert result["points"] == 4
    assert result["boundary"] == 1


def test_imagery_years_and_data_file_links(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        LOAD
        + r"""
const window = { window_start: "2020-08-01", window_end: "2020-10-31" };
const same = { files: { "offset-trend": window } };
const links = O.dataFileLinks(data.manifest);
out({
  years: O.imageryYears(data.manifest),
  none: O.imageryYears({ files: {} }),
  same: O.imageryYears(same),
  hrefs: links.map((link) => link.href),
  labels: links.map((link) => link.label),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["years"] == "2017 to 2020"
    assert result["none"] == "not recorded"
    assert result["same"] == "2020"
    assert result["hrefs"] == [
        "data/manifest.json",
        f"data/offsets-{STUB_HASH}.geojson",
        f"data/offset-trend-{STUB_HASH}.json",
        f"data/offset-overlap-{STUB_HASH}.json",
        f"data/offset-trend-sensitivity-{STUB_HASH}.json",
    ]
    assert result["labels"][0].startswith("manifest.json")
    assert len(result["labels"]) == 5
    for label, rows in zip(
        result["labels"][1:],
        ("4 rows", "9 rows", "2 rows", f"{len(_stub_sensitivity())} rows"),
        strict=True,
    ):
        assert f"({rows})" in label


def test_load_offsets_refuses_unsafe_or_incomplete_manifests(node: str, tmp_path: Path) -> None:
    variants = {
        "offsets": write_stub_export(tmp_path / "unsafe-offsets", unsafe="offsets"),
        "offset-overlap": write_stub_export(tmp_path / "unsafe-overlap", unsafe="offset-overlap"),
        "offset-trend": write_stub_export(tmp_path / "no-trend", drop="offset-trend"),
        "overlap-missing": write_stub_export(tmp_path / "no-overlap", drop="offset-overlap"),
        "sensitivity-missing": write_stub_export(
            tmp_path / "no-sensitivity", drop="offset-trend-sensitivity"
        ),
        "sensitivity-unsafe": write_stub_export(
            tmp_path / "unsafe-sensitivity", unsafe="offset-trend-sensitivity"
        ),
        "format": write_stub_export(tmp_path / "v2", format_version=2),
    }
    body = (
        "const dirs = "
        + json.dumps({name: str(path) for name, path in variants.items()})
        + r""";
const results = {};
for (const [name, dir] of Object.entries(dirs)) {
  const log = { calls: [], early: [], manifestDone: false };
  try {
    await O.loadOffsets(exportFetch(dir, log));
    results[name] = { ok: true, calls: log.calls.length, message: null };
  } catch (error) {
    results[name] = { ok: false, calls: log.calls.length, message: String(error.message) };
  }
}
out(results);
"""
    )
    results = run_js(node, tmp_path, body)
    for name, logical in (
        ("offsets", "offsets"),
        ("offset-overlap", "offset-overlap"),
        ("offset-trend", "offset-trend"),
        ("overlap-missing", "offset-overlap"),
        ("sensitivity-missing", "offset-trend-sensitivity"),
        ("sensitivity-unsafe", "offset-trend-sensitivity"),
    ):
        assert results[name]["ok"] is False, name
        assert results[name]["calls"] == 1, name
        assert logical in results[name]["message"], name
    assert results["format"]["ok"] is False
    assert results["format"]["calls"] == 1
    assert "format_version" in results["format"]["message"]
    assert "2" in results["format"]["message"]


def test_load_offsets_without_map_files_fetches_only_the_required_ones(
    node: str, tmp_path: Path
) -> None:
    export_dir = write_stub_export(tmp_path / "no-map", map_files=False)
    body = (
        LOAD
        + r"""
out({
  calls: log.calls.length,
  published: data.published,
  keys: Object.keys(data).sort(),
});
"""
    )
    result = run_js(node, tmp_path, body, export_dir)
    assert result["published"] is True
    assert result["calls"] == 5
    assert "sensitivity" in result["keys"]
    assert "points" not in result["keys"]
    assert "boundary" not in result["keys"]


def test_load_offsets_refuses_an_unsafe_map_file_name(node: str, tmp_path: Path) -> None:
    variants = {
        logical: write_stub_export(tmp_path / f"unsafe-{logical}", unsafe=logical)
        for logical in MAP_LOGICALS
    }
    body = (
        "const dirs = "
        + json.dumps({name: str(path) for name, path in variants.items()})
        + r""";
const results = {};
for (const [name, dir] of Object.entries(dirs)) {
  const log = { calls: [], early: [], manifestDone: false };
  try {
    await O.loadOffsets(exportFetch(dir, log));
    results[name] = { ok: true, calls: log.calls.length, message: null };
  } catch (error) {
    results[name] = { ok: false, calls: log.calls.length, message: String(error.message) };
  }
}
out(results);
"""
    )
    results = run_js(node, tmp_path, body)
    for logical in MAP_LOGICALS:
        assert results[logical]["ok"] is False, logical
        assert results[logical]["calls"] == 1, logical
        assert logical in results[logical]["message"], logical


def test_load_offsets_survives_a_map_file_that_fails_to_load(node: str, tmp_path: Path) -> None:
    export_dir = write_stub_export(tmp_path / "boundary-gone")
    (export_dir / STUB_BOUNDARY_NAME).unlink()
    body = (
        LOAD
        + r"""
out({
  published: data.published,
  boundary: data.boundary === undefined,
  hasBoundaryKey: "boundary" in data,
  points: data.points.features.length,
  offsets: data.offsets.features.length,
});
"""
    )
    result = run_js(node, tmp_path, body, export_dir)
    assert result["published"] is True
    assert result["boundary"] is True
    assert result["hasBoundaryKey"] is False
    assert result["points"] == 4
    assert result["offsets"] == 4


def test_load_offsets_still_fails_when_a_required_file_fails_to_load(
    node: str, tmp_path: Path
) -> None:
    export_dir = write_stub_export(tmp_path / "trend-gone")
    (export_dir / f"offset-trend-{STUB_HASH}.json").unlink()
    body = r"""
const log = { calls: [], early: [], manifestDone: false };
let message = null;
try {
  await O.loadOffsets(exportFetch(EXPORT_DIR, log));
} catch (error) {
  message = String(error.message);
}
out({ message });
"""
    result = run_js(node, tmp_path, body, export_dir)
    assert result["message"] is not None
    assert "404" in result["message"]


MAP_HELPERS_LOAD = (
    LOAD
    + r"""
const rings = O.boundaryRings(data.boundary);
function samePositions(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}
"""
)


def test_boundary_rings_take_exterior_rings_only(node: str, tmp_path: Path) -> None:
    body = r"""
const hole = [[1, 1], [1, 2], [2, 2], [2, 1], [1, 1]];
const outer = [[0, 0], [3, 0], [3, 3], [0, 3], [0, 0]];
const other = [[10, 10], [11, 10], [11, 11], [10, 11], [10, 10]];
const short = [[0, 0], [1, 0], [0, 0]];
const wrap = (...features) => ({ type: "FeatureCollection", features });
const feat = (geometry) => ({ type: "Feature", geometry, properties: {} });
out({
  polygon: O.boundaryRings(wrap(feat({ type: "Polygon", coordinates: [outer, hole] }))),
  multi: O.boundaryRings(
    wrap(feat({ type: "MultiPolygon", coordinates: [[outer, hole], [other]] }))
  ),
  two: O.boundaryRings(
    wrap(
      feat({ type: "Polygon", coordinates: [outer] }),
      feat({ type: "Polygon", coordinates: [other] })
    )
  ),
  nullGeometry: O.boundaryRings(wrap(feat(null))),
  point: O.boundaryRings(wrap(feat({ type: "Point", coordinates: [1, 2] }))),
  shortRing: O.boundaryRings(wrap(feat({ type: "Polygon", coordinates: [short] }))),
  junk: [
    O.boundaryRings(null),
    O.boundaryRings(undefined),
    O.boundaryRings("text"),
    O.boundaryRings(7),
    O.boundaryRings({}),
    O.boundaryRings({ features: "no" }),
  ],
  outer,
  other,
});
"""
    result = run_js(node, tmp_path, body)
    outer, other = result["outer"], result["other"]
    assert result["polygon"] == [outer]
    assert result["multi"] == [outer, other]
    assert result["two"] == [outer, other]
    assert result["nullGeometry"] == []
    assert result["point"] == []
    assert result["shortRing"] == []
    assert result["junk"] == [[], [], [], [], [], []]


def test_is_clockwise_reads_both_windings(node: str, tmp_path: Path) -> None:
    body = r"""
const ccw = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]];
out({ ccw: O.isClockwise(ccw), cw: O.isClockwise([...ccw].reverse()) });
"""
    result = run_js(node, tmp_path, body)
    assert result == {"ccw": False, "cw": True}


def test_ring_bounds_and_wa_extent_use_web_mercator(node: str, tmp_path: Path) -> None:
    body = (
        MAP_HELPERS_LOAD
        + r"""
const bounds = O.ringBounds(rings);
const R = 6378137;
const mx = (lon) => R * lon * Math.PI / 180;
const my = (lat) => R * Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
const extent = O.waExtent(bounds);
out({
  bounds,
  none: O.ringBounds([]),
  extent,
  expected: {
    xmin: mx(bounds.xmin), ymin: my(bounds.ymin), xmax: mx(bounds.xmax), ymax: my(bounds.ymax),
  },
  origin: O.mercator(0, 0),
  point: O.mercator(115, -32),
  pointExpected: [mx(115), my(-32)],
});
"""
    )
    result = run_js(node, tmp_path, body, write_stub_export(tmp_path / "stub"))
    assert result["bounds"] == {"xmin": 113, "ymin": -35, "xmax": 129, "ymax": -14}
    assert result["none"] is None
    extent = result["extent"]
    assert extent["type"] == "extent"
    assert extent["spatialReference"] == {"wkid": 3857}
    for key, value in result["expected"].items():
        assert extent[key] == pytest.approx(value, rel=1e-12), key
    assert result["origin"] == [0, pytest.approx(0, abs=1e-9)]
    assert result["point"] == pytest.approx(result["pointExpected"], rel=1e-12)


def test_fit_zoom_matches_the_resolution_formula(node: str, tmp_path: Path) -> None:
    body = (
        MAP_HELPERS_LOAD
        + r"""
const extent = O.waExtent(O.ringBounds(rings));
const resolution = Math.max((extent.xmax - extent.xmin) / 1000, (extent.ymax - extent.ymin) / 600);
out({
  zoom: O.fitZoom(extent, 1000, 600),
  expected: Math.log2(156543.03392804097 / resolution),
  narrow: O.fitZoom(extent, 100, 600),
});
"""
    )
    result = run_js(node, tmp_path, body, write_stub_export(tmp_path / "stub"))
    assert result["zoom"] == pytest.approx(result["expected"], rel=1e-12)
    assert result["narrow"] < result["zoom"]


def test_mask_polygon_is_a_clockwise_frame_with_counter_clockwise_holes(
    node: str, tmp_path: Path
) -> None:
    body = (
        MAP_HELPERS_LOAD
        + r"""
const before = JSON.stringify(rings);
const mask = O.maskPolygon(rings);
const border = O.borderGeometry(rings);
out({
  ringCount: rings.length,
  mask,
  clockwise: mask.rings.map((ring) => O.isClockwise(ring)),
  closed: mask.rings.map((ring) => samePositions(ring[0], ring[ring.length - 1])),
  outerBounds: O.ringBounds([mask.rings[0]]),
  waBounds: O.ringBounds(rings),
  unchanged: JSON.stringify(rings) === before,
  none: O.maskPolygon([]),
  noneBorder: O.borderGeometry([]),
  border,
  swatch: O.maskSymbol(),
  line: O.borderSymbol(),
});
"""
    )
    result = run_js(node, tmp_path, body, write_stub_export(tmp_path / "stub"))
    mask = result["mask"]
    assert result["ringCount"] == 2
    assert mask["type"] == "polygon"
    assert mask["spatialReference"] == {"wkid": 4326}
    assert len(mask["rings"]) == 1 + 2
    assert result["clockwise"] == [True, False, False]
    assert all(result["closed"])
    assert len(mask["rings"][0]) == 5
    outer, wa = result["outerBounds"], result["waBounds"]
    assert outer["xmin"] < wa["xmin"]
    assert outer["xmax"] > wa["xmax"]
    assert outer["ymin"] < wa["ymin"]
    assert outer["ymax"] > wa["ymax"]
    assert -180 <= outer["xmin"] and outer["xmax"] <= 180
    assert -85 <= outer["ymin"] and outer["ymax"] <= 85
    assert result["unchanged"] is True
    assert result["none"] is None
    assert result["noneBorder"] is None
    assert result["border"]["type"] == "polyline"
    assert len(result["border"]["paths"]) == result["ringCount"]
    assert result["border"]["spatialReference"] == {"wkid": 4326}
    assert result["swatch"] == {
        "type": "simple-fill",
        "color": [245, 245, 245, 0.9],
        "outline": None,
    }
    assert result["line"] == {"type": "simple-line", "color": [90, 90, 90, 1], "width": "1px"}


def test_point_renderer_uses_the_trend_colours(node: str, tmp_path: Path) -> None:
    body = r"""
const renderer = O.pointRenderer();
out({
  renderer,
  colours: O.TREND_COLOURS,
  outlines: O.TREND_OUTLINES,
  alpha: O.TREND_FILL_ALPHA,
  classes: O.TREND_CLASSES,
  maxScale: O.POINTS_MAX_SCALE,
});
"""
    result = run_js(node, tmp_path, body)
    renderer = result["renderer"]
    assert renderer["type"] == "unique-value"
    assert renderer["field"] == "trend_class"
    assert renderer["defaultLabel"] == "Other"
    infos = renderer["uniqueValueInfos"]
    assert [info["value"] for info in infos] == list(result["classes"])
    for info in infos:
        symbol = info["symbol"]
        assert symbol["type"] == "simple-marker"
        assert symbol["style"] == "circle"
        assert symbol["size"] == "8px"
        cls = info["value"]
        if cls == "not_tested":
            assert symbol["color"] == [*result["colours"][cls], 0]
            assert symbol["outline"] == {
                "type": "simple-line",
                "color": [*result["colours"][cls], 1],
                "width": 1.5,
            }
        else:
            assert symbol["color"] == [*result["colours"][cls], 0.9]
            assert symbol["outline"]["width"] == 0.75
            expected = (
                [*result["outlines"][cls], 1] if cls == "no_clear_trend" else [255, 255, 255, 0.9]
            )
            assert symbol["outline"]["color"] == expected, cls
    assert result["alpha"] == 0.9
    default = renderer["defaultSymbol"]
    assert default == renderer["uniqueValueInfos"][3]["symbol"]
    zoom_11 = 591657527.591555 / 2**11
    assert result["maxScale"] == pytest.approx(zoom_11, rel=0.01)
    assert 591657527.591555 / 2**12 < result["maxScale"] < 591657527.591555 / 2**10


def test_data_file_url_accepts_bare_names_only(node: str, tmp_path: Path) -> None:
    body = r"""
const bad = [
  { file: "../a.json" },
  { file: "a/b.json" },
  { file: ".hidden" },
  { file: "" },
  { file: "a\\b.json" },
  { file: "https://evil.example/x.json" },
  {},
  null,
];
const messages = [];
for (const entry of bad) {
  try {
    O.dataFileUrl("x", entry);
    messages.push(null);
  } catch (error) {
    messages.push(String(error.message));
  }
}
out({ good: O.dataFileUrl("x", { file: "offsets-0123abcd.geojson" }), messages });
"""
    result = run_js(node, tmp_path, body)
    assert result["good"] == "data/offsets-0123abcd.geojson"
    assert len(result["messages"]) == 8
    for message in result["messages"]:
        assert message is not None
        assert "x" in message


def test_manifest_without_offsets_is_not_published(node: str, tmp_path: Path) -> None:
    export_dir = write_stub_export(tmp_path / "none", published=False)
    body = r"""
const log = { calls: [], early: [], manifestDone: false };
const data = await O.loadOffsets(exportFetch(EXPORT_DIR, log));
out({ published: data.published, keys: Object.keys(data), calls: log.calls.length });
"""
    result = run_js(node, tmp_path, body, export_dir)
    assert result["published"] is False
    assert "offsets" not in result["keys"]
    assert result["calls"] == 1


PAGE_HARNESS = r"""
const quietConsole = { log() {}, info() {}, warn() {}, error() {} };

function newRecord() {
  const graphics = {};
  return {
    imports: [], layers: [], graphicsLayers: [], maps: [], mapInstances: [], views: [],
    viewInstances: [], contextLayers: [], basemapChanges: [],
    mutations: [], goTo: 0, goToTargets: [], hits: [], hitResults: () => [],
    highlights: [], queries: [],
    graphicFor(id) {
      if (!graphics[id]) {
        graphics[id] = {
          attributes: { offset_id: id },
          geometry: { type: "polygon", offsetId: id },
        };
      }
      return graphics[id];
    },
  };
}

function fakeSdk(record, basemapFails) {
  const esriConfig = {};
  const layerViews = new Map();
  class FakeLayer {
    constructor(props) {
      Object.assign(this, props);
      this.fullExtent = {};
      record.layers.push(this);
    }
    when() {
      return Promise.resolve(this);
    }
    queryFeatures(query) {
      record.queries.push(query);
      const match = /^offset_id = '((?:[^']|'')*)'$/.exec(query.where);
      const id = match ? match[1].split("''").join("'") : null;
      return Promise.resolve({ features: id === null ? [] : [record.graphicFor(id)] });
    }
  }
  class FakeGraphic {
    constructor(props) {
      Object.assign(this, props);
    }
  }
  class FakeGraphicsLayer {
    constructor(props) {
      Object.assign(this, props);
      this.graphics = props.graphics || [];
      record.graphicsLayers.push(this);
    }
  }
  // Context layers (MapImageLayer, WMSLayer): record the props as given, `visible` included.
  class FakeContextLayer {
    constructor(props) {
      Object.assign(this, props);
      record.contextLayers.push(this);
    }
  }
  class FakeMapImageLayer extends FakeContextLayer {}
  class FakeWMSLayer extends FakeContextLayer {}
  const fakeBasemap = (id) =>
    typeof id !== "string"
      ? null
      : {
          id,
          baseLayers: [{ loadStatus: basemapFails ? "failed" : "loaded" }],
          referenceLayers: [],
          loadAll: () =>
            basemapFails ? Promise.reject(new Error("Invalid token")) : Promise.resolve(),
        };
  class FakeMap {
    constructor(props) {
      this.layers = props.layers;
      record.maps.push({ basemapId: props.basemap, layers: props.layers.slice() });
      record.mapInstances.push(this);
      this._basemap = fakeBasemap(props.basemap);
    }
    // Like the SDK, assigning a string id builds the basemap from that style.
    get basemap() {
      return this._basemap;
    }
    set basemap(value) {
      if (typeof value === "string") record.basemapChanges.push(value);
      this._basemap = fakeBasemap(value);
    }
    add() { record.mutations.push("add"); }
    remove() { record.mutations.push("remove"); }
    removeAll() { record.mutations.push("removeAll"); }
    removeMany() { record.mutations.push("removeMany"); }
  }
  class FakeView {
    constructor(props) {
      Object.assign(this, props);
      this.handlers = {};
      this.listeners = {};
      record.views.push(props);
      record.viewInstances.push(this);
    }
    on(name, fn) {
      this.handlers[name] = fn;
      (this.listeners[name] = this.listeners[name] || []).push(fn);
      return { remove() {} };
    }
    goTo(target) {
      record.goTo += 1;
      record.goToTargets.push(target);
      return Promise.resolve();
    }
    hitTest(event, options) {
      record.hits.push({ event, options });
      return Promise.resolve({ results: record.hitResults(this) });
    }
    whenLayerView(layer) {
      if (!layerViews.has(layer)) {
        layerViews.set(layer, {
          layer,
          highlight(target) {
            const handle = {
              layer,
              target,
              removed: false,
              remove() {
                this.removed = true;
              },
            };
            record.highlights.push(handle);
            return handle;
          },
        });
      }
      return Promise.resolve(layerViews.get(layer));
    }
  }
  return {
    esriConfig,
    import: async (specs) => {
      const found = [];
      for (const spec of specs) {
        record.imports.push(spec);
        if (spec === "@arcgis/core/config.js") found.push(esriConfig);
        else if (spec === "@arcgis/core/Map.js") found.push(FakeMap);
        else if (spec === "@arcgis/core/views/MapView.js") found.push(FakeView);
        else if (spec === "@arcgis/core/layers/GeoJSONLayer.js") found.push(FakeLayer);
        else if (spec === "@arcgis/core/layers/GraphicsLayer.js") found.push(FakeGraphicsLayer);
        else if (spec === "@arcgis/core/Graphic.js") found.push(FakeGraphic);
        else if (spec === "@arcgis/core/layers/MapImageLayer.js") found.push(FakeMapImageLayer);
        else if (spec === "@arcgis/core/layers/WMSLayer.js") found.push(FakeWMSLayer);
        else throw new Error("unexpected module " + spec);
      }
      return found;
    },
  };
}

async function runPage({
  hostname = "offsets.example",
  apiKey,
  withSdk = true,
  basemapFails = true,
  exportDir = EXPORT_DIR,
  narrow,
  mapSize,
} = {}) {
  const record = newRecord();
  const log = { calls: [], early: [], manifestDone: false };
  const doc = offsetsDocument(PAGE_IDS);
  // The page ships this control hidden; the script un-hides it only when there is a key.
  doc.elements["basemap-control"].hidden = true;
  const sandbox = {
    console: quietConsole,
    setTimeout: (fn) => setImmediate(fn),
    clearTimeout() {},
    Blob,
    URL,
    document: doc,
    location: { hostname },
    fetch: exportFetch(exportDir, log),
  };
  sandbox.window = sandbox;
  if (typeof narrow === "boolean") {
    sandbox.matchMedia = (query) => {
      record.mediaQueries = (record.mediaQueries || []).concat([query]);
      return { matches: narrow };
    };
  }
  if (withSdk) sandbox.$arcgis = fakeSdk(record, basemapFails);
  if (mapSize) {
    doc.elements.map.clientWidth = mapSize.w;
    doc.elements.map.clientHeight = mapSize.h;
  }
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(SITE, "config.js"), "utf8"), sandbox, {
    filename: "config.js",
  });
  if (apiKey !== undefined) sandbox.ACCU_TRACKER_CONFIG = { arcgisApiKey: apiKey };
  vm.runInContext(fs.readFileSync(path.join(SITE, "offsets.js"), "utf8"), sandbox, {
    filename: "offsets.js",
  });
  const status = await sandbox.AccuOffsetsApp.ready;
  for (let i = 0; i < 5; i += 1) await tick();
  return { status, record, log, doc, sdk: sandbox.$arcgis };
}

function notice(doc, id) {
  return { hidden: doc.elements[id].hidden, text: doc.elements[id].textContent };
}
"""


def test_page_without_offsets_shows_the_not_published_message_and_fetches_nothing_else(
    node: str, tmp_path: Path
) -> None:
    export_dir = write_stub_export(tmp_path / "none", published=False)
    body = (
        PAGE_HARNESS
        + "const run = await runPage({ exportDir: "
        + json.dumps(str(export_dir))
        + r""" });
out({
  status: run.status,
  calls: run.log.calls,
  notice: notice(run.doc, "offsets-notice"),
  content: notice(run.doc, "offsets-content"),
  error: notice(run.doc, "data-error"),
  message: O.NOT_PUBLISHED_MESSAGE,
  imports: run.record.imports,
  layers: run.record.layers.length,
});
"""
    )
    result = run_js(node, tmp_path, body)
    assert result["status"] == "not-published"
    assert result["calls"] == [{"url": "data/manifest.json", "cache": "no-cache"}]
    assert result["notice"]["hidden"] is False
    assert result["notice"]["text"] == result["message"]
    assert "not published yet" in result["message"]
    assert result["content"]["hidden"] is True
    assert result["error"]["hidden"] is True
    assert result["imports"] == []
    assert result["layers"] == 0


def test_layer_collection_and_renderer(node: str, tmp_path: Path) -> None:
    body = r"""
const geometry = { type: "Polygon", coordinates: [] };
const collection = {
  type: "FeatureCollection",
  features: [
    {
      type: "Feature",
      geometry,
      properties: { offset_id: 12, trend_class: "rising", slope_per_year: 1 },
    },
    { type: "Feature", geometry: null, properties: { offset_id: "3", trend_class: "sideways" } },
    { type: "Feature", geometry: null, properties: { offset_id: "4", trend_class: null } },
  ],
};
const layer = O.layerCollection(collection);
const renderer = O.trendRenderer();
out({
  type: layer.type,
  keys: layer.features.map((f) => Object.keys(f.properties).sort()),
  ids: layer.features.map((f) => f.properties.offset_id),
  classes: layer.features.map((f) => f.properties.trend_class),
  sameGeometry: layer.features[0].geometry === geometry,
  field: renderer.field,
  values: renderer.uniqueValueInfos.map((i) => i.value),
  labels: renderer.uniqueValueInfos.map((i) => i.label),
  colours: renderer.uniqueValueInfos.map((i) => i.symbol.color),
  outlines: renderer.uniqueValueInfos.map((i) => i.symbol.outline),
  defaultSymbol: renderer.defaultSymbol,
  rgb: O.TREND_COLOURS,
  edge: O.TREND_OUTLINES,
});
"""
    result = run_js(node, tmp_path, body)
    assert result["type"] == "FeatureCollection"
    assert result["keys"] == [["offset_id", "trend_class"]] * 3
    assert result["ids"] == ["12", "3", "4"]
    assert result["classes"] == ["rising", "not_tested", "not_tested"]
    assert result["sameGeometry"] is True
    assert result["field"] == "trend_class"
    assert result["values"] == list(TREND_CLASSES)
    assert result["labels"] == ["Rising", "Falling", "No clear trend", "Not tested"]
    assert [colour[3] for colour in result["colours"]] == [0.9, 0.9, 0.9, 0]
    assert [colour[:3] for colour in result["colours"]] == [
        result["rgb"][cls] for cls in TREND_CLASSES
    ]
    assert len({tuple(colour) for colour in result["colours"]}) == 4
    for cls, outline in zip(TREND_CLASSES, result["outlines"], strict=True):
        assert outline == {
            "type": "simple-line",
            "color": [*result["edge"][cls], 1],
            "width": 1,
        }, cls
    default = result["defaultSymbol"]
    assert default["color"] == result["colours"][3]
    assert default["outline"] == result["outlines"][3]


def test_legend_rule_states_the_test_and_the_minimum_years(node: str, tmp_path: Path) -> None:
    body = r"""
const doc = offsetsDocument(PAGE_IDS);
const filled = O.renderLegendRule(doc);
out({
  rule: O.legendRule(),
  filled,
  text: doc.elements["legend-rule"].textContent,
  missing: O.renderLegendRule({ getElementById: () => null }),
});
"""
    result = run_js(node, tmp_path, body)
    rule = result["rule"]
    assert rule.startswith("Trend class rule:")
    assert "Mann-Kendall" in rule
    assert "p < 0.10" in rule
    assert "at least 4 fitted years" in rule
    assert "Theil-Sen" in rule
    assert result["filled"] is True
    assert result["text"] == rule
    assert result["missing"] is False


def test_sensitivity_tables_are_built_from_the_rows(node: str, tmp_path: Path) -> None:
    body = r"""
const stub = JSON.parse(fs.readFileSync(
  path.join(EXPORT_DIR, "offset-trend-sensitivity-" + HASH + ".json"), "utf8"));
const shuffled = stub.slice().reverse();
const partial = [
  { method: "mann_kendall", parameter: 0.2, trend_class: "rising", offset_count: 3 },
  { method: "mann_kendall", parameter: 0.05, trend_class: "falling", offset_count: 2 },
  { method: "unknown_method", parameter: 1, trend_class: "rising", offset_count: 9 },
];
out({
  tables: O.sensitivityTables(stub),
  reversed: O.sensitivityTables(shuffled),
  partial: O.sensitivityTables(partial),
  empty: O.sensitivityTables([]),
  nothing: O.sensitivityTables(undefined),
});
""".replace("HASH", json.dumps(STUB_HASH))
    stub_dir = tmp_path / "stub"
    write_stub_export(stub_dir)
    result = run_js(node, tmp_path, body, stub_dir)
    mk, slope = result["tables"]
    assert mk["method"] == "mann_kendall"
    assert slope["method"] == "slope_cutoff"
    assert [c["label"] for c in mk["columns"]] == [
        "Rising",
        "Falling",
        "No clear trend",
        "Not tested",
    ]
    assert [c["key"] for c in mk["columns"]] == list(MK_CLASSES)
    assert [c["label"] for c in slope["columns"]] == ["Rising", "Falling", "Flat", "None"]
    assert [c["key"] for c in slope["columns"]] == list(SLOPE_CLASSES)
    assert [r["label"] for r in mk["rows"]] == ["p < 0.05", "p < 0.10", "p < 0.20"]
    assert [r["label"] for r in slope["rows"]] == [
        "cut-off 0.003",
        "cut-off 0.005",
        "cut-off 0.0075",
        "cut-off 0.01",
    ]
    for table, classes, expected in (
        (mk, MK_CLASSES, STUB_MK_COUNTS),
        (slope, SLOPE_CLASSES, STUB_SLOPE_COUNTS),
    ):
        assert "title" in table
        for row, (parameter, counts) in zip(table["rows"], expected.items(), strict=True):
            assert row["parameter"] == parameter
            assert [row["counts"][c] for c in classes] == list(counts)
    assert result["reversed"] == result["tables"]
    partial_mk = result["partial"]
    assert [t["method"] for t in partial_mk] == ["mann_kendall"]
    assert [r["label"] for r in partial_mk[0]["rows"]] == ["p < 0.05", "p < 0.20"]
    assert partial_mk[0]["rows"][0]["counts"] == {
        "rising": 0,
        "falling": 2,
        "no_clear_trend": 0,
        "not_tested": 0,
    }
    assert partial_mk[0]["rows"][1]["counts"]["rising"] == 3
    assert result["empty"] == []
    assert result["nothing"] == []


def test_render_sensitivity_builds_two_accessible_tables(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + r"""
function cells(tr) {
  return tr.children.map((c) => ({
    tag: c.tagName,
    scope: c.attributes.scope || null,
    text: textOf(c).trim(),
  }));
}
function describe(wrap) {
  const table = wrap.children[0];
  const caption = table.children.find((c) => c.tagName === "caption");
  const thead = table.children.find((c) => c.tagName === "thead");
  const tbody = table.children.find((c) => c.tagName === "tbody");
  return {
    wrapTag: wrap.tagName,
    wrapClass: wrap.attributes.class,
    tableTag: table.tagName,
    caption: caption ? textOf(caption).trim() : null,
    head: cells(thead.children[0]),
    body: tbody.children.map(cells),
  };
}
const doc = offsetsDocument(PAGE_IDS);
const filled = O.renderSensitivity(doc, data.sensitivity);
const container = doc.elements.sensitivity;
const emptyDoc = offsetsDocument(PAGE_IDS);
O.renderSensitivity(emptyDoc, []);
out({
  filled,
  tables: container.children.map(describe),
  empty: emptyDoc.elements.sensitivity.children.map((c) => ({
    tag: c.tagName,
    text: c.textContent,
  })),
  missing: O.renderSensitivity({ getElementById: () => null }, []),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["filled"] is True
    mk, slope = result["tables"]
    for table in (mk, slope):
        assert table["wrapTag"] == "div"
        assert table["wrapClass"] == "table-wrap"
        assert table["tableTag"] == "table"
        assert table["caption"]
        assert all(cell["tag"] == "th" and cell["scope"] == "col" for cell in table["head"])
        for row in table["body"]:
            assert row[0]["tag"] == "th"
            assert row[0]["scope"] == "row"
            assert all(cell["tag"] == "td" for cell in row[1:])
    assert [c["text"] for c in mk["head"][1:]] == [
        "Rising",
        "Falling",
        "No clear trend",
        "Not tested",
    ]
    assert [c["text"] for c in slope["head"][1:]] == ["Rising", "Falling", "Flat", "None"]
    assert [row[0]["text"] for row in mk["body"]] == ["p < 0.05", "p < 0.10", "p < 0.20"]
    assert [row[0]["text"] for row in slope["body"]][1] == "cut-off 0.005"
    for row, counts in zip(mk["body"], STUB_MK_COUNTS.values(), strict=True):
        assert [cell["text"] for cell in row[1:]] == [str(n) for n in counts]
    for row, counts in zip(slope["body"], STUB_SLOPE_COUNTS.values(), strict=True):
        assert [cell["text"] for cell in row[1:]] == [str(n) for n in counts]
    # The 0.10 row is the page's own classification: one offset in each stub class.
    assert [cell["text"] for cell in mk["body"][1][1:]] == ["1", "1", "1", "1"]
    assert result["empty"] == [{"tag": "p", "text": "No sensitivity figures were published."}]
    assert result["missing"] is False


def test_full_page_fills_the_legend_rule_and_the_sensitivity_tables(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage();
const { doc } = run;
const sens = doc.elements.sensitivity;
out({
  status: run.status,
  rule: doc.elements["legend-rule"].textContent,
  tables: sens.children.map((wrap) => wrap.children[0].tagName),
  cells: sens.children.map((wrap) =>
    wrap.children[0].children.find((c) => c.tagName === "tbody").children.map((tr) =>
      tr.children.slice(1).map((td) => td.textContent))),
  urls: run.log.calls.map((call) => call.url),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["rule"].startswith("Trend class rule:")
    assert "Mann-Kendall" in result["rule"]
    assert result["tables"] == ["table", "table"]
    mk_cells, slope_cells = result["cells"]
    assert mk_cells[1] == ["1", "1", "1", "1"]
    assert mk_cells[0] == [str(n) for n in STUB_MK_COUNTS[0.05]]
    assert slope_cells[3] == [str(n) for n in STUB_SLOPE_COUNTS[0.01]]
    assert f"data/offset-trend-sensitivity-{STUB_HASH}.json" in result["urls"]


def test_offsets_page_has_the_legend_rule_and_sensitivity_containers() -> None:
    by_id = {
        attrs["id"]: (tag, attrs) for tag, attrs in parse("offsets.html").tags if attrs.get("id")
    }
    assert by_id["legend-rule"][0] == "p"
    assert by_id["sensitivity"][0] == "div"
    html = site_text("offsets.html")
    assert html.index('id="legend"') < html.index('id="legend-rule"')
    assert html.index('id="legend-rule"') < html.index('id="offsets-summary"')
    assert "Method: how the trend classes move with the settings" in html
    assert html.index('id="sensitivity"') < html.index("Data and coordinate systems")


def test_legend_names_four_classes_with_counts(node: str, tmp_path: Path) -> None:
    body = r"""
const items = O.legendItems({ rising: 1, no_clear_trend: 2 });
const doc = offsetsDocument(PAGE_IDS);
const filled = O.renderLegend(doc, { rising: 1, no_clear_trend: 2 });
const lis = doc.elements.legend.children;
out({
  classes: items.map((i) => i.cls),
  labels: items.map((i) => i.label),
  filled,
  liCount: lis.length,
  swatches: lis.map((li) => li.children[0].attributes.class),
  missing: O.renderLegend({ getElementById: () => null }, {}),
});
"""
    result = run_js(node, tmp_path, body)
    assert result["classes"] == list(TREND_CLASSES)
    labels = result["labels"]
    for label, start in zip(
        labels, ("Rising", "Falling", "No clear trend", "Not tested"), strict=True
    ):
        assert label.startswith(start)
    assert "0.10" in labels[0]
    assert "0.10" in labels[1]
    assert "0.10" in labels[2]
    assert "Mann-Kendall" in labels[0]
    assert "4 fitted years" in labels[2]
    assert "4 fitted years" in labels[3]
    assert not any("0.005" in label for label in labels)
    assert labels[0].endswith("1 offset")
    assert labels[1].endswith("0 offsets")
    assert labels[2].endswith("2 offsets")
    assert labels[3].endswith("0 offsets")
    assert result["filled"] is True
    assert result["liCount"] == 4
    assert result["swatches"] == [f"swatch swatch-offset-{cls}" for cls in TREND_CLASSES]
    assert result["missing"] is False


def test_sort_rows(node: str, tmp_path: Path) -> None:
    body = r"""
const rows = [
  { offset_id: "12", computed_area_ha: 5, trend_class: "falling" },
  { offset_id: "3", computed_area_ha: 5, trend_class: "rising" },
  { offset_id: "100", computed_area_ha: null, trend_class: "not_tested" },
  { offset_id: "7", computed_area_ha: 1, trend_class: "no_clear_trend" },
];
const ids = (list) => list.map((r) => r.offset_id);
out({
  idAsc: ids(O.sortRows(rows, "offset_id", "ascending")),
  idDesc: ids(O.sortRows(rows, "offset_id", "descending")),
  areaAsc: ids(O.sortRows(rows, "computed_area_ha", "ascending")),
  areaDesc: ids(O.sortRows(rows, "computed_area_ha", "descending")),
  trendAsc: ids(O.sortRows(rows, "trend_class", "ascending")),
  original: ids(rows),
});
"""
    result = run_js(node, tmp_path, body)
    assert result["idAsc"] == ["3", "7", "12", "100"]
    assert result["idDesc"] == ["100", "12", "7", "3"]
    assert result["areaAsc"] == ["7", "3", "12", "100"]
    assert result["areaDesc"] == ["3", "12", "7", "100"]
    assert result["trendAsc"] == ["3", "12", "7", "100"]
    assert result["original"] == ["12", "3", "100", "7"]


def test_offsets_table_sorts_on_header_click_and_selects_on_id_click(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
const sortState = () => headerCells(doc, "offsets-table").map((th) => th.attributes["aria-sort"]);
const order = () => rowTexts(doc, "offsets-table").map((cells) => cells[0]);
const initial = { sort: sortState(), order: order(), state: page.state() };
const computedButton = () => headerCells(doc, "offsets-table")[4].children[0];
fire(computedButton(), "click");
const first = { sort: sortState(), order: order() };
fire(computedButton(), "click");
const second = { sort: sortState(), order: order() };
const idButton = bodyRows(doc, "offsets-table")
  .map((tr) => tr.children[0].children[0])
  .find((button) => cellText(button) === "12");
fire(idButton, "click");
const classes = bodyRows(doc, "offsets-table").map(
  (tr) => [cellText(tr.children[0]), tr.attributes.class]
);
out({ initial, first, second, classes, state: page.state() });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["initial"]["order"] == ["3", "7", "12", "100"]
    assert result["initial"]["sort"] == ["ascending"] + ["none"] * 7
    assert result["initial"]["state"] == {
        "sortKey": "offset_id",
        "sortDirection": "ascending",
        "selectedId": None,
    }
    assert result["first"]["order"] == ["3", "7", "12", "100"]
    assert result["first"]["sort"][4] == "ascending"
    assert result["first"]["sort"][0] == "none"
    assert result["second"]["order"] == ["100", "12", "7", "3"]
    assert result["second"]["sort"][4] == "descending"
    assert result["state"]["selectedId"] == "12"
    assert result["state"]["sortKey"] == "computed_area_ha"
    assert {offset_id: cls for offset_id, cls in result["classes"]} == {
        "12": "selected",
        "3": "",
        "100": "",
        "7": "",
    }


def test_select_shows_properties_and_ndvi_by_year(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
const first = page.select("12");
const detail12 = textOf(doc.elements["offset-detail"]);
const hint = doc.elements["detail-hint"].hidden;
const years = rowTexts(doc, "offset-ndvi-table").map((cells) => cells[0]);
const ndvi = rowTexts(doc, "offset-ndvi-table")[0];
const second = page.select("3");
const detail3 = textOf(doc.elements["offset-detail"]);
const rows3 = rowTexts(doc, "offset-ndvi-table");
const unknown = page.select("nope");
out({ first, detail12, hint, years, ndvi, second, detail3, rows3, unknown, state: page.state() });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["first"] is True
    assert result["hint"] is True
    for needle in ("12", "Rising", "+0.0120", " ha", "Swan Coastal Plain", "2015"):
        assert needle in result["detail12"], needle
    for needle in ("Mann-Kendall p-value", "0.004", "Fitted years"):
        assert needle in result["detail12"], needle
    assert result["years"] == ["2017", "2018", "2019", "2020"]
    assert len(result["ndvi"]) == 5
    assert result["second"] is True
    assert result["rows3"] == [["No NDVI measured for this offset."]]
    assert "Yes" in result["detail3"]
    assert "Not known" not in result["detail3"]
    assert "not recorded" in result["detail3"]
    assert result["unknown"] is False
    assert result["state"]["selectedId"] == "3"


def test_detail_panel_compares_the_offset_with_its_surroundings(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
function surroundingsRow(id) {
  page.select(id);
  const groups = doc.elements["offset-detail"].children;
  const label = "Compared with surroundings (500 m ring)";
  const group = groups.find((g) => cellText(g.children[0]) === label);
  return group ? cellText(group.children[1]) : null;
}
const byClass = {};
for (const id of ["12", "100", "7", "3"]) byClass[id] = surroundingsRow(id);
const props = data.offsets.features.find((f) => String(f.properties.offset_id) === "3").properties;
const byReason = {};
for (const reason of ["ring_mostly_water", "too_few_years", "no_ring"]) {
  props.surroundings_reason = reason;
  byReason[reason] = surroundingsRow("3");
}
delete props.surroundings_class;
delete props.surroundings_reason;
const missing = surroundingsRow("3");
out({ byClass, byReason, missing });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["byClass"] == {
        "12": "Greener than its surroundings: the site rose and its surroundings fell",
        "100": "Browner than its surroundings: the site fell and its surroundings rose",
        "7": "No clear difference from its surroundings",
        "3": "Not compared: no ring was measured",
    }
    assert result["byReason"] == {
        "ring_mostly_water": "Not compared: the ring is mostly water or sea",
        "too_few_years": "Not compared: fewer than 4 years with both measured",
        "no_ring": "Not compared: no ring was measured",
    }
    assert result["missing"] == "Not compared: no ring was measured"


def test_ndvi_table_has_a_surroundings_column(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
page.select("12");
const header = headerCells(doc, "offset-ndvi-table").map(cellText);
const filled = rowTexts(doc, "offset-ndvi-table");
data.trend.find((r) => String(r.offset_id) === "12" && r.year === 2018).ring_ndvi_median = null;
page.select("3");
page.select("12");
const withNull = rowTexts(doc, "offset-ndvi-table");
out({ header, filled, withNull });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["header"] == [
        "Year",
        "NDVI median",
        "Surroundings NDVI",
        "Valid fraction",
        "Observations",
    ]
    assert [row[2] for row in result["filled"]] == ["0.35"] * 4
    assert [row[2] for row in result["withNull"]] == ["0.35", "", "0.35", "0.35"]


def test_overlap_table_formats_shares_and_escapes_names(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
O.renderPage(doc, data);
const tags = [];
for (const el of Object.values(doc.elements)) allTags(el, tags);
out({
  rows: rowTexts(doc, "overlap-table"),
  tags,
  zero: O.formatShare(0),
  none: O.formatShare(null),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    rows = result["rows"]
    assert len(rows) == 2
    flat = [cell for row in rows for cell in row]
    for needle in ("12.50%", "<0.01%", "Not known", "Yes", "No", "1.25"):
        assert needle in flat, needle
    assert "<b>Name</b>" in flat
    assert "b" not in result["tags"]
    assert result["zero"] == "0.00%"
    assert result["none"] == "n/a"


def test_crs_note_names_every_crs(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        LOAD
        + r"""
out({ note: O.crsNote(data.manifest), empty: O.crsNote({}) });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    for needle in (
        "EPSG:7844",
        "EPSG:4326",
        "EPSG:3577",
        "EPSG:3857",
        "0.0001 degree",
        "in ha",
        STUB_TRANSFORMATION,
        STUB_AS_OF,
        "10 metre",
    ):
        assert needle in result["note"], needle
    assert "not recorded" in result["empty"]


def test_formatters(node: str, tmp_path: Path) -> None:
    body = r"""
out({
  slope: [O.formatSlope(0.012), O.formatSlope(-0.02), O.formatSlope(0), O.formatSlope(null)],
  share: [O.formatShare(0.125), O.formatShare(0.00001), O.formatShare(1)],
  hectares: [O.formatHectares(1234.5), O.formatHectares(null)],
  yesNo: [O.yesNo(true), O.yesNo(false), O.yesNo(null), O.yesNo(undefined)],
  recorded: [O.recorded(null), O.recorded(""), O.recorded(2015)],
  number: [O.formatNumber(1234), O.formatNumber(null), O.formatNumber(NaN)],
});
"""
    result = run_js(node, tmp_path, body)
    assert result["slope"] == ["+0.0120", "-0.0200", "+0.0000", "n/a"]
    assert result["share"] == ["12.50%", "<0.01%", "100.00%"]
    assert result["hectares"] == ["1,234.50", "n/a"]
    assert result["yesNo"] == ["Yes", "No", "Not known", "Not known"]
    assert result["recorded"] == ["not recorded", "not recorded", 2015]
    assert result["number"] == ["1,234", "n/a", "n/a"]


# Node checks of the whole page under a vm with a fake SDK


def test_page_adds_the_offsets_layer_without_a_key(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + r"""
const run = await runPage();
const { record, doc } = run;
const layer = record.layers[0];
out({
  status: run.status,
  first: run.log.calls[0],
  early: run.log.early,
  imports: record.imports,
  specs: O.SDK_MODULES,
  maps: record.maps.length,
  basemapId: record.maps[0].basemapId,
  layerCount: record.layers.length,
  graphicsLayerCount: record.graphicsLayers.length,
  mapLayers: record.maps[0].layers.length,
  mapLayerIsLayer: record.maps[0].layers[5] === layer,
  polygonIsFirst: layer.title === "WA offsets",
  url: layer.url.slice(0, 5),
  field: layer.renderer.field,
  popupEnabled: layer.popupEnabled,
  copyright: layer.copyright,
  view: {
    container: record.views[0].container,
    wkid: record.views[0].spatialReference.wkid,
    zoom: record.views[0].zoom === undefined ? null : record.views[0].zoom,
    hasExtent: record.views[0].extent !== undefined,
    hasConstraints: record.views[0].constraints !== undefined,
  },
  views: record.views.length,
  keySet: "apiKey" in run.sdk.esriConfig,
  basemapNotice: notice(doc, "basemap-notice"),
  noKey: O.BASEMAP_NOTICES["no-key"],
  mapNotice: notice(doc, "map-notice"),
  goTo: record.goTo,
  offsetRows: bodyRows(doc, "offsets-table").length,
  overlapRows: bodyRows(doc, "overlap-table").length,
  asOf: doc.elements["offsets-as-of"].textContent,
  imageryYears: doc.elements["imagery-years"].textContent,
  dataFiles: doc.elements["data-files"].children.map((li) => [
    li.children[0].getAttribute("href"),
    li.children[0].textContent,
  ]),
  zoomHidden: doc.elements["zoom-to-site"].hidden,
  chartHidden: doc.elements["offset-chart"].hidden,
  summary: doc.elements["offsets-summary"].textContent,
  mutations: record.mutations,
  highlights: record.highlights.length,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["status"] == "map"
    assert result["highlights"] == 0
    assert result["first"] == {"url": "data/manifest.json", "cache": "no-cache"}
    assert result["early"] == []
    assert result["imports"] == result["specs"]
    assert len(result["imports"]) == 8
    assert result["maps"] == 1
    assert result["basemapId"] is None
    assert result["layerCount"] == 2
    assert result["graphicsLayerCount"] == 2
    assert result["mapLayers"] == 7
    assert result["mapLayerIsLayer"] is True
    assert result["polygonIsFirst"] is True
    assert result["url"] == "blob:"
    assert result["field"] == "trend_class"
    assert result["popupEnabled"] is False
    assert "Department of Water and Environmental Regulation" in result["copyright"]
    assert result["view"] == {
        "container": "map",
        "wkid": 3857,
        "zoom": None,
        "hasExtent": True,
        "hasConstraints": True,
    }
    assert result["views"] == 1
    assert result["keySet"] is False
    assert result["basemapNotice"] == {"hidden": False, "text": result["noKey"]}
    assert result["mapNotice"]["hidden"] is True
    assert result["goTo"] == 0
    assert result["offsetRows"] == 4
    assert result["overlapRows"] == 2
    assert result["asOf"] == STUB_AS_OF
    assert result["imageryYears"] == "2017 to 2020"
    assert len(result["dataFiles"]) == 5
    assert result["dataFiles"][0][0] == "data/manifest.json"
    assert result["zoomHidden"] is True
    assert result["chartHidden"] is True
    assert result["summary"] == (
        "4 offsets on the map. 2 offsets with no site (offset funds only) are not shown."
    )
    assert result["mutations"] == []


def test_map_click_selects_the_offset(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage();
const { record, doc } = run;
const view = record.viewInstances[0];
record.hitResults = () => [
  { graphic: { layer: record.layers[0], attributes: { offset_id: "12" } } },
];
view.handlers.click({ x: 1, y: 1 });
await tick();
await tick();
const after12 = textOf(doc.elements["offset-detail"]);
const other = {};
record.hitResults = () => [{ graphic: { layer: other, attributes: { offset_id: "7" } } }];
view.handlers.click({ x: 2, y: 2 });
await tick();
await tick();
const afterOther = textOf(doc.elements["offset-detail"]);
record.hitResults = () => [
  { graphic: { layer: record.layers[1], attributes: { offset_id: "7" } } },
];
view.handlers.click({ x: 3, y: 3 });
await tick();
await tick();
const afterPoint = textOf(doc.elements["offset-detail"]);
out({ hits: record.hits.length, after12, afterOther, afterPoint });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["hits"] == 3
    assert "Rising" in result["after12"]
    assert "12" in result["after12"]
    assert result["afterOther"] == result["after12"]
    assert result["afterPoint"] != result["after12"]
    assert "7" in result["afterPoint"]


def test_map_click_selects_and_highlights_the_offset(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage();
const { record, doc } = run;
const view = record.viewInstances[0];
const click = async (id) => {
  record.hitResults = () => id === null ? [] : [
    { graphic: { layer: record.layers[0], attributes: { offset_id: id } } },
  ];
  view.handlers.click({ x: 1, y: 1 });
  for (let i = 0; i < 4; i += 1) await tick();
};
await click("12");
const detail12 = textOf(doc.elements["offset-detail"]);
const step1 = {
  includeLength: record.hits[0].options.include.length,
  includeIsLayers:
    record.hits[0].options.include[0] === record.layers[0] &&
    record.hits[0].options.include[1] === record.layers[1],
  count: record.highlights.length,
  target: record.highlights.every((h) => h.target === record.graphicFor("12")),
  removed: record.highlights.map((h) => h.removed),
  zoomHidden: doc.elements["zoom-to-site"].hidden,
};
await click("7");
const detail7 = textOf(doc.elements["offset-detail"]);
const step2 = {
  count: record.highlights.length,
  firstRemoved: record.highlights.slice(0, 2).map((h) => h.removed),
  secondRemoved: record.highlights.slice(2).map((h) => h.removed),
  secondTarget: record.highlights.slice(2).every((h) => h.target === record.graphicFor("7")),
};
await click(null);
const step3 = {
  count: record.highlights.length,
  secondRemoved: record.highlights.slice(2).map((h) => h.removed),
  detailSame: textOf(doc.elements["offset-detail"]) === detail7,
};
out({ detail12, detail7, step1, step2, step3, mutations: record.mutations });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert "12" in result["detail12"]
    assert "Rising" in result["detail12"]
    assert result["step1"] == {
        "includeLength": 2,
        "includeIsLayers": True,
        "count": 2,
        "target": True,
        "removed": [False, False],
        "zoomHidden": False,
    }
    assert "7" in result["detail7"]
    assert result["step2"] == {
        "count": 4,
        "firstRemoved": [True, True],
        "secondRemoved": [False, False],
        "secondTarget": True,
    }
    assert result["step3"] == {
        "count": 4,
        "secondRemoved": [False, False],
        "detailSame": True,
    }
    assert result["mutations"] == []


def test_map_layer_order_and_points_scale(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage();
const { record } = run;
const contextTitles = O.CONTEXT_LAYERS.map((c) => c.title);
const all = record.maps[0].layers;
// The three context layers sit at the bottom, below the mask.
const layers = all.slice(3);
const points = layers[3];
out({
  contextBelow: all.slice(0, 3).map((l) => l.title),
  contextTitles,
  titles: layers.map((l) => l.title),
  listModes: layers.map((l) => l.listMode),
  graphicsFirstTwo:
    record.graphicsLayers.length === 2 &&
    layers[0] === record.graphicsLayers[0] &&
    layers[1] === record.graphicsLayers[1],
  geojson: record.layers.map((l) => l.title),
  maxScale: points.maxScale,
  minScale: points.minScale === undefined ? null : points.minScale,
  field: points.renderer.field,
  popupEnabled: points.popupEnabled,
  url: points.url.slice(0, 5),
  outFields: points.outFields,
  copyright: points.copyright,
  mutations: record.mutations,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["contextBelow"] == result["contextTitles"][::-1]
    assert result["titles"] == ["WA mask", "WA border", "WA offsets", "WA offset points"]
    assert result["listModes"][:2] == ["hide", "hide"]
    assert result["graphicsFirstTwo"] is True
    assert result["geojson"] == ["WA offsets", "WA offset points"]
    zoom_0_scale = 591657527.591555
    assert result["maxScale"] == pytest.approx(zoom_0_scale / 2**11, rel=0.01)
    assert zoom_0_scale / 2**12 < result["maxScale"] < zoom_0_scale / 2**10
    assert result["minScale"] in (None, 0)
    assert result["field"] == "trend_class"
    assert result["popupEnabled"] is False
    assert result["url"] == "blob:"
    assert result["outFields"] == ["*"]
    assert "Department of Water and Environmental Regulation" in result["copyright"]
    assert result["mutations"] == []


def _mercator(lon: float, lat: float) -> tuple[float, float]:
    radius = 6378137
    return (
        radius * lon * math.pi / 180,
        radius * math.log(math.tan(math.pi / 4 + lat * math.pi / 360)),
    )


def test_view_constraints_fit_wa(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage({ mapSize: { w: 1000, h: 600 } });
const { record } = run;
const view = record.views[0];
out({
  extent: view.extent,
  constraints: view.constraints,
  center: view.center === undefined ? null : view.center,
  zoom: view.zoom === undefined ? null : view.zoom,
  wkid: view.spatialReference.wkid,
  goTo: record.goTo,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    xmin, ymin = _mercator(113.0, -35.0)
    xmax, ymax = _mercator(129.0, -14.0)
    expected = {
        "type": "extent",
        "xmin": xmin,
        "ymin": ymin,
        "xmax": xmax,
        "ymax": ymax,
        "spatialReference": {"wkid": 3857},
    }
    constraints = result["constraints"]
    for actual in (result["extent"], constraints["geometry"]):
        assert actual["type"] == "extent"
        assert actual["spatialReference"] == {"wkid": 3857}
        for key in ("xmin", "ymin", "xmax", "ymax"):
            assert actual[key] == pytest.approx(expected[key], rel=1e-12)
    resolution = max((xmax - xmin) / 1000, (ymax - ymin) / 600)
    assert constraints["minZoom"] == pytest.approx(
        math.log2(156543.03392804097 / resolution), abs=1e-9
    )
    # Without a basemap the view has no levels of detail and ignores minZoom, so the same
    # limit is set as minScale (checked in a browser: the view stays at the fit scale).
    assert constraints["minScale"] == pytest.approx(
        591657527.591555 / 2 ** constraints["minZoom"], rel=1e-12
    )
    assert constraints["minScale"] == pytest.approx(
        resolution * 591657527.591555 / 156543.03392804097, rel=1e-9
    )
    assert constraints["snapToZoom"] is False
    assert result["center"] is None
    assert result["zoom"] is None
    assert result["wkid"] == 3857
    assert result["goTo"] == 0


def test_mask_geometry_and_symbol(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage();
const { record } = run;
const [mask, border] = record.graphicsLayers;
const geometry = mask.graphics[0].geometry;
out({
  counts: [mask.graphics.length, border.graphics.length],
  type: geometry.type,
  windings: geometry.rings.map((ring) => O.isClockwise(ring)),
  outer: O.ringBounds([geometry.rings[0]]),
  maskSymbol: mask.graphics[0].symbol,
  borderType: border.graphics[0].geometry.type,
  paths: border.graphics[0].geometry.paths.length,
  borderSymbol: border.graphics[0].symbol,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["counts"] == [1, 1]
    assert result["type"] == "polygon"
    assert result["windings"] == [True, False, False]
    outer = result["outer"]
    assert outer["xmin"] < 113.0
    assert outer["xmax"] > 129.0
    assert outer["ymin"] < -35.0
    assert outer["ymax"] > -14.0
    assert result["maskSymbol"]["color"] == [245, 245, 245, 0.9]
    assert result["maskSymbol"]["outline"] is None
    assert result["borderType"] == "polyline"
    assert result["paths"] == 2
    assert result["borderSymbol"]["color"] == [90, 90, 90, 1]
    assert result["borderSymbol"]["width"] == "1px"


def test_point_click_selects_and_highlights_both_layers(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const run = await runPage();
const { record, doc } = run;
const view = record.viewInstances[0];
record.hitResults = () => [
  { graphic: { layer: record.layers[1], attributes: { offset_id: "12" } } },
];
view.handlers.click({ x: 1, y: 1 });
for (let i = 0; i < 4; i += 1) await tick();
const live = record.highlights.filter((handle) => !handle.removed);
out({
  detail: textOf(doc.elements["offset-detail"]),
  live: live.length,
  layers: [live[0].layer === record.layers[0], live[1].layer === record.layers[1]],
  targets: live.map((handle) => handle.target === record.graphicFor("12")),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert "12" in result["detail"]
    assert "Rising" in result["detail"]
    assert result["live"] == 2
    assert sorted(result["layers"]) == [True, True]
    assert result["targets"] == [True, True]


def _write_manifest_without(dest: Path, logical: str) -> None:
    manifest_path = dest / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    del manifest["files"][logical]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


NO_MAP_BODY = (
    PAGE_HARNESS
    + r"""
const CONTEXT_TITLES = O.CONTEXT_LAYERS.map((c) => c.title);
const run = await runPage();
const { record, doc } = run;
const view = record.views[0];
out({
  status: run.status,
  geojson: record.layers.map((l) => l.title),
  graphicsLayers: record.graphicsLayers.length,
  mapLayers: record.maps[0].layers.map((l) => l.title).filter((t) => !CONTEXT_TITLES.includes(t)),
  contextCount: record.maps[0].layers.filter((l) => CONTEXT_TITLES.includes(l.title)).length,
  center: view.center === undefined ? null : view.center,
  zoom: view.zoom === undefined ? null : view.zoom,
  hasExtent: view.extent !== undefined,
  hasConstraints: view.constraints !== undefined,
  goTo: record.goTo,
  mapNotice: notice(doc, "map-notice"),
  highlights: record.highlights.length,
  mutations: record.mutations,
  wa: { center: O.WA_CENTER, zoom: O.WA_ZOOM },
});
"""
)


def test_page_without_map_files_draws_polygons_only(node: str, tmp_path: Path) -> None:
    result = run_js(
        node, tmp_path, NO_MAP_BODY, write_stub_export(tmp_path / "nomap", map_files=False)
    )
    assert result["status"] == "map"
    assert result["geojson"] == ["WA offsets"]
    assert result["graphicsLayers"] == 0
    assert result["mapLayers"] == ["WA offsets"]
    assert result["contextCount"] == 3
    assert result["center"] == [122.5, -25.5] == result["wa"]["center"]
    assert result["zoom"] == 4 == result["wa"]["zoom"]
    assert result["hasExtent"] is False
    assert result["hasConstraints"] is False
    assert result["goTo"] == 1
    assert result["mapNotice"]["hidden"] is True
    assert result["highlights"] == 0
    assert result["mutations"] == []


def test_page_with_only_the_points_file_draws_polygons_and_points(
    node: str, tmp_path: Path
) -> None:
    export_dir = write_stub_export(tmp_path / "pointsonly")
    _write_manifest_without(export_dir, "wa-boundary")
    result = run_js(node, tmp_path, NO_MAP_BODY, export_dir)
    assert result["status"] == "map"
    assert result["mapLayers"] == ["WA offsets", "WA offset points"]
    assert result["contextCount"] == 3
    assert result["graphicsLayers"] == 0
    assert result["hasConstraints"] is False
    assert result["zoom"] == 4
    assert result["goTo"] == 1
    assert result["mapNotice"]["hidden"] is True


def test_page_with_only_the_boundary_file_draws_the_mask_and_polygons(
    node: str, tmp_path: Path
) -> None:
    export_dir = write_stub_export(tmp_path / "boundaryonly")
    _write_manifest_without(export_dir, "offset-points")
    result = run_js(node, tmp_path, NO_MAP_BODY, export_dir)
    assert result["status"] == "map"
    assert result["mapLayers"] == ["WA mask", "WA border", "WA offsets"]
    assert result["contextCount"] == 3
    assert result["geojson"] == ["WA offsets"]
    assert result["graphicsLayers"] == 2
    assert result["hasExtent"] is True
    assert result["hasConstraints"] is True
    assert result["zoom"] is None
    assert result["goTo"] == 0
    assert result["mapNotice"]["hidden"] is True


def test_table_id_click_selects_and_highlights_the_offset(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + r"""
const run = await runPage();
const { record, doc } = run;
fire(offsetIdButton(doc, "100"), "click");
for (let i = 0; i < 4; i += 1) await tick();
const selected = bodyRows(doc, "offsets-table")
  .filter((tr) => tr.attributes.class === "selected")
  .map((tr) => cellText(tr.children[0]));
out({
  selected,
  detail: textOf(doc.elements["offset-detail"]),
  count: record.highlights.length,
  target: record.highlights[0].target === record.graphicFor("100"),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["selected"] == ["100"]
    assert "100" in result["detail"]
    assert result["count"] == 2
    assert result["target"] is True


def test_zoom_to_site_goes_to_the_selected_geometry(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + r"""
const run = await runPage();
const { record, doc } = run;
fire(offsetIdButton(doc, "12"), "click");
for (let i = 0; i < 4; i += 1) await tick();
const hiddenBefore = doc.elements["zoom-to-site"].hidden;
fire(doc.elements["zoom-to-site"], "click");
for (let i = 0; i < 4; i += 1) await tick();
out({
  hiddenBefore,
  goTo: record.goTo,
  target: record.goToTargets[record.goToTargets.length - 1] === record.graphicFor("12").geometry,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["hiddenBefore"] is False
    assert result["goTo"] == 1
    assert result["target"] is True


def test_two_quick_selections_leave_one_live_highlight(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + r"""
const run = await runPage();
const { record, doc } = run;
fire(offsetIdButton(doc, "12"), "click");
fire(offsetIdButton(doc, "7"), "click");
for (let i = 0; i < 5; i += 1) await tick();
const live = record.highlights.filter((handle) => !handle.removed);
out({
  live: live.length,
  target: live.every((handle) => handle.target === record.graphicFor("7")),
  layers: live.map((handle) => handle.layer.title).sort(),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result == {
        "live": 2,
        "target": True,
        "layers": ["WA offset points", "WA offsets"],
    }


def test_selection_made_before_the_map_is_highlighted_once_it_loads(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + PAGE_HARNESS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
page.select("12");
const record = newRecord();
await O.initMap({ Blob, URL, document: doc }, fakeSdk(record, true), data, page, "");
for (let i = 0; i < 5; i += 1) await tick();
out({
  count: record.highlights.length,
  target: record.highlights[0].target === record.graphicFor("12"),
  zoomHidden: doc.elements["zoom-to-site"].hidden,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result == {"count": 2, "target": True, "zoomHidden": False}


def test_panel_scrolls_into_view_on_selection(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + LOAD
        + r"""
const run = await runPage({ narrow: true });
fire(offsetIdButton(run.doc, "12"), "click");
for (let i = 0; i < 4; i += 1) await tick();
const narrowScrolls = run.doc.elements["detail-panel"].scrolls;
const wide = offsetsDocument(PAGE_IDS);
const page = O.renderPage(wide, data);
page.select("12");
out({
  narrow: narrowScrolls[narrowScrolls.length - 1],
  queries: run.record.mediaQueries,
  query: O.NARROW_QUERY,
  wide: wide.elements["detail-panel"].scrolls.slice(-1)[0],
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["narrow"] == {"block": "start"}
    assert result["query"] in result["queries"]
    assert result["wide"] == {"block": "nearest"}


def test_offset_where_escapes_quotes(node: str, tmp_path: Path) -> None:
    body = r"""
out({ plain: O.offsetWhere("12"), quoted: O.offsetWhere("a'b") });
"""
    result = run_js(node, tmp_path, body)
    assert result == {"plain": "offset_id = '12'", "quoted": "offset_id = 'a''b'"}


def test_offsets_js_releases_highlights_in_one_place() -> None:
    assert site_text("offsets.js").count('handle["remove"]') == 1
    assert 'NARROW_QUERY = "(max-width: 899px)";' in site_text("offsets.js")
    assert "@media (min-width: 900px)" in site_text("style.css")


def test_page_without_the_sdk_still_renders_tables(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + r"""
const run = await runPage({ withSdk: false });
fire(offsetIdButton(run.doc, "12"), "click");
await tick();
const after = {
  zoomHidden: run.doc.elements["zoom-to-site"].hidden,
  detail: textOf(run.doc.elements["offset-detail"]),
};
out({
  status: run.status,
  mapNotice: notice(run.doc, "map-notice"),
  basemapNotice: notice(run.doc, "basemap-notice"),
  rows: bodyRows(run.doc, "offsets-table").length,
  zoomHidden: after.zoomHidden,
  detail: after.detail,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["status"] == "no-sdk"
    assert result["zoomHidden"] is True
    assert "Rising" in result["detail"]
    assert result["mapNotice"]["hidden"] is False
    assert "js.arcgis.com" in result["mapNotice"]["text"]
    assert result["rows"] == 4


def test_page_with_no_manifest_shows_the_data_error(node: str, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    body = (
        PAGE_HARNESS
        + "const run = await runPage({ exportDir: "
        + json.dumps(str(empty))
        + r""" });
out({
  status: run.status,
  error: notice(run.doc, "data-error"),
  content: notice(run.doc, "offsets-content"),
  imports: run.record.imports,
});
"""
    )
    result = run_js(node, tmp_path, body)
    assert result["status"] == "no-data"
    assert result["error"]["hidden"] is False
    assert "data/manifest.json" in result["error"]["text"]
    assert result["content"]["hidden"] is True
    assert result["imports"] == []


def test_page_loads_config_local_js_only_on_localhost(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + r"""
const results = {};
for (const hostname of ["127.0.0.1", "localhost", "offsets.example"]) {
  const run = await runPage({ hostname });
  results[hostname] = run.doc.head.children.map((child) => child.src);
}
out(results);
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["127.0.0.1"] == ["config.local.js"]
    assert result["localhost"] == ["config.local.js"]
    assert result["offsets.example"] == []


# Node check on the real fixture export


def test_page_reads_the_real_offsets_export(
    node: str, tmp_path: Path, offsets_export: Path
) -> None:
    manifest = json.loads((offsets_export / "manifest.json").read_text(encoding="utf-8"))
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = offsetsDocument(PAGE_IDS);
O.renderPage(doc, data);
const layer = O.layerCollection(data.offsets);
const counts = O.trendCounts(layer);
out({
  calls: log.calls,
  published: data.published,
  classes: layer.features.map((f) => f.properties.trend_class),
  features: layer.features.length,
  counted: Object.values(counts).reduce((a, b) => a + b, 0),
  offsetRows: bodyRows(doc, "offsets-table").length,
  overlapRows: bodyRows(doc, "overlap-table").length,
  overlapData: data.overlap.length,
  imageryYears: doc.elements["imagery-years"].textContent,
  dataHrefs: doc.elements["data-files"].children.map((li) => li.children[0].getAttribute("href")),
});
"""
    )
    result = run_js(node, tmp_path, body, offsets_export)
    assert result["calls"][0] == {"url": "data/manifest.json", "cache": "no-cache"}
    fetched = PAGE_LOGICALS + tuple(name for name in MAP_LOGICALS if name in manifest["files"])
    assert "offset-points" in manifest["files"]
    assert sorted(call["url"] for call in result["calls"][1:]) == sorted(
        "data/" + manifest["files"][logical]["file"] for logical in fetched
    )
    assert len(result["calls"]) == 1 + len(fetched)
    assert "offset-trend-sensitivity" in manifest["files"]
    assert result["published"] is True
    assert set(result["classes"]) == set(TREND_CLASSES)
    assert result["features"] == manifest["files"]["offsets"]["rows"]
    assert result["counted"] == result["features"]
    assert result["offsetRows"] == result["features"]
    assert result["overlapRows"] == result["overlapData"]
    assert result["overlapRows"] == manifest["files"]["offset-overlap"]["rows"]
    assert result["overlapRows"] > 0
    window = manifest["files"]["offset-trend"]
    assert result["imageryYears"] == f"{window['window_start'][:4]} to {window['window_end'][:4]}"
    assert result["dataHrefs"] == ["data/manifest.json"] + [
        "data/" + manifest["files"][logical]["file"] for logical in OFFSET_LOGICALS
    ]


# Node checks of the NDVI chart

CHART_WALK = r"""
function walk(el, found = []) {
  found.push(el);
  for (const child of el.children) walk(child, found);
  return found;
}
function classes(el) {
  return String(el.attributes.class || "").split(/\s+/).filter(Boolean);
}
function chartSummary(doc) {
  const figure = doc.elements["offset-chart"];
  const svg = figure.children.find((child) => child.tagName === "svg");
  const nodes = svg ? walk(svg) : [];
  const count = (name) => nodes.filter((el) => classes(el).includes(name)).length;
  const caption = figure.children.find((child) => child.tagName === "figcaption");
  const descNode = nodes.find((el) => el.attributes.id === "offset-chart-desc");
  return {
    hidden: figure.hidden,
    childCount: figure.children.length,
    filled: count("point-fitted"),
    hollow: count("point-excluded"),
    fitLines: count("fit-line"),
    decisionLines: count("decision-line"),
    caption: caption ? textOf(caption) : "",
    desc: descNode ? textOf(descNode) : "",
    namespaced: nodes.every((el) => el.namespaceURI === O.SVG_NS),
    role: svg ? svg.attributes.role : null,
    labelledby: svg ? svg.attributes["aria-labelledby"] : null,
    hasTitle: nodes.some(
      (el) => el.tagName === "title" && el.attributes.id === "offset-chart-title"
    ),
    hasDesc: nodes.some((el) => el.tagName === "desc" && el.attributes.id === "offset-chart-desc"),
  };
}
"""


def test_format_p_value(node: str, tmp_path: Path) -> None:
    body = r"""
out({
  values: [
    O.formatPValue(0.002777777777777778),
    O.formatPValue(0.004),
    O.formatPValue(0.23333333333333334),
    O.formatPValue(0.5),
    O.formatPValue(1),
    O.formatPValue(0.0004),
    O.formatPValue(null),
    O.formatPValue(NaN),
  ],
});
"""
    result = run_js(node, tmp_path, body)
    assert result["values"] == ["0.00278", "0.004", "0.233", "0.5", "1", "<0.001", "n/a", "n/a"]


def test_chart_model_mirrors_the_dbt_window_rule(node: str, tmp_path: Path) -> None:
    body = r"""
const row = { offset_id: "x", decision_year: 2019, slope_per_year: 0.01, fitted_years: 3 };
const ndvi = { 2017: 0.30, 2018: 0.31, 2019: 0.33, 2020: 0.36, 2021: 0.37, 2022: 0.41 };
const obs = { 2017: 6, 2018: 6, 2019: 2, 2020: 6, 2021: 6, 2022: 6 };
const rows = Object.keys(ndvi).map((year) => ({
  offset_id: "x", year: Number(year), ndvi_median: ndvi[year],
  valid_fraction: 0.9, observation_count: obs[year],
}));
rows.push({
  offset_id: "x", year: 2023, ndvi_median: null, valid_fraction: 0, observation_count: 6,
});
const model = O.chartModel(row, rows);
const fittedYears = (m) => m.points.filter((p) => p.fitted).map((p) => p.year);
const none = O.chartModel({ ...row, decision_year: null }, rows);
const noSlope = O.chartModel({ ...row, slope_per_year: null }, rows);
const zero = O.chartModel({ ...row, decision_year: 0 }, rows);
out({
  fitted: fittedYears(model),
  reasons: model.points.map((p) => [p.year, p.reason]),
  missing: model.missingYears,
  decisionYear: model.decisionYear,
  intercept: model.intercept,
  fitLine: model.fitLine,
  noneDecision: none.decisionYear,
  noneFitted: fittedYears(none),
  noSlopeIntercept: noSlope.intercept,
  noSlopeFitLine: noSlope.fitLine,
  zeroDecision: zero.decisionYear,
  median: [O.median([3, 1, 2]), O.median([4, 1, 3, 2]), O.median([])],
  isFitted: [
    O.isFittedYear({ year: 2020, ndvi_median: 0.3, observation_count: 3 }, null),
    O.isFittedYear({ year: 2020, ndvi_median: 0.3, observation_count: 2 }, null),
    O.isFittedYear({ year: 2020, ndvi_median: null, observation_count: 9 }, null),
    O.isFittedYear({ year: 2018, ndvi_median: 0.3, observation_count: 9 }, 2019),
  ],
});
"""
    result = run_js(node, tmp_path, body)
    assert result["fitted"] == [2020, 2021, 2022]
    assert dict((str(y), r) for y, r in result["reasons"]) == {
        "2017": "before the decision year",
        "2018": "before the decision year",
        "2019": "fewer than 3 observation times in the window",
        "2020": None,
        "2021": None,
        "2022": None,
    }
    assert result["missing"] == [2023]
    assert result["decisionYear"] == 2019
    values = [0.36 - 0.01 * 2020, 0.37 - 0.01 * 2021, 0.41 - 0.01 * 2022]
    assert abs(result["intercept"] - statistics.median(values)) <= 1e-9
    assert result["fitLine"]["x1"] == 2020
    assert result["fitLine"]["x2"] == 2022
    assert result["noneDecision"] is None
    assert result["noneFitted"] == [2017, 2018, 2020, 2021, 2022]
    assert result["noSlopeIntercept"] is None
    assert result["noSlopeFitLine"] is None
    assert result["zeroDecision"] == 0
    assert result["median"] == [2, 2.5, None]
    assert result["isFitted"] == [True, False, False, False]


def test_chart_draws_fitted_and_left_out_years_for_real_offsets(
    node: str, tmp_path: Path, offsets_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + CHART_WALK
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
const trends = O.trendByOffset(data.trend);
const results = {};
for (const id of ["900001", "900010", "900006"]) {
  const row = data.offsets.features
    .map((f) => f.properties)
    .find((p) => String(p.offset_id) === id);
  page.select(id);
  results[id] = {
    ...chartSummary(doc),
    fittedYears: row.fitted_years,
    slope: row.slope_per_year,
    p: row.mk_p_value,
    slopeText: O.formatSlope(row.slope_per_year),
    pText: O.formatPValue(row.mk_p_value),
    rows: (trends[id] || []).length,
  };
}
out(results);
"""
    )
    result = run_js(node, tmp_path, body, offsets_export)
    for offset_id, case in result.items():
        assert case["hidden"] is False, offset_id
        assert case["filled"] == case["fittedYears"], offset_id
        assert case["hollow"] == case["rows"] - case["fittedYears"], offset_id
        assert case["namespaced"] is True, offset_id
        assert case["role"] == "img", offset_id
        assert case["labelledby"] == "offset-chart-title offset-chart-desc", offset_id
        assert case["hasTitle"] and case["hasDesc"], offset_id
    first = result["900001"]
    assert (first["fitLines"], first["decisionLines"]) == (1, 1)
    for needle in ("+0.0180", "0.00278", "6 fitted years"):
        assert needle in first["caption"], needle
    second = result["900010"]
    assert (second["fitLines"], second["decisionLines"]) == (0, 1)
    assert "1 fitted year" in second["caption"]
    assert "1 fitted years" not in second["caption"]
    assert "not computed" in second["caption"]
    third = result["900006"]
    assert (third["fitLines"], third["decisionLines"]) == (1, 0)
    assert third["slopeText"] in third["caption"]
    assert third["pText"] in third["caption"]
    assert "5 fitted years" in third["caption"]


def test_chart_intercept_matches_a_python_recomputation(
    node: str, tmp_path: Path, offsets_export: Path
) -> None:
    body = (
        LOAD
        + r"""
const trends = O.trendByOffset(data.trend);
out(data.offsets.features.map((f) => {
  const model = O.chartModel(f.properties, trends[String(f.properties.offset_id)] || []);
  return {
    id: String(f.properties.offset_id),
    intercept: model.intercept,
    fittedCount: model.fittedCount,
    fitLine: model.fitLine,
    years: model.points.filter((p) => p.fitted).map((p) => p.year),
  };
}));
"""
    )
    result = run_js(node, tmp_path, body, offsets_export)
    manifest = json.loads((offsets_export / "manifest.json").read_text(encoding="utf-8"))
    files = manifest["files"]
    collection = json.loads((offsets_export / files["offsets"]["file"]).read_text(encoding="utf-8"))
    properties = {
        str(f["properties"]["offset_id"]): f["properties"] for f in collection["features"]
    }
    trend = json.loads((offsets_export / files["offset-trend"]["file"]).read_text(encoding="utf-8"))
    project = yaml.safe_load((ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8"))
    min_observations = project["vars"]["min_observations"]
    assert len(result) == len(properties)
    checked = 0
    for item in result:
        props = properties[item["id"]]
        decision = props["decision_year"]
        fitted = sorted(
            (
                row
                for row in trend
                if str(row["offset_id"]) == item["id"]
                and row["ndvi_median"] is not None
                and row["observation_count"] >= min_observations
                and (decision is None or row["year"] >= decision)
            ),
            key=lambda row: row["year"],
        )
        assert item["years"] == [row["year"] for row in fitted], item["id"]
        assert item["fittedCount"] == props["fitted_years"], item["id"]
        slope = props["slope_per_year"]
        if slope is None or not fitted:
            assert item["intercept"] is None, item["id"]
            assert item["fitLine"] is None, item["id"]
            continue
        expected = statistics.median(row["ndvi_median"] - slope * row["year"] for row in fitted)
        assert abs(item["intercept"] - expected) <= 1e-9, item["id"]
        checked += 1
        if len(fitted) >= 2:
            pairwise = [
                (b["ndvi_median"] - a["ndvi_median"]) / (b["year"] - a["year"])
                for i, a in enumerate(fitted)
                for b in fitted[i + 1 :]
            ]
            assert abs(statistics.median(pairwise) - slope) <= 1e-9, item["id"]
            line = item["fitLine"]
            first, last = fitted[0]["year"], fitted[-1]["year"]
            assert line["x1"] == first and line["x2"] == last, item["id"]
            assert abs(line["y1"] - (expected + slope * first)) <= 1e-9, item["id"]
            assert abs(line["y2"] - (expected + slope * last)) <= 1e-9, item["id"]
    assert checked >= 3


def test_chart_notes_a_count_mismatch_and_an_early_decision_year(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + CHART_WALK
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
page.select("12");
const mismatch = chartSummary(doc);
page.select("3");
const empty = chartSummary(doc);
out({ mismatch, empty });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    mismatch = result["mismatch"]
    assert mismatch["filled"] == 4
    assert mismatch["decisionLines"] == 0
    assert "2015" in mismatch["desc"]
    assert "The chart marks 4 fitted years; the export counts 6." in mismatch["caption"]
    assert result["empty"]["hidden"] is True
    assert result["empty"]["childCount"] == 0


BASEMAP_IDS = ["arcgis/light-gray", "arcgis/hillshade/light", "arcgis/terrain", "arcgis/imagery"]
CONTEXT_IDS = ["mining", "dbca", "landcover"]

MAP_CONTROLS_BODY = (
    PAGE_HARNESS
    + r"""
const options = (doc) => doc.elements["basemap-select"].children;
const checkboxes = (doc) =>
  doc.elements["context-layers"].children.map((label) => label.children[0]);
const keyed = await runPage({ apiKey: "test-key", basemapFails: false });
const select = keyed.doc.elements["basemap-select"];
const initial = {
  basemapId: keyed.record.maps[0].basemapId,
  optionIds: options(keyed.doc).map((o) => o.value),
  optionLabels: options(keyed.doc).map((o) => o.textContent),
  selected: select.value,
  hidden: keyed.doc.elements["basemap-control"].hidden,
  notice: notice(keyed.doc, "basemap-notice"),
};
const switched = [];
for (const id of O.BASEMAP_STYLES.map((s) => s.id).slice(1)) {
  select.value = id;
  fire(select, "change");
  await tick();
  switched.push(keyed.record.mapInstances[0].basemap.id);
}
const afterSwitch = {
  changes: keyed.record.basemapChanges,
  notice: notice(keyed.doc, "basemap-notice"),
  mutations: keyed.record.mutations,
  maps: keyed.record.maps.length,
};
const bare = await runPage({});
const failing = await runPage({ apiKey: "test-key", basemapFails: true });
failing.doc.elements["basemap-select"].value = "arcgis/terrain";
fire(failing.doc.elements["basemap-select"], "change");
await tick();
await tick();
const ctx = await runPage({});
const byTitle = Object.fromEntries(ctx.record.contextLayers.map((l) => [l.title, l]));
const boxes = checkboxes(ctx.doc);
const mapTitles = ctx.record.maps[0].layers.map((l) => l.title);
const loadState = {
  layerVisible: ctx.record.contextLayers.map((l) => l.visible),
  boxChecked: boxes.map((b) => b.checked),
  boxIds: boxes.map((b) => b.id),
  boxTypes: boxes.map((b) => b.type),
  labelText: ctx.doc.elements["context-layers"].children.map((l) => textOf(l).trim()),
  opacity: ctx.record.contextLayers.map((l) => l.opacity),
  kinds: ctx.record.contextLayers.map((l) => l.constructor.name),
  titles: ctx.record.contextLayers.map((l) => l.title),
  copyrights: ctx.record.contextLayers.map((l) => l.copyright),
  mapTitles,
};
const toggles = [];
for (const [i, c] of O.CONTEXT_LAYERS.entries()) {
  const layer = byTitle[c.title];
  boxes[i].checked = true;
  fire(boxes[i], "change");
  const on = layer.visible;
  const othersOff = ctx.record.contextLayers.filter((l) => l !== layer && l.visible).length;
  boxes[i].checked = false;
  fire(boxes[i], "change");
  toggles.push({ on, othersOff, off: layer.visible });
}
out({
  initial,
  switched,
  afterSwitch,
  bare: {
    hidden: bare.doc.elements["basemap-control"].hidden,
    options: options(bare.doc).length,
    basemapId: bare.record.maps[0].basemapId,
    notice: notice(bare.doc, "basemap-notice"),
    noKey: O.BASEMAP_NOTICES["no-key"],
    changes: bare.record.basemapChanges,
  },
  failing: notice(failing.doc, "basemap-notice"),
  loadState,
  toggles,
  contextMutations: ctx.record.mutations,
  styles: O.BASEMAP_STYLES,
  basemap: O.BASEMAP,
  contexts: O.CONTEXT_LAYERS,
  frozen: [Object.isFrozen(O.BASEMAP_STYLES), Object.isFrozen(O.CONTEXT_LAYERS)],
  modules: O.SDK_MODULES.slice(-2),
});
"""
)


def test_base_map_switch_and_context_layers(node: str, tmp_path: Path, stub_export: Path) -> None:
    result = run_js(node, tmp_path, MAP_CONTROLS_BODY, stub_export)
    assert result["styles"] == [
        {"id": "arcgis/light-gray", "label": "Light grey"},
        {"id": "arcgis/hillshade/light", "label": "Hillshade"},
        {"id": "arcgis/terrain", "label": "Terrain"},
        {"id": "arcgis/imagery", "label": "Imagery"},
    ]
    assert result["basemap"] == BASEMAP_IDS[0]
    assert result["frozen"] == [True, True]
    assert result["modules"] == [
        "@arcgis/core/layers/MapImageLayer.js",
        "@arcgis/core/layers/WMSLayer.js",
    ]
    initial = result["initial"]
    assert initial["basemapId"] == "arcgis/light-gray"
    assert initial["optionIds"] == BASEMAP_IDS
    assert initial["optionLabels"] == ["Light grey", "Hillshade", "Terrain", "Imagery"]
    assert initial["selected"] == "arcgis/light-gray"
    assert initial["hidden"] is False
    assert initial["notice"]["hidden"] is True
    assert result["switched"] == BASEMAP_IDS[1:]
    after = result["afterSwitch"]
    assert after["changes"] == BASEMAP_IDS[1:]
    assert after["notice"]["hidden"] is True
    assert after["mutations"] == []
    assert after["maps"] == 1
    bare = result["bare"]
    assert bare["hidden"] is True
    assert bare["options"] == 0
    assert bare["basemapId"] is None
    assert bare["notice"] == {"hidden": False, "text": bare["noKey"]}
    assert bare["changes"] == []
    assert result["failing"]["hidden"] is False
    assert "could not load" in result["failing"]["text"]

    state = result["loadState"]
    assert state["layerVisible"] == [False, False, False]
    assert state["boxChecked"] == [False, False, False]
    assert state["boxIds"] == [f"ctx-{i}" for i in CONTEXT_IDS]
    assert state["boxTypes"] == ["checkbox"] * 3
    assert state["opacity"] == [0.7, 0.7, 0.7]
    assert sorted(state["kinds"]) == ["FakeMapImageLayer", "FakeMapImageLayer", "FakeWMSLayer"]
    assert state["titles"] == [c["title"] for c in result["contexts"]]
    assert all(state["copyrights"])
    # Bottom to top: landcover, dbca, mining, then the mask, border, polygons and points.
    assert state["mapTitles"][:3] == state["titles"][::-1]
    assert state["mapTitles"][3:] == ["WA mask", "WA border", "WA offsets", "WA offset points"]
    for text, context in zip(state["labelText"], result["contexts"], strict=True):
        assert context["label"] in text
    for toggle in result["toggles"]:
        assert toggle == {"on": True, "othersOff": 0, "off": False}
    assert result["contextMutations"] == []


CONTEXT_FAILURE_BODY = (
    PAGE_HARNESS
    + r"""
const run = await runPage({});
const view = run.record.viewInstances[0];
const boxes = run.doc.elements["context-layers"].children.map((label) => label.children[0]);
const layers = run.record.contextLayers;
const fireError = (layer) =>
  view.listeners["layerview-create-error"].forEach((fn) =>
    fn({ layer, error: new Error("blocked") })
  );
const states = [];
const snap = () => states.push(notice(run.doc, "context-notice"));
snap();
fireError({ title: "not a context layer" });
snap();
fireError(layers[1]);
snap();
boxes[1].checked = true;
fire(boxes[1], "change");
snap();
boxes[1].checked = false;
fire(boxes[1], "change");
snap();
boxes[0].checked = true;
fire(boxes[0], "change");
fireError(layers[0]);
snap();
boxes[2].checked = true;
fire(boxes[2], "change");
fireError(layers[2]);
snap();
boxes[0].checked = false;
fire(boxes[0], "change");
snap();
boxes[2].checked = false;
fire(boxes[2], "change");
snap();
out({
  states,
  titles: O.CONTEXT_LAYERS.map((c) => c.title),
  basemapNotice: notice(run.doc, "basemap-notice"),
  listeners: view.listeners["layerview-create-error"].length,
});
"""
)


def test_context_layer_load_failure_shows_a_notice_naming_the_layer(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    result = run_js(node, tmp_path, CONTEXT_FAILURE_BODY, stub_export)
    titles = result["titles"]
    states = result["states"]
    assert states[0]["hidden"] is True
    assert states[1]["hidden"] is True
    # A failure reported for a layer that was never ticked shows no notice.
    assert states[2]["hidden"] is True
    # Ticking that layer afterwards shows the notice, and unticking it clears it again.
    assert states[3]["hidden"] is False and titles[1] in states[3]["text"]
    assert states[4]["hidden"] is True
    assert states[5]["hidden"] is False
    assert titles[0] in states[5]["text"]
    assert titles[2] not in states[5]["text"]
    assert titles[0] in states[6]["text"] and titles[2] in states[6]["text"]
    assert states[7]["hidden"] is False
    assert titles[0] not in states[7]["text"] and titles[2] in states[7]["text"]
    assert states[8]["hidden"] is True


def test_context_layer_constants() -> None:
    text = site_text("offsets.js")
    for url, sublayer in (
        (
            "https://public-services.slip.wa.gov.au/public/rest/services/"
            "SLIP_Public_Services/Industry_and_Mining/MapServer",
            "3",
        ),
        (
            "https://public-services.slip.wa.gov.au/public/rest/services/"
            "SLIP_Public_Services/Property_and_Planning/MapServer",
            "15",
        ),
    ):
        assert url in text
        assert re.search(r"sublayer:\s*" + sublayer + r"\b", text)
    assert "https://ows.dea.ga.gov.au/" in text
    assert re.search(r'sublayer:\s*"ga_ls_landcover_c3"', text)
    for licence in ("CC BY 4.0", "CC BY-NC 4.0"):
        assert licence in text


def test_offsets_html_has_the_map_controls() -> None:
    ids = {attrs.get("id") for _, attrs in parse("offsets.html").tags}
    for element_id in ("map-controls", "basemap-control", "basemap-select", "context-layers"):
        assert element_id in ids
    control = next(
        attrs for _, attrs in parse("offsets.html").tags if attrs.get("id") == "basemap-control"
    )
    assert "hidden" in control
    text = site_text("offsets.html")
    assert "Base map" in text
    assert "Context layers" in text


# Ring line on the chart, method paragraph and counts (V4 surroundings)

RING_CHART = r"""
function ringChart(doc) {
  const figure = doc.elements["offset-chart"];
  const svg = figure.children.find((child) => child.tagName === "svg");
  const nodes = svg ? walk(svg) : [];
  const byClass = (name) => nodes.filter((el) => classes(el).includes(name));
  const key = figure.children.find((child) => classes(child).includes("chart-key"));
  return {
    ringLines: byClass("ring-line").length,
    ringPoints: byClass("ring-point").length,
    ringPointFill: byClass("ring-point").map((el) => el.attributes.fill),
    ringPointSize: byClass("ring-point").map((el) => [el.attributes.width, el.attributes.height]),
    sitePoints: byClass("point-fitted").length + byClass("point-excluded").length,
    legend: key ? key.children.map((li) => textOf(li).trim()) : [],
    order: nodes
      .map((el) => classes(el).find((c) => ["ring-line", "ring-point", "point-fitted"].includes(c)))
      .filter(Boolean),
    ys: byClass("ring-point").map((el) => Number(el.attributes.y) + 4),
    grid: byClass("grid-line").map((el) => Number(el.attributes.y1)),
    tickText: byClass("tick").map((el) => textOf(el)),
  };
}
"""


def test_chart_model_has_ring_points_for_years_with_a_ring_value(node: str, tmp_path: Path) -> None:
    body = r"""
const row = { offset_id: "x", decision_year: null, slope_per_year: 0.01, fitted_years: 3 };
const rows = [2018, 2019, 2020, 2021].map((year, i) => ({
  offset_id: "x", year, ndvi_median: 0.3 + 0.01 * i, valid_fraction: 0.9, observation_count: 6,
  ring_ndvi_median: year === 2020 ? null : 0.25 + 0.01 * i,
}));
const bare = rows.map((r) => ({ ...r, ring_ndvi_median: null }));
const absent = rows.map(({ ring_ndvi_median, ...rest }) => rest);
out({
  ring: O.chartModel(row, rows).ringPoints,
  none: O.chartModel(row, bare).ringPoints,
  absent: O.chartModel(row, absent).ringPoints,
});
"""
    result = run_js(node, tmp_path, body)
    assert result["ring"] == [
        {"year": 2018, "ndvi": 0.25},
        {"year": 2019, "ndvi": 0.26},
        {"year": 2021, "ndvi": 0.28},
    ]
    assert result["none"] == []
    assert result["absent"] == []


def test_chart_draws_the_ring_line_and_legend_for_a_compared_offset(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + CHART_WALK
        + RING_CHART
        + r"""
const doc = offsetsDocument(PAGE_IDS);
const page = O.renderPage(doc, data);
page.select("12");
const compared = ringChart(doc);
const trendRows = data.trend.filter((r) => String(r.offset_id) === "12");
// Make the ring far below the site so the y scale has to widen to hold it.
for (const r of data.trend) if (String(r.offset_id) === "12") r.ring_ndvi_median = 0.1;
page.select("100");
page.select("12");
const widened = ringChart(doc);
for (const r of data.trend) if (String(r.offset_id) === "12") r.ring_ndvi_median = null;
page.select("100");
page.select("12");
const notCompared = ringChart(doc);
out({ compared, widened, notCompared, years: trendRows.length });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    compared = result["compared"]
    assert compared["ringLines"] == 1
    assert compared["ringPoints"] == result["years"] == 4
    assert compared["ringPointFill"] == ["none"] * 4
    assert compared["ringPointSize"] == [["8", "8"]] * 4
    assert "Offset site" in compared["legend"]
    assert "Surroundings (500 m ring)" in compared["legend"]
    # The ring is drawn under the site series.
    order = compared["order"]
    assert order.index("ring-line") < order.index("point-fitted")
    assert max(i for i, c in enumerate(order) if c == "ring-point") < order.index("point-fitted")
    # One y scale: every ring marker sits inside the plot, between the first and last gridline.
    assert all(min(compared["grid"]) <= y <= max(compared["grid"]) for y in compared["ys"])
    widened = result["widened"]
    assert float(widened["tickText"][0]) <= 0.1
    assert all(min(widened["grid"]) <= y <= max(widened["grid"]) for y in widened["ys"])
    none = result["notCompared"]
    assert none["ringLines"] == 0
    assert none["ringPoints"] == 0
    assert not any("Surroundings" in entry for entry in none["legend"])
    assert not any(entry == "Offset site" for entry in none["legend"])
    assert none["sitePoints"] == 4


def test_method_section_explains_the_ring_comparison() -> None:
    html = site_text("offsets.html")
    paragraph = re.search(r'<p id="surroundings-method">(.*?)</p>', html, re.S)
    assert paragraph is not None
    for needle in ("500 m ring", "gap", "weather", "does not show why"):
        assert needle in paragraph.group(1), needle
    by_id = {attrs["id"]: tag for tag, attrs in parse("offsets.html").tags if attrs.get("id")}
    assert by_id["surroundings-counts"] == "ul"
    assert html.index('id="sensitivity"') < html.index('id="surroundings-method"')
    assert html.index('id="surroundings-counts"') < html.index("Data and coordinate systems")


def test_surroundings_counts_fill_from_the_features(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + r"""
const doc = offsetsDocument(PAGE_IDS);
O.renderPage(doc, data);
const items = doc.elements["surroundings-counts"].children.map((li) => textOf(li).trim());
const counts = O.surroundingsCounts(data.offsets);
const bare = { features: [{ properties: {} }, { properties: { surroundings_class: "greener" } }] };
out({ items, counts, bare: O.surroundingsCounts(bare), missing: O.renderSurroundingsCounts(
  { getElementById: () => null }, counts) });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["items"] == [
        "Greener than its surroundings: 1 offset",
        "No clear difference from its surroundings: 1 offset",
        "Browner than its surroundings: 1 offset",
        "Not compared: 1 offset",
    ]
    assert result["counts"] == {
        "greener": 1,
        "no_clear_difference": 1,
        "browner": 1,
        "not_compared": 1,
    }
    assert result["bare"] == {
        "greener": 1,
        "no_clear_difference": 0,
        "browner": 0,
        "not_compared": 1,
    }
    assert result["missing"] is False


# Which side moved (st-5a0c): the clause after the surroundings label, by site and ring class.

SIDE_LABELS = {
    "greener": "Greener than its surroundings",
    "browner": "Browner than its surroundings",
}
SIDE_CLAUSES = {
    ("rising", "no_clear_trend"): "the site rose; its surroundings show no clear trend",
    ("falling", "no_clear_trend"): "the site fell; its surroundings show no clear trend",
    ("no_clear_trend", "rising"): "its surroundings rose; the site shows no clear trend",
    ("no_clear_trend", "falling"): "its surroundings fell; the site shows no clear trend",
    ("rising", "falling"): "the site rose and its surroundings fell",
    ("falling", "rising"): "the site fell and its surroundings rose",
    ("no_clear_trend", "no_clear_trend"): (
        "neither shows a clear trend on its own, but the difference between them does"
    ),
}
SIDE_BOTH_CLAUSES = {
    "greener": {
        ("rising", "rising"): "both rose, the site faster",
        ("falling", "falling"): "both fell, the surroundings faster",
    },
    "browner": {
        ("rising", "rising"): "both rose, the surroundings faster",
        ("falling", "falling"): "both fell, the site faster",
    },
}
SIDE_SITE_CLASSES = ("rising", "falling", "no_clear_trend", "not_tested")
SIDE_RING_CLASSES = ("rising", "falling", "no_clear_trend", None)


def test_surroundings_text_says_which_side_moved_for_every_class_pair(
    node: str, tmp_path: Path
) -> None:
    body = r"""
const SITES = ["rising", "falling", "no_clear_trend", "not_tested"];
const RINGS = ["rising", "falling", "no_clear_trend", null];
const texts = {};
for (const comparison of ["greener", "browner", "no_clear_difference", "not_compared"]) {
  for (const site of SITES) {
    for (const ring of RINGS) {
      texts[comparison + "|" + site + "|" + String(ring)] = O.surroundingsText({
        surroundings_class: comparison,
        surroundings_reason: comparison === "not_compared" ? "too_few_years" : null,
        trend_class: site,
        surroundings_ring_class: ring,
      });
    }
  }
}
out({
  texts,
  absent: O.surroundingsText({ surroundings_class: "greener", trend_class: "rising" }),
  inherited: O.surroundingsText({
    surroundings_class: "greener",
    trend_class: "rising",
    surroundings_ring_class: "toString",
  }),
});
"""
    result = run_js(node, tmp_path, body)
    texts = result["texts"]
    with_clause = 0
    for comparison, label in SIDE_LABELS.items():
        for site in SIDE_SITE_CLASSES:
            for ring in SIDE_RING_CLASSES:
                key = f"{comparison}|{site}|{'null' if ring is None else ring}"
                clause = SIDE_BOTH_CLAUSES[comparison].get((site, ring)) or SIDE_CLAUSES.get(
                    (site, ring)
                )
                assert texts[key] == (f"{label}: {clause}" if clause else label), key
                with_clause += clause is not None
    assert with_clause == 18
    for site in SIDE_SITE_CLASSES:
        for ring in SIDE_RING_CLASSES:
            suffix = f"{site}|{'null' if ring is None else ring}"
            assert texts[f"no_clear_difference|{suffix}"] == (
                "No clear difference from its surroundings"
            )
            assert texts[f"not_compared|{suffix}"] == (
                "Not compared: fewer than 4 years with both measured"
            )
    assert result["absent"] == "Greener than its surroundings"
    assert result["inherited"] == "Greener than its surroundings"
    assert not any("steady" in text for text in texts.values())


def test_side_counts_fill_from_the_features(node: str, tmp_path: Path, stub_export: Path) -> None:
    body = (
        LOAD
        + r"""
const doc = offsetsDocument(PAGE_IDS);
O.renderPage(doc, data);
const items = doc.elements["surroundings-sides"].children.map((li) => textOf(li).trim());
const f = (surroundings_class, trend_class, surroundings_ring_class) => ({
  properties: { surroundings_class, trend_class, surroundings_ring_class },
});
const mixed = {
  features: [
    f("browner", "no_clear_trend", "rising"),
    f("greener", "rising", "no_clear_trend"),
    f("greener", "rising", "no_clear_trend"),
    f("greener", "no_clear_trend", "falling"),
    f("greener", "not_tested", "falling"),
    f("greener", "rising", null),
    f("no_clear_difference", "rising", "rising"),
    f("not_compared", "rising", null),
    { properties: {} },
  ],
};
out({
  items,
  stub: O.sideCounts(data.offsets),
  mixed: O.sideCounts(mixed),
  empty: O.sideCounts({ features: [] }),
  missing: O.renderSideCounts({ getElementById: () => null }, []),
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["items"] == [
        "Greener than its surroundings: the site rose and its surroundings fell (1 offset)",
        "Browner than its surroundings: the site fell and its surroundings rose (1 offset)",
    ]
    assert result["stub"] == [
        {"comparison": "greener", "clause": "the site rose and its surroundings fell", "count": 1},
        {"comparison": "browner", "clause": "the site fell and its surroundings rose", "count": 1},
    ]
    assert result["mixed"] == [
        {
            "comparison": "greener",
            "clause": "the site rose; its surroundings show no clear trend",
            "count": 2,
        },
        {
            "comparison": "greener",
            "clause": "its surroundings fell; the site shows no clear trend",
            "count": 1,
        },
        {
            "comparison": "browner",
            "clause": "its surroundings rose; the site shows no clear trend",
            "count": 1,
        },
    ]
    assert result["empty"] == []
    assert result["missing"] is False


def test_method_section_says_the_side_clause_gives_direction_only() -> None:
    html = site_text("offsets.html")
    paragraph = re.search(r'<p id="surroundings-sides-method">(.*?)</p>', html, re.S)
    assert paragraph is not None
    text = " ".join(paragraph.group(1).split())
    for needle in (
        "greener and browner",
        "direction of each side",
        "the site over its fitted years",
        "as in its trend class",
        "the ring over the compared years",
        "does not show why",
    ):
        assert needle in text, needle
    by_id = {attrs["id"]: tag for tag, attrs in parse("offsets.html").tags if attrs.get("id")}
    assert by_id["surroundings-sides"] == "ul"
    order = [
        html.index('id="surroundings-counts"'),
        html.index('id="surroundings-sides-method"'),
        html.index('id="surroundings-sides"'),
        html.index("Data and coordinate systems"),
    ]
    assert order == sorted(order)
    for name in ("offsets.html", "offsets.js"):
        assert "held steady" not in site_text(name), name


def test_both_pages_link_the_model_documentation() -> None:
    for page in ("index.html", "offsets.html"):
        assert len(links_to(page, "docs/index.html")) == 1, page
        html = site_text(page)
        paragraph = re.search(r'<p id="model-docs">(.*?)</p>', html, re.S)
        assert paragraph is not None, page
        text = " ".join(re.sub(r"<[^>]+>", "", paragraph.group(1)).split())
        assert "dbt" in text, page
        assert html.index("Data and coordinate systems") < html.index('id="model-docs"'), page
