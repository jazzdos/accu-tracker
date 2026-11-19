"""Static and node checks for the offsets page in site/ (offsets.html and offsets.js).

The node checks skip when node is missing; nothing touches the network.
"""

from __future__ import annotations

import json
import re
import shutil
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
    "map",
    "legend",
    "offsets-summary",
    "detail-hint",
    "offset-detail",
    "offset-ndvi-table",
    "offsets-table",
    "overlap-table",
    "crs-note",
)


@pytest.fixture(scope="session")
def node() -> str:
    path = shutil.which("node")
    if path is None:
        pytest.skip("node is not on PATH")
    return path


OFFSETS_PRELUDE = (
    JS_PRELUDE
    + 'const O = require(path.join(SITE, "offsets.js"));\n'
    + "const PAGE_IDS = "
    + json.dumps(list(OFFSET_PAGE_IDS))
    + ";\n"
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
# The files the page fetches; the sensitivity file is published for readers of the export.
PAGE_LOGICALS = ("offsets", "offset-trend", "offset-overlap")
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
            },
            (115.86, -32.00),
        ),
    ]
    features = []
    for properties, (x, y) in rows:
        assert tuple(properties) == OFFSET_FEATURE_FIELDS
        features.append({"type": "Feature", "geometry": _square(x, y), "properties": properties})
    return features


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
            }
            assert tuple(row) == OFFSET_TREND_FIELDS
            rows.append(row)
    return sorted(rows, key=lambda row: (row["offset_id"], row["year"]))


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
) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    features = _stub_features()
    trend = _stub_trend()
    overlap = _stub_overlap()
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
            "offset-trend-sensitivity": (f"offset-trend-sensitivity-{STUB_HASH}.json", [], 0),
        }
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
    ):
        assert needle in footer, needle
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
        "/^[A-Za-z0-9][A-Za-z0-9._-]*$/",
        'includes("..")',
    ):
        assert needle in text, needle


def test_offsets_trend_colours_and_labels_in_source() -> None:
    text = site_text("offsets.js")
    pattern = (
        r"(rising|falling|no_clear_trend|not_tested): Object\.freeze\(\[(\d+), (\d+), (\d+)\]\)"
    )
    found = re.findall(pattern, text)
    assert sorted(match[0] for match in found) == sorted(TREND_CLASSES)
    triples = {match[0]: [int(number) for number in match[1:]] for match in found}
    assert len({tuple(rgb) for rgb in triples.values()}) == 4
    assert triples == {
        "rising": [0, 158, 115],
        "falling": [204, 121, 167],
        "no_clear_trend": [240, 228, 66],
        "not_tested": [94, 114, 128],
    }
    for cls, rgb in triples.items():
        assert css_rgb(f".swatch-offset-{cls}") == rgb, cls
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
function allTags(el, found = []) {
  found.push(el.tagName);
  for (const child of el.children) allTags(child, found);
  return found;
}
"""


def test_load_offsets_reads_the_manifest_then_the_three_offsets_files(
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
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["calls"][0] == {"url": "data/manifest.json", "cache": "no-cache"}
    assert result["early"] == []
    assert len(result["calls"]) == 4
    assert {call["url"] for call in result["calls"][1:]} == {
        f"data/offsets-{STUB_HASH}.geojson",
        f"data/offset-trend-{STUB_HASH}.json",
        f"data/offset-overlap-{STUB_HASH}.json",
    }
    assert all(call["cache"] is None for call in result["calls"][1:])
    assert result["published"] is True
    assert result["features"] == 4
    assert result["trend"] == len(_stub_trend())
    assert result["overlap"] == 2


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

function fakeSdk(record, basemapFails) {
  const esriConfig = {};
  class FakeLayer {
    constructor(props) {
      Object.assign(this, props);
      this.fullExtent = {};
      record.layers.push(this);
    }
    when() {
      return Promise.resolve(this);
    }
  }
  class FakeMap {
    constructor(props) {
      this.layers = props.layers;
      record.maps.push({ basemapId: props.basemap, layers: props.layers.slice() });
      record.mapInstances.push(this);
      this.basemap =
        typeof props.basemap !== "string"
          ? null
          : {
              id: props.basemap,
              baseLayers: [{ loadStatus: basemapFails ? "failed" : "loaded" }],
              referenceLayers: [],
              loadAll: () =>
                basemapFails ? Promise.reject(new Error("Invalid token")) : Promise.resolve(),
            };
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
      record.views.push(props);
      record.viewInstances.push(this);
    }
    on(name, fn) {
      this.handlers[name] = fn;
      return { remove() {} };
    }
    goTo() {
      record.goTo += 1;
      return Promise.resolve();
    }
    hitTest(event) {
      record.hits.push(event);
      return Promise.resolve({ results: record.hitResults(this) });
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
} = {}) {
  const record = {
    imports: [], layers: [], maps: [], mapInstances: [], views: [], viewInstances: [],
    mutations: [], goTo: 0, hits: [], hitResults: () => [],
  };
  const log = { calls: [], early: [], manifestDone: false };
  const doc = fakeDocument(PAGE_IDS);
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
  if (withSdk) sandbox.$arcgis = fakeSdk(record, basemapFails);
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
  defaultColour: renderer.defaultSymbol.color,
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
    assert all(colour[3] == 0.55 for colour in result["colours"])
    assert len({tuple(colour) for colour in result["colours"]}) == 4
    assert result["defaultColour"] == result["colours"][3]


def test_legend_names_four_classes_with_counts(node: str, tmp_path: Path) -> None:
    body = r"""
const items = O.legendItems({ rising: 1, no_clear_trend: 2 });
const doc = fakeDocument(PAGE_IDS);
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
const doc = fakeDocument(PAGE_IDS);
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
const doc = fakeDocument(PAGE_IDS);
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
    assert result["years"] == ["2017", "2018", "2019", "2020"]
    assert len(result["ndvi"]) == 4
    assert result["second"] is True
    assert result["rows3"] == [["No NDVI measured for this offset."]]
    assert "Yes" in result["detail3"]
    assert "Not known" not in result["detail3"]
    assert "not recorded" in result["detail3"]
    assert result["unknown"] is False
    assert result["state"]["selectedId"] == "3"


def test_overlap_table_formats_shares_and_escapes_names(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        LOAD
        + HELPERS
        + r"""
const doc = fakeDocument(PAGE_IDS);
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
  mapLayers: record.maps[0].layers.length,
  mapLayerIsLayer: record.maps[0].layers[0] === layer,
  url: layer.url.slice(0, 5),
  field: layer.renderer.field,
  popupEnabled: layer.popupEnabled,
  copyright: layer.copyright,
  view: {
    container: record.views[0].container,
    wkid: record.views[0].spatialReference.wkid,
    zoom: record.views[0].zoom,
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
  summary: doc.elements["offsets-summary"].textContent,
  mutations: record.mutations,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["status"] == "map"
    assert result["first"] == {"url": "data/manifest.json", "cache": "no-cache"}
    assert result["early"] == []
    assert result["imports"] == result["specs"]
    assert len(result["imports"]) == 4
    assert result["maps"] == 1
    assert result["basemapId"] is None
    assert result["layerCount"] == 1
    assert result["mapLayers"] == 1
    assert result["mapLayerIsLayer"] is True
    assert result["url"] == "blob:"
    assert result["field"] == "trend_class"
    assert result["popupEnabled"] is False
    assert "Department of Water and Environmental Regulation" in result["copyright"]
    assert result["view"] == {"container": "map", "wkid": 3857, "zoom": 4}
    assert result["views"] == 1
    assert result["keySet"] is False
    assert result["basemapNotice"] == {"hidden": False, "text": result["noKey"]}
    assert result["mapNotice"]["hidden"] is True
    assert result["goTo"] == 1
    assert result["offsetRows"] == 4
    assert result["overlapRows"] == 2
    assert result["asOf"] == STUB_AS_OF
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
out({ hits: record.hits.length, after12, afterOther });
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["hits"] == 2
    assert "Rising" in result["after12"]
    assert "12" in result["after12"]
    assert result["afterOther"] == result["after12"]


def test_page_without_the_sdk_still_renders_tables(
    node: str, tmp_path: Path, stub_export: Path
) -> None:
    body = (
        PAGE_HARNESS
        + HELPERS
        + r"""
const run = await runPage({ withSdk: false });
out({
  status: run.status,
  mapNotice: notice(run.doc, "map-notice"),
  basemapNotice: notice(run.doc, "basemap-notice"),
  rows: bodyRows(run.doc, "offsets-table").length,
});
"""
    )
    result = run_js(node, tmp_path, body, stub_export)
    assert result["status"] == "no-sdk"
    assert result["mapNotice"]["hidden"] is False
    assert "js.arcgis.com" in result["mapNotice"]["text"]
    assert result["basemapNotice"]["hidden"] is True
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
const doc = fakeDocument(PAGE_IDS);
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
});
"""
    )
    result = run_js(node, tmp_path, body, offsets_export)
    assert result["calls"][0] == {"url": "data/manifest.json", "cache": "no-cache"}
    assert sorted(call["url"] for call in result["calls"][1:]) == sorted(
        "data/" + manifest["files"][logical]["file"] for logical in PAGE_LOGICALS
    )
    assert len(result["calls"]) == 4
    assert "offset-trend-sensitivity" in manifest["files"]
    assert result["published"] is True
    assert set(result["classes"]) == set(TREND_CLASSES)
    assert result["features"] == manifest["files"]["offsets"]["rows"]
    assert result["counted"] == result["features"]
    assert result["offsetRows"] == result["features"]
    assert result["overlapRows"] == result["overlapData"]
    assert result["overlapRows"] == manifest["files"]["offset-overlap"]["rows"]
    assert result["overlapRows"] > 0
