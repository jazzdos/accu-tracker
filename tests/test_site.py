"""Static and node checks for the dashboard page in site/.

The node checks skip when node is missing; nothing touches the network.
``python -m tests.test_site <dest>`` fills a preview data folder with a fixture export.
"""

from __future__ import annotations

import html.parser
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from accu_tracker import sources
from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.export import AREAS_SOURCE, DEA_S2_SOURCE, REGISTER_SOURCE, run_export
from accu_tracker.load import load_all
from accu_tracker.snapshots import build, snapshot_all
from tests.fixture_root import BOUNDARIES_AS_OF, BOUNDARIES_FILENAME, build_fixture_root

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGE_FILES = (
    "summary.json",
    "trend-by-project.json",
    "changes.json",
    "issuance.json",
    "project-areas.geojson",
)


def write_fixture_sources(path: Path) -> Path:
    for source in (REGISTER_SOURCE, AREAS_SOURCE, DEA_S2_SOURCE):
        sources.upsert(
            path,
            sources.SourceRow(
                source=source,
                url="https://example.invalid",
                licence="CC BY 4.0",
                fetch_date="2026-11-01",
                checksum="0" * 64,
                crs="n/a",
                redistribute_public="true",
                notes="fixture only",
            ),
        )
    return path


def export_fixture(warehouse: Paths, work: Path) -> Path:
    """Run the export on a copy of the curated boundaries; the warehouse is only read."""
    shutil.copytree(warehouse.boundaries_curated, work / "curated" / "boundaries")
    paths = Paths(root=work, duckdb_override=warehouse.duckdb)
    run_export(paths, write_fixture_sources(work / "SOURCES.md"))
    return paths.export_dir


def copy_export(export_dir: Path, dest: Path) -> Path:
    """Copy every named file, then the manifest last, the same order as upload."""
    manifest = json.loads((export_dir / "manifest.json").read_text(encoding="utf-8"))
    dest.mkdir(parents=True, exist_ok=True)
    for entry in manifest["files"].values():
        shutil.copy2(export_dir / entry["file"], dest / entry["file"])
    shutil.copy2(export_dir / "manifest.json", dest / "manifest.json")
    return dest


def build_fixture_warehouse(root: Path) -> Paths:
    # Keep in step with conftest.warehouse.
    data_root = build_fixture_root(root)
    paths = Paths(root=data_root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


def build_preview_data(dest: Path) -> Path:
    """Offline, about 40 s: a fixture warehouse, its export, and the export copied to dest."""
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        warehouse = build_fixture_warehouse(tmp / "root")
        export_dir = export_fixture(warehouse, tmp / "export-root")
        return copy_export(export_dir, dest)


@pytest.fixture(scope="session")
def fixture_export(warehouse: Paths, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return export_fixture(warehouse, tmp_path_factory.mktemp("site-export"))


@pytest.fixture(scope="session")
def node() -> str:
    path = shutil.which("node")
    if path is None:
        pytest.skip("node is not on PATH")
    return path


JS_PRELUDE = r"""
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const SITE = process.argv[2];
const EXPORT_DIR = process.argv[3] || null;
const D = require(path.join(SITE, "dashboard.js"));

function out(value) {
  process.stdout.write(JSON.stringify(value));
}

function tick() {
  return new Promise((resolve) => setImmediate(resolve));
}

class FakeElement {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.attributes = {};
    this.textContent = "";
    this.hidden = false;
    this.listeners = {};
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return name in this.attributes ? this.attributes[name] : null;
  }
  addEventListener(name, fn) {
    (this.listeners[name] = this.listeners[name] || []).push(fn);
  }
}

function fire(el, name) {
  for (const fn of el.listeners[name] || []) fn({ target: el, type: name });
}

function fakeDocument(ids) {
  const elements = {};
  for (const id of ids) {
    elements[id] = new FakeElement("div");
    elements[id].hidden = /notice|error/.test(id);
  }
  const head = new FakeElement("head");
  head.append = (node) => {
    head.children.push(node);
    setImmediate(() => {
      if (typeof node.onerror === "function") {
        node.onerror();
      } else if (typeof node.onload === "function") {
        node.onload();
      }
    });
  };
  return {
    elements,
    head,
    readyState: "complete",
    createElement: (tag) => new FakeElement(tag),
    getElementById: (id) => elements[id] || null,
    addEventListener() {},
  };
}

function textOf(el) {
  return [el.textContent, ...el.children.map(textOf)].join(" ");
}

function exportFetch(dir, log) {
  return (url, options) => {
    log.calls.push({ url, cache: (options && options.cache) || null });
    if (url !== D.MANIFEST_URL && !log.manifestDone) {
      log.early.push(url);
    }
    const file = path.join(dir, url.replace(/^data\//, ""));
    const response = fs.existsSync(file)
      ? { ok: true, status: 200, json: async () => JSON.parse(fs.readFileSync(file, "utf8")) }
      : {
          ok: false,
          status: 404,
          json: async () => {
            throw new Error("no body");
          },
        };
    if (url === D.MANIFEST_URL) {
      return new Promise((resolve) => {
        setTimeout(() => {
          log.manifestDone = true;
          resolve(response);
        }, 20);
      });
    }
    return Promise.resolve(response);
  };
}
"""

NEW_LOG = "const log = { calls: [], early: [], manifestDone: false };\n"
LOAD = NEW_LOG + "const data = await D.loadData(exportFetch(EXPORT_DIR, log));\n"
ATTEMPT = r"""
async function attempt(dir) {
  const log = { calls: [], early: [], manifestDone: false };
  try {
    await D.loadData(exportFetch(dir, log));
    return { ok: true, message: "", calls: log.calls.length };
  } catch (error) {
    return { ok: false, message: String(error.message), calls: log.calls.length };
  }
}
"""


def run_js(node: str, tmp_path: Path, body: str, export_dir: Path | None = None) -> Any:
    script = tmp_path / "harness.js"
    script.write_text(
        JS_PRELUDE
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


def read_manifest(export_dir: Path) -> dict[str, Any]:
    return json.loads((export_dir / "manifest.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def read_logical(export_dir: Path, logical: str) -> Any:
    entry = read_manifest(export_dir)["files"][logical]
    return json.loads((export_dir / entry["file"]).read_text(encoding="utf-8"))


def test_copy_export_copies_the_manifest_and_every_named_file(
    fixture_export: Path, tmp_path: Path
) -> None:
    dest = copy_export(fixture_export, tmp_path / "data")
    manifest = read_manifest(fixture_export)
    names = {entry["file"] for entry in manifest["files"].values()}
    assert {p.name for p in dest.iterdir()} == {"manifest.json", *names}
    for name in names | {"manifest.json"}:
        assert (dest / name).read_bytes() == (fixture_export / name).read_bytes()


def test_every_site_script_passes_node_check(node: str) -> None:
    scripts = sorted(SITE.glob("*.js"))
    assert SITE / "dashboard.js" in scripts
    for script in scripts:
        proc = subprocess.run(
            [node, "--check", str(script)], capture_output=True, text=True, check=False
        )
        assert proc.returncode == 0, proc.stderr


def test_dashboard_is_a_classic_script_without_html_injection() -> None:
    text = (SITE / "dashboard.js").read_text(encoding="utf-8")
    module_lines = [
        line for line in text.splitlines() if line.lstrip().startswith(("import ", "export "))
    ]
    assert module_lines == []
    assert "module.exports" in text
    assert "AccuDashboard" in text
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "console."):
        assert banned not in text, banned


def test_load_data_requests_the_manifest_before_any_other_file(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        LOAD
        + r"""
out({ log, keys: Object.keys(data).sort(), features: data.areas.features.length });
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    manifest = read_manifest(fixture_export)
    calls = result["log"]["calls"]
    assert calls[0] == {"url": "data/manifest.json", "cache": "no-cache"}
    assert result["log"]["early"] == []
    assert len(calls) == 6
    assert {c["url"] for c in calls[1:]} == {
        "data/" + manifest["files"][name]["file"] for name in PAGE_FILES
    }
    assert result["keys"] == ["areas", "changes", "issuance", "manifest", "summary", "trend"]
    assert result["features"] == 5


def test_load_data_reports_a_missing_manifest(node: str, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    body = ATTEMPT + "out(await attempt(EXPORT_DIR));\n"
    result = run_js(node, tmp_path, body, empty)
    assert result["ok"] is False
    assert "data/manifest.json" in result["message"]
    assert "404" in result["message"]
    assert result["calls"] == 1


def test_load_data_refuses_unsafe_or_incomplete_manifests(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    variants = tmp_path / "variants"
    for name in ("missing", "unsafe", "version"):
        shutil.copytree(fixture_export, variants / name)
        manifest_path = variants / name / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if name == "unsafe":
            manifest["files"]["changes.json"]["file"] = "../changes.json"
        elif name == "missing":
            del manifest["files"]["issuance.json"]
        else:
            manifest["format_version"] = 2
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    body = (
        ATTEMPT
        + r"""
const result = {};
for (const name of fs.readdirSync(EXPORT_DIR).sort()) {
  result[name] = await attempt(path.join(EXPORT_DIR, name));
}
out(result);
"""
    )
    result = run_js(node, tmp_path, body, variants)
    assert all(case["ok"] is False for case in result.values())
    assert all(case["calls"] == 1 for case in result.values())
    assert "changes.json" in result["unsafe"]["message"]
    assert "issuance.json" in result["missing"]["message"]
    assert "format_version" in result["version"]["message"]
    assert "2" in result["version"]["message"]


def test_change_flag_and_renderer(node: str, tmp_path: Path, fixture_export: Path) -> None:
    body = (
        LOAD
        + r"""
const flagged = D.withChangeFlag(data.areas);
const trended = D.withChangeFlag(data.areas, data.trend);
out({
  properties: flagged.features.map((f) => f.properties),
  trendProperties: trended.features.map((f) => f.properties),
  expectedClasses: trended.features.map((f) => D.trendClass(data.trend[f.properties.project_id])),
  originalChanged: data.areas.features.map((f) => f.properties.changed),
  renderer: D.projectRenderer(),
  sameGeometry: flagged.features[0].geometry === data.areas.features[0].geometry,
  sameGeometryTrended: trended.features[0].geometry === data.areas.features[0].geometry,
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    properties = result["properties"]
    keys = {"project_id", "name", "method_family", "change_flag", "trend_class"}
    assert all(set(p) == keys for p in properties)
    assert all(p["trend_class"] == "none" for p in properties)
    flags = {p["project_id"]: p["change_flag"] for p in properties}
    assert flags.pop("ERF101339") == "changed"
    assert set(flags.values()) == {"unchanged"}
    assert len(flags) == 4
    trend_properties = result["trendProperties"]
    assert all(set(p) == keys for p in trend_properties)
    classes = {"rising", "flat", "falling", "none"}
    assert all(p["trend_class"] in classes for p in trend_properties)
    assert [p["trend_class"] for p in trend_properties] == result["expectedClasses"]
    assert [p["change_flag"] for p in trend_properties] == [p["change_flag"] for p in properties]
    assert all(isinstance(value, bool) for value in result["originalChanged"])
    assert result["renderer"]["type"] == "unique-value"
    assert result["renderer"]["field"] == "change_flag"
    assert {i["value"] for i in result["renderer"]["uniqueValueInfos"]} == {
        "changed",
        "unchanged",
    }
    assert result["sameGeometry"] is True
    assert result["sameGeometryTrended"] is True


def test_trend_class_boundaries(node: str, tmp_path: Path) -> None:
    body = r"""
const s = (...pairs) => pairs.map(([year, ndvi_median]) => ({ year, ndvi_median }));
out({
  threshold: D.TREND_THRESHOLD,
  flatUp: D.trendClass(s([2020, 0.30], [2021, 0.305])),
  flatDown: D.trendClass(s([2020, 0.50], [2021, 0.495])),
  flatThree: D.trendClass(s([2020, 0.25], [2021, 0.255], [2022, 0.26])),
  rising: D.trendClass(s([2020, 0.30], [2021, 0.306])),
  falling: D.trendClass(s([2020, 0.50], [2021, 0.494])),
  steep: D.trendClass(s([2020, 0.3], [2021, 0.4])),
  constant: D.trendClass(s([2020, 0.4], [2021, 0.4], [2022, 0.4])),
  undef: D.trendClass(undefined),
  nul: D.trendClass(null),
  empty: D.trendClass([]),
  one: D.trendClass(s([2020, 0.3])),
  sameYear: D.trendClass(s([2020, 0.3], [2020, 0.4])),
  nullNdvi: D.trendClass([
    { year: 2020, ndvi_median: 0.3 },
    { year: 2021, ndvi_median: null },
  ]),
});
"""
    result = run_js(node, tmp_path, body)
    assert result.pop("threshold") == 0.005
    expected = {
        "flatUp": "flat",
        "flatDown": "flat",
        "flatThree": "flat",
        "rising": "rising",
        "falling": "falling",
        "steep": "rising",
        "constant": "flat",
        "undef": "none",
        "nul": "none",
        "empty": "none",
        "one": "none",
        "sameYear": "none",
        "nullNdvi": "none",
    }
    assert result == expected


def test_trend_renderer_uses_four_distinct_colours(node: str, tmp_path: Path) -> None:
    body = r"""
out({
  colours: D.TREND_COLOURS,
  change: D.CHANGE_COLOURS,
  renderer: D.trendRenderer(),
  changeRenderer: D.rendererFor("change"),
  projectRenderer: D.projectRenderer(),
  trendFor: D.rendererFor("trend"),
  bogusFor: D.rendererFor("bogus"),
  defaultMode: D.DEFAULT_COLOUR_MODE,
});
"""
    result = run_js(node, tmp_path, body)
    colours = result["colours"]
    assert colours == {
        "rising": [0, 158, 115],
        "falling": [204, 121, 167],
        "flat": [240, 228, 66],
        "none": [94, 114, 128],
    }
    assert len({tuple(rgb) for rgb in colours.values()}) == 4
    assert result["change"] == {"changed": [230, 97, 0], "unchanged": [94, 114, 128]}
    assert result["defaultMode"] == "trend"
    renderer = result["renderer"]
    assert renderer["type"] == "unique-value"
    assert renderer["field"] == "trend_class"
    assert renderer["defaultLabel"] == "Other"
    infos = renderer["uniqueValueInfos"]
    assert [i["value"] for i in infos] == ["rising", "flat", "falling", "none"]
    assert [i["label"] for i in infos] == ["Rising", "Little change", "Falling", "No trend"]
    for info in infos:
        assert info["symbol"]["color"] == [*colours[info["value"]], 0.55]
    assert renderer["defaultSymbol"]["color"] == [*colours["none"], 0.55]
    assert result["changeRenderer"] == result["projectRenderer"]
    assert result["trendFor"]["field"] == "trend_class"
    assert result["bogusFor"]["field"] == "trend_class"


def test_trend_counts_and_legend_items(node: str, tmp_path: Path) -> None:
    body = r"""
const s = (...pairs) => pairs.map(([year, ndvi_median]) => ({ year, ndvi_median }));
const feature = (id) => ({
  type: "Feature",
  geometry: null,
  properties: { project_id: id, name: id, method_family: "x", changed: false },
});
const collection = {
  type: "FeatureCollection",
  features: ["A", "B", "C", "D", "E"].map(feature),
};
const trend = {
  A: s([2020, 0.3], [2021, 0.4]),
  B: s([2020, 0.3], [2021, 0.4]),
  C: s([2020, 0.4], [2021, 0.3]),
  D: s([2020, 0.3], [2021, 0.3]),
};
const flagged = D.withChangeFlag(collection, trend);
const counts = D.trendCounts(flagged);
out({
  counts,
  oneArg: D.trendCounts(D.withChangeFlag(collection)),
  total: flagged.features.length,
  trendItems: D.legendItems("trend", counts),
  changeItems: D.legendItems("change", counts),
  missing: D.legendItems("trend", {}),
});
"""
    result = run_js(node, tmp_path, body)
    counts = result["counts"]
    assert counts == {"rising": 2, "flat": 1, "falling": 1, "none": 1}
    assert sum(counts.values()) == result["total"]
    assert result["oneArg"] == {"rising": 0, "flat": 0, "falling": 0, "none": 5}
    items = result["trendItems"]
    assert [i["cls"] for i in items] == ["rising", "flat", "falling", "none"]
    assert items[0]["label"] == "Rising (slope above +0.005 per year): 2 projects"
    assert items[1]["label"] == "Little change (slope from -0.005 to +0.005 per year): 1 project"
    assert items[2]["label"] == "Falling (slope below -0.005 per year): 1 project"
    assert items[3]["label"] == "No trend (no series or fewer than two years): 1 project"
    assert all(i["label"].endswith("0 projects") for i in result["missing"])
    assert result["changeItems"] == [
        {"cls": "changed", "label": "Changed this month"},
        {"cls": "unchanged", "label": "No register change this month"},
    ]


def test_render_legend_and_apply_colour_mode(node: str, tmp_path: Path) -> None:
    body = r"""
const doc = fakeDocument(["legend"]);
const counts = { rising: 3, flat: 2, falling: 1, none: 4 };
const layer = { renderer: null };
const legend = doc.elements["legend"];
const snapshot = () => ({
  items: legend.children.length,
  tags: legend.children.map((li) => li.tagName),
  swatches: legend.children.map((li) => li.children[0].attributes["class"]),
  text: legend.children.map(textOf),
  field: layer.renderer.field,
});
const change = D.applyColourMode(layer, doc, "change", counts);
const changeState = snapshot();
const trend = D.applyColourMode(layer, doc, "trend", counts);
const trendState = snapshot();
const bogus = D.applyColourMode(layer, doc, "bogus", counts);
const bogusState = snapshot();
out({
  change, changeState, trend, trendState, bogus, bogusState,
  noLegend: D.renderLegend(fakeDocument([]), "trend", counts),
  withLegend: D.renderLegend(doc, "trend", counts),
});
"""
    result = run_js(node, tmp_path, body)
    assert result["change"] == "change"
    assert result["changeState"]["items"] == 2
    assert result["changeState"]["field"] == "change_flag"
    assert result["changeState"]["swatches"] == ["swatch swatch-changed", "swatch swatch-unchanged"]
    assert "Changed this month" in result["changeState"]["text"][0]
    assert result["trend"] == "trend"
    assert result["trendState"]["items"] == 4
    assert result["trendState"]["field"] == "trend_class"
    assert set(result["trendState"]["tags"]) == {"li"}
    assert result["trendState"]["swatches"] == [
        f"swatch swatch-{cls}" for cls in ("rising", "flat", "falling", "none")
    ]
    assert "3 projects" in result["trendState"]["text"][0]
    assert result["bogus"] == "trend"
    assert result["bogusState"]["items"] == 4
    assert result["bogusState"]["field"] == "trend_class"
    assert result["noLegend"] is False
    assert result["withLegend"] is True


def test_issuance_by_year_matches_the_summary(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        LOAD
        + r"""
out({
  years: D.issuanceByYear(data.issuance),
  summary: data.summary,
  byProject: D.issuanceTotalsByProject(data.issuance),
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    years, summary = result["years"], result["summary"]
    total = summary["issuance"]["total_units"]
    assert years["unitTypes"] == sorted(summary["issuance"]["by_unit_type"])
    assert sum(row["total"] for row in years["rows"]) == total
    for row in years["rows"]:
        assert row["total"] == sum(row["byUnit"].values())
    starts = [row["fy_start_year"] for row in years["rows"]]
    assert starts == sorted(set(starts), reverse=True)
    issuance = read_logical(fixture_export, "issuance.json")
    assert len(years["rows"]) == len({row["financial_year"] for row in issuance})
    assert sum(result["byProject"].values()) == total


def test_ndvi_slope(node: str, tmp_path: Path) -> None:
    body = r"""
const base = [
  { year: 2020, ndvi_median: 0.30 },
  { year: 2021, ndvi_median: 0.32 },
  { year: 2022, ndvi_median: 0.34 },
];
out({
  plain: D.ndviSlope(base),
  withNull: D.ndviSlope([...base, { year: 2023, ndvi_median: null }]),
  one: D.ndviSlope([base[0]]),
  empty: D.ndviSlope([]),
  sameYear: D.ndviSlope([
    { year: 2020, ndvi_median: 0.3 },
    { year: 2020, ndvi_median: 0.4 },
  ]),
});
"""
    result = run_js(node, tmp_path, body)
    assert result["plain"] == pytest.approx(0.02)
    assert result["withNull"] == pytest.approx(0.02)
    assert result["one"] is None
    assert result["empty"] is None
    assert result["sameYear"] is None


def test_popup_shows_change_issuance_and_ndvi_and_escapes_html(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        LOAD
        + r"""
const html = D.popupHtml(
  {
    project_id: "ERF101339",
    name: "Ichthys <b>x</b>",
    method_family: "plantation forestry",
    change_flag: "changed",
  },
  data
);
const none = D.popupHtml(
  { project_id: "NOPE", name: "n", method_family: "m", change_flag: "unchanged" },
  data
);
out({ html, none });
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    html = result["html"]
    assert "ERF101339" in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html
    assert "<b>x</b>" not in html
    for text in ("is_revoked", "NDVI", "per year"):
        assert text in html
    series = read_logical(fixture_export, "trend-by-project.json")["ERF101339"]
    assert str(series[0]["year"]) in html
    assert str(series[-1]["year"]) in html
    issuance = read_logical(fixture_export, "issuance.json")
    total = sum(r["units_issued"] for r in issuance if r["project_id"] == "ERF101339")
    assert f"{total:,}" in html
    assert "No NDVI trend" in result["none"]
    assert "No register change" in result["none"]


def test_popup_says_where_the_trend_was_measured(node: str, tmp_path: Path) -> None:
    body = r"""
const point = (year, extent) => {
  const p = { year, ndvi_median: 0.5 + (year - 2020) * 0.01, valid_fraction: 0.9,
    observation_count: 10 };
  if (extent !== "absent") p.extent = extent;
  return p;
};
const popup = (series) => D.popupHtml(
  { project_id: "P1", name: "n", method_family: "environmental plantings" },
  { trend: { P1: series }, changes: [], issuance: [] }
);
out({
  allCea: popup([point(2020, "cea"), point(2021, "cea"), point(2022, "cea")]),
  allArea: popup([point(2020, "project_area"), point(2021, "project_area")]),
  mixed: popup([point(2020, "cea"), point(2021, "project_area")]),
  missing: popup([point(2020, "absent"), point(2021, null), point(2022, "")]),
  single: popup([point(2020, "cea")]),
  singleArea: popup([point(2020, "project_area")]),
  direct: {
    cea: D.extentSentence([{ extent: "cea" }, { extent: "cea" }]),
    area: D.extentSentence([{ extent: "project_area" }, {}]),
    mixed: D.extentSentence([{ extent: "cea" }, { extent: null }]),
  },
});
"""
    result = run_js(node, tmp_path, body)
    cea = "Measured inside the project&#39;s Carbon Estimation Areas."
    area = "Measured over the whole project area."
    mix = "Measured over a mix of Carbon Estimation Areas and the whole project area."
    assert cea in result["allCea"]
    assert "Measured over" not in result["allCea"]
    assert area in result["allArea"]
    assert "Carbon Estimation Areas" not in result["allArea"]
    assert mix in result["mixed"]
    assert area in result["missing"]
    assert "Carbon Estimation Areas" not in result["missing"]
    for key, sentence in (("allCea", cea), ("allArea", area), ("mixed", mix)):
        html = result[key]
        trend_at = html.index("NDVI median trend:")
        assert trend_at < html.index(sentence) < html.index("<table>")
    assert "not enough years" in result["single"]
    assert cea in result["single"]
    assert result["single"].index(cea) < result["single"].index("<table>")
    assert area in result["singleArea"]
    assert result["direct"] == {
        "cea": "Measured inside the project's Carbon Estimation Areas.",
        "area": area,
        "mixed": mix,
    }


def test_popup_gives_the_reason_there_is_no_trend(node: str, tmp_path: Path) -> None:
    body = r"""
const popup = (family) => D.popupHtml(
  { project_id: "P9", name: "n", method_family: family },
  { trend: {}, changes: [], issuance: [] }
);
out({
  planting: popup("environmental plantings"),
  forestry: popup("plantation forestry"),
  spaced: popup("  Plantation Forestry "),
  soil: popup("soil carbon"),
  hir: popup("HIR"),
  savanna: popup("savanna"),
  undef: popup(undefined),
  nul: popup(null),
  hostile: popup("<b>x</b>"),
  direct: [D.noTrendReason("environmental plantings"), D.noTrendReason(null)],
});
"""
    result = run_js(node, tmp_path, body)
    base = "No NDVI trend for this project."
    left_out = "It was left out of the Sentinel-2 run."
    only = "NDVI is measured only for environmental plantings and plantation forestry projects."
    for key in ("planting", "forestry", "spaced"):
        assert base in result[key]
        assert left_out in result[key]
        assert "NDVI is measured only" not in result[key]
    for key in ("soil", "hir", "savanna", "undef", "nul", "hostile"):
        assert base in result[key]
        assert only in result[key]
        assert "left out" not in result[key]
    hostile = result["hostile"]
    assert "<b>x</b>" not in hostile
    assert hostile.count("&lt;b&gt;x&lt;/b&gt;") == 1
    assert "Method family: &lt;b&gt;x&lt;/b&gt;" in hostile
    assert result["direct"] == [left_out, only]


def test_crs_note_records_every_crs_and_the_transformation(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = LOAD + "out(D.crsNote(data.manifest));\n"
    note = run_js(node, tmp_path, body, fixture_export)
    areas = read_manifest(fixture_export)["files"]["project-areas.geojson"]
    expected = (
        "EPSG:7844",
        "EPSG:4326",
        "EPSG:3857",
        "EPSG:3577",
        "0.0001",
        "degree",
        "metre",
        "2026-09-17",
        areas["transformation"],
    )
    for text in expected:
        assert text in note, text


def test_watch_basemap_reports_a_blocked_basemap_once(node: str, tmp_path: Path) -> None:
    body = r"""
function view(basemap) {
  const handlers = {};
  return {
    handlers,
    map: { basemap, layers: [{ id: "projects" }] },
    on(name, fn) {
      handlers[name] = fn;
      return { remove() {} };
    },
  };
}
const loadedAll = () => Promise.resolve();
async function scenario(basemap, after) {
  const reasons = [];
  const v = view(basemap);
  await D.watchBasemap(v, (reason) => reasons.push(reason));
  if (after) {
    after(v);
  }
  await tick();
  return reasons;
}
const L = { loadStatus: "loaded" };
const result = {};
result["no-key"] = await scenario(null);
result["rejects"] = await scenario({
  baseLayers: [],
  referenceLayers: [],
  loadAll: () => Promise.reject(new Error("Invalid token")),
});
result["failed-layer"] = await scenario({
  baseLayers: [{ loadStatus: "failed" }],
  referenceLayers: [],
  loadAll: loadedAll,
});
result["collection"] = await scenario({
  baseLayers: { toArray: () => [{ loadStatus: "failed" }] },
  referenceLayers: null,
  loadAll: loadedAll,
});
result["layerview-twice"] = await scenario(
  { baseLayers: [L], referenceLayers: [], loadAll: loadedAll },
  (v) => {
    const handler = v.handlers["layerview-create-error"];
    handler({ layer: L, error: new Error("x") });
    handler({ layer: L, error: new Error("x") });
  }
);
result["other-layer"] = await scenario(
  { baseLayers: [L], referenceLayers: [], loadAll: loadedAll },
  (v) => v.handlers["layerview-create-error"]({ layer: { id: "projects" } })
);
result["load-only"] = await scenario({
  baseLayers: [],
  referenceLayers: [],
  load: () => Promise.reject(new Error("x")),
});
result["ok"] = await scenario({ baseLayers: [L], referenceLayers: [], loadAll: loadedAll });
out(result);
"""
    result = run_js(node, tmp_path, body)
    assert result == {
        "no-key": ["no-key"],
        "rejects": ["load-failed"],
        "failed-layer": ["load-failed"],
        "collection": ["load-failed"],
        "layerview-twice": ["load-failed"],
        "other-layer": [],
        "load-only": ["load-failed"],
        "ok": [],
    }


def test_basemap_notice_shows_and_leaves_the_project_layer(node: str, tmp_path: Path) -> None:
    body = r"""
const doc = fakeDocument(["basemap-notice"]);
const calls = [];
const map = {
  layers: [{ id: "projects" }],
  basemap: {
    baseLayers: [],
    referenceLayers: [],
    loadAll: () => Promise.reject(new Error("Invalid token")),
  },
  add: () => calls.push("add"),
  remove: () => calls.push("remove"),
  removeAll: () => calls.push("removeAll"),
  removeMany: () => calls.push("removeMany"),
};
await D.watchBasemap({ map, on() { return { remove() {} }; } }, (r) => D.showBasemapNotice(doc, r));
await tick();
const notice = doc.elements["basemap-notice"];
out({
  hidden: notice.hidden,
  text: notice.textContent,
  expected: D.BASEMAP_NOTICES["load-failed"],
  layers: map.layers.map((layer) => layer.id),
  calls,
  withoutElement: D.showBasemapNotice(fakeDocument([]), "no-key"),
});
"""
    result = run_js(node, tmp_path, body)
    assert result["hidden"] is False
    assert result["text"] == result["expected"]
    assert "Project areas are still drawn" in result["text"]
    assert result["layers"] == ["projects"]
    assert result["calls"] == []
    assert result["withoutElement"] is False


def test_render_page_fills_summary_tables_and_downloads(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        LOAD
        + r"""
const ids = ["as-of", "summary", "changes-table", "issuance-table", "crs-note", "downloads"];
const doc = fakeDocument(ids);
D.renderPage(doc, data);
function describeTable(id) {
  const [thead, tbody] = doc.elements[id].children;
  const heads = thead.children[0].children;
  return {
    tags: doc.elements[id].children.map((c) => c.tagName),
    headers: heads.map((th) => th.textContent),
    scopes: heads.map((th) => th.getAttribute("scope")),
    rows: tbody.children.length,
  };
}
out({
  asOf: doc.elements["as-of"].textContent,
  summary: textOf(doc.elements["summary"]),
  pairs: doc.elements["summary"].children.map((c) => ({
    tag: c.tagName,
    inner: c.children.map((k) => k.tagName),
  })),
  changes: describeTable("changes-table"),
  issuance: describeTable("issuance-table"),
  links: doc.elements["downloads"].children.map((li) => ({
    href: li.children[0].getAttribute("href"),
    text: li.children[0].textContent,
  })),
  crs: doc.elements["crs-note"].textContent,
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    manifest = read_manifest(fixture_export)
    assert result["asOf"] == "2026-11-20"
    for text in ("21", "1,815,342", "2026-11-20"):
        assert text in result["summary"], text
    assert result["pairs"] == [{"tag": "div", "inner": ["dt", "dd"]}] * 6
    changes, issuance = result["changes"], result["issuance"]
    assert changes["tags"] == ["thead", "tbody"]
    assert issuance["tags"] == ["thead", "tbody"]
    assert changes["headers"] == [
        "Project",
        "Name",
        "Change",
        "Columns changed",
        "Method",
        "Proponent",
        "Revoked",
    ]
    assert changes["rows"] == 4
    assert issuance["headers"] == ["Financial year", "KACCU", "NKACCU", "Total"]
    years = {r["financial_year"] for r in read_logical(fixture_export, "issuance.json")}
    assert issuance["rows"] == len(years)
    assert set(changes["scopes"] + issuance["scopes"]) == {"col"}
    files = manifest["files"]
    assert [link["href"] for link in result["links"]] == [
        "data/" + files[key]["file"] for key in sorted(files)
    ]
    assert len(result["links"]) == 9
    assert result["crs"] != ""


def test_render_table_shows_the_empty_text(node: str, tmp_path: Path) -> None:
    body = r"""
const doc = fakeDocument(["t"]);
const columns = [{ key: "a", label: "A" }];
const returned = D.renderTable(doc, "t", columns, [], "Nothing here.");
const tbody = doc.elements["t"].children[1];
const cell = tbody.children[0].children[0];
out({
  returned,
  rows: tbody.children.length,
  cells: tbody.children[0].children.length,
  colspan: cell.getAttribute("colspan"),
  text: cell.textContent,
  missing: D.renderTable(doc, "missing", columns, [], "Nothing here."),
});
"""
    result = run_js(node, tmp_path, body)
    assert result == {
        "returned": True,
        "rows": 1,
        "cells": 1,
        "colspan": "1",
        "text": "Nothing here.",
        "missing": False,
    }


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
    D.dataFileUrl("x", entry);
    messages.push(null);
  } catch (error) {
    messages.push(String(error.message));
  }
}
out({ good: D.dataFileUrl("x", { file: "summary-0123abcd.json" }), messages });
"""
    result = run_js(node, tmp_path, body)
    assert result["good"] == "data/summary-0123abcd.json"
    assert len(result["messages"]) == 8
    for message in result["messages"]:
        assert message is not None
        assert "x" in message


class PageParser(html.parser.HTMLParser):
    """Records every start tag in order and the text of each p inside footer#credits."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.credits: list[str] = []
        self._in_footer = False
        self._paragraph: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        self.tags.append((tag, attributes))
        if tag == "footer" and attributes.get("id") == "credits":
            self._in_footer = True
        elif tag == "p" and self._in_footer:
            self._paragraph = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "footer":
            self._in_footer = False
        elif tag == "p" and self._paragraph is not None:
            self.credits.append(" ".join("".join(self._paragraph).split()))
            self._paragraph = None

    def handle_data(self, data: str) -> None:
        if self._paragraph is not None:
            self._paragraph.append(data)


def parse_index() -> PageParser:
    parser = PageParser()
    parser.feed((SITE / "index.html").read_text(encoding="utf-8"))
    return parser


EXACT_SDK_URL = re.compile(r"https://js\.arcgis\.com/(\d+)\.(\d+)\.(\d+)/")


def sdk_version(url: str) -> str | None:
    match = EXACT_SDK_URL.match(url)
    return ".".join(match.groups()) if match else None


def committable_site_files() -> list[Path]:
    proc = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "site"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    files = []
    for name in proc.stdout.decode("utf-8").split("\0"):
        if not name or not (ROOT / name).is_file():
            continue
        try:
            (ROOT / name).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        files.append(ROOT / name)
    return files


def is_ignored(path: str) -> bool:
    proc = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT, check=False)
    return proc.returncode == 0


KEY_PATTERNS = (
    re.compile(r"AAP[A-Z][A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?i)api_?key\s*[:=]\s*[\"'][^\"']{20,}[\"']"),
    re.compile(r"(?i)[?&]token=[A-Za-z0-9_.\-]{20,}"),
)


def site_text(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def sdk_urls() -> list[tuple[str, str, dict[str, str | None]]]:
    urls = []
    for tag, attrs in parse_index().tags:
        url = attrs.get("src") if tag == "script" else attrs.get("href") if tag == "link" else None
        if url and url.startswith("https://js.arcgis.com/"):
            urls.append((tag, url, attrs))
    return urls


def test_index_loads_the_sdk_from_js_arcgis_com_at_an_exact_version() -> None:
    urls = sdk_urls()
    assert urls
    versions = {sdk_version(url) for _, url, _ in urls}
    assert None not in versions
    assert len(versions) == 1
    assert any(tag == "script" and attrs.get("type") == "module" for tag, _, attrs in urls)


@pytest.mark.parametrize(
    "url",
    [
        "https://js.arcgis.com/5.1/",
        "https://js.arcgis.com/5/",
        "https://js.arcgis.com/next/",
        "https://js.arcgis.com/latest/",
        "https://js.arcgis.com/5.x/",
        "https://js.arcgis.com/5.1.x/",
        "https://js.arcgis.com/5.1.27-next.3/",
    ],
)
def test_exact_version_check_rejects_floating_versions(url: str) -> None:
    assert sdk_version(url) is None


def test_exact_version_check_accepts_an_exact_patch() -> None:
    assert sdk_version("https://js.arcgis.com/5.1.27/") == "5.1.27"
    assert sdk_version("https://js.arcgis.com/5.1.27/esri/themes/light/main.css") == "5.1.27"


def test_index_loads_config_dashboard_and_app_after_the_sdk_in_order() -> None:
    tags = parse_index().tags
    scripts = [attrs for tag, attrs in tags if tag == "script"]
    assert all(attrs.get("src") for attrs in scripts)
    srcs = [attrs["src"] for attrs in scripts]
    assert len(srcs) == 4
    assert srcs[0] is not None and sdk_version(srcs[0]) is not None
    assert srcs[1:] == ["config.js", "dashboard.js", "app.js"]
    assert all("defer" in attrs for attrs in scripts[1:])
    styles = [
        attrs["href"] for tag, attrs in tags if tag == "link" and attrs.get("rel") == "stylesheet"
    ]
    assert len(styles) == 2
    assert styles[0] is not None and styles[0].endswith("/esri/themes/light/main.css")
    assert sdk_version(styles[0]) is not None
    assert styles[1] == "style.css"


def test_page_hard_codes_no_data_file_but_the_manifest() -> None:
    names = ["index.html", *(p.name for p in sorted(SITE.glob("*.js")))]
    found = set()
    for name in names:
        found |= set(re.findall(r"(?<![A-Za-z0-9_./-])data/[A-Za-z0-9_.-]+", site_text(name)))
    assert "data/manifest.json" in found
    assert found <= {"data/manifest.json"}


def test_credits_name_cer_dea_and_esri_with_licences() -> None:
    credits = parse_index().credits
    assert credits
    assert [c for c in credits if "Clean Energy Regulator" in c and "CC BY 4.0" in c]
    assert [c for c in credits if "Digital Earth Australia" in c and "CC BY 4.0" in c]
    assert [c for c in credits if "Powered by Esri" in c]
    for paragraph in credits:
        if "Clean Energy Regulator" in paragraph and "not endorsed" not in paragraph.lower():
            assert "CC BY 4.0" in paragraph
        if "Digital Earth Australia" in paragraph:
            assert "CC BY 4.0" in paragraph


def test_dea_credit_carries_the_published_copernicus_acknowledgment() -> None:
    dea = [c for c in parse_index().credits if "Digital Earth Australia" in c]
    assert len(dea) == 1
    assert dea[0].endswith("Contains modified Copernicus Sentinel data 2015-present.")
    assert "Copernicus Sentinel data." not in dea[0]


def test_attribution_widget_is_not_disabled() -> None:
    patterns = (
        r"hide-?attribution",
        r"attribution-?mode",
        r"esri-attribution",
        r"attribution\s*[:=]\s*false",
    )
    for name in ("index.html", "style.css", *(p.name for p in sorted(SITE.glob("*.js")))):
        text = site_text(name)
        for pattern in patterns:
            assert not re.search(pattern, text, re.IGNORECASE), (name, pattern)
        if name.endswith(".js"):
            assert not re.search(r"\bui\s*[.:]", text, re.IGNORECASE), (name, "ui")


def test_basemap_notice_element_and_handler_are_wired() -> None:
    by_id = {attrs["id"]: attrs for _, attrs in parse_index().tags if attrs.get("id")}
    assert "hidden" in by_id["basemap-notice"]
    assert by_id["basemap-notice"].get("role") == "status"
    for element_id in (
        "map-notice",
        "data-error",
        "map",
        "summary",
        "changes-table",
        "issuance-table",
        "crs-note",
        "downloads",
        "credits",
    ):
        assert element_id in by_id, element_id
    app = site_text("app.js")
    assert "watchBasemap(" in app
    assert "showBasemapNotice(" in app
    assert re.search(r"layers:\s*\[\s*projectLayer\s*\]", app)
    assert '"basemap-notice"' in site_text("dashboard.js")
    for script in sorted(SITE.glob("*.js")):
        assert not re.search(r"\.remove(All|Many)?\(", script.read_text(encoding="utf-8")), (
            script.name
        )


def test_key_patterns_catch_a_synthetic_key() -> None:
    samples = [
        "AAPT" + "a1" * 30,
        'arcgisApiKey: "' + "x" * 40 + '"',
        "?token=" + "y" * 30,
    ]
    for sample in samples:
        assert any(pattern.search(sample) for pattern in KEY_PATTERNS), sample


def test_no_arcgis_api_key_in_committable_site_files() -> None:
    files = committable_site_files()
    names = {p.name for p in files}
    assert {"index.html", "config.js"} <= names
    for file in files:
        text = file.read_text(encoding="utf-8")
        for pattern in KEY_PATTERNS:
            assert not pattern.search(text), (file.name, pattern.pattern)


def test_local_config_and_preview_data_are_gitignored() -> None:
    for ignored in (
        "site/config.local.js",
        "site/data/manifest.json",
        "site/data/summary-0123abcd.json",
    ):
        assert is_ignored(ignored), ignored
    for tracked in (
        "site/config.js",
        "site/index.html",
        "site/app.js",
        "site/dashboard.js",
        "site/style.css",
        "site/README.md",
    ):
        assert not is_ignored(tracked), tracked


def test_config_js_ships_without_a_key() -> None:
    text = site_text("config.js")
    assert re.search(r"window\.ACCU_TRACKER_CONFIG\s*=\s*\{\s*arcgisApiKey:\s*\"\"\s*\}", text)


def test_readme_gives_the_local_preview_command() -> None:
    text = site_text("README.md")
    for needle in (
        "python -m http.server",
        "--directory site",
        "python -m tests.test_site site/data",
        "config.local.js",
    ):
        assert needle in text, needle


def test_site_files_have_no_home_paths_or_email_addresses() -> None:
    email = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    for file in committable_site_files():
        text = file.read_text(encoding="utf-8")
        assert "/Users/" not in text, file.name
        assert "/home/" not in text, file.name
        assert not email.search(text), file.name


APP_HARNESS = r"""
const quietConsole = { log() {}, info() {}, warn() {}, error() {} };
const PAGE_IDS = [
  "as-of", "summary", "changes-table", "issuance-table", "crs-note", "downloads",
  "basemap-notice", "map-notice", "data-error", "map", "colour-by", "legend",
];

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
    }
    on(name, fn) {
      this.handlers[name] = fn;
      return { remove() {} };
    }
    goTo() {
      record.goTo += 1;
      return Promise.resolve();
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

async function runApp({
  hostname = "dashboard.example",
  apiKey,
  withSdk = true,
  basemapFails = true,
  exportDir = EXPORT_DIR,
} = {}) {
  const record = {
    imports: [], layers: [], maps: [], mapInstances: [], views: [], mutations: [], goTo: 0,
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
  for (const name of ["dashboard.js", "config.js"]) {
    vm.runInContext(fs.readFileSync(path.join(SITE, name), "utf8"), sandbox, { filename: name });
  }
  if (apiKey !== undefined) sandbox.ACCU_TRACKER_CONFIG = { arcgisApiKey: apiKey };
  const appSource = fs.readFileSync(path.join(SITE, "app.js"), "utf8");
  vm.runInContext(appSource, sandbox, { filename: "app.js" });
  const status = await sandbox.AccuApp.ready;
  for (let i = 0; i < 5; i += 1) await tick();
  return { status, record, log, doc, sdk: sandbox.$arcgis };
}

function notice(doc, id) {
  return { hidden: doc.elements[id].hidden, text: doc.elements[id].textContent };
}
"""

SDK_SPECS = [
    "@arcgis/core/config.js",
    "@arcgis/core/Map.js",
    "@arcgis/core/views/MapView.js",
    "@arcgis/core/layers/GeoJSONLayer.js",
]


def test_app_reads_the_manifest_first_and_adds_the_project_layer_without_a_key(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        APP_HARNESS
        + r"""
const { status, record, log, doc, sdk } = await runApp({});
const layer = record.layers[0];
const popup = layer.popupTemplate.content({
  graphic: {
    attributes: { project_id: "ERF101339", name: "N", method_family: "m", change_flag: "changed" },
  },
});
out({
  status,
  firstUrl: log.calls[0].url,
  early: log.early,
  imports: record.imports,
  basemapId: record.maps[0].basemapId,
  layerCount: record.mapInstances[0].layers.length,
  sameLayer: record.mapInstances[0].layers[0] === layer,
  layerUrl: layer.url,
  rendererField: layer.renderer.field,
  copyright: layer.copyright,
  popup,
  view: record.views[0],
  apiKey: sdk.esriConfig.apiKey === undefined ? "undefined" : sdk.esriConfig.apiKey,
  basemapNotice: notice(doc, "basemap-notice"),
  expectedNotice: D.BASEMAP_NOTICES["no-key"],
  mapNotice: notice(doc, "map-notice"),
  goTo: record.goTo,
  changeRows: doc.elements["changes-table"].children[1].children.length,
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    assert result["status"] == "map"
    assert result["firstUrl"] == "data/manifest.json"
    assert result["early"] == []
    assert result["imports"] == SDK_SPECS
    assert result["basemapId"] is None
    assert result["layerCount"] == 1
    assert result["sameLayer"] is True
    assert result["layerUrl"].startswith("blob:")
    assert result["rendererField"] == "trend_class"
    assert "Clean Energy Regulator" in result["copyright"]
    assert isinstance(result["popup"], str)
    assert "ERF101339" in result["popup"]
    assert "NDVI" in result["popup"]
    view = result["view"]
    assert view["container"] == "map"
    assert view["spatialReference"]["wkid"] == 3857
    assert view["zoom"] == 4
    assert result["apiKey"] == "undefined"
    assert result["basemapNotice"] == {"hidden": False, "text": result["expectedNotice"]}
    assert result["mapNotice"]["hidden"] is True
    assert result["goTo"] == 1
    assert result["changeRows"] == 4


def test_app_keeps_the_project_layer_when_the_basemap_is_refused(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        APP_HARNESS
        + r"""
const refused = await runApp({ apiKey: "test-key" });
const layer = refused.record.layers[0];
const loaded = await runApp({ apiKey: "test-key", basemapFails: false });
out({
  status: refused.status,
  apiKey: refused.sdk.esriConfig.apiKey,
  basemapId: refused.record.maps[0].basemapId,
  notice: notice(refused.doc, "basemap-notice"),
  expected: D.BASEMAP_NOTICES["load-failed"],
  onlyLayer: refused.record.mapInstances[0].layers.length === 1
    && refused.record.mapInstances[0].layers[0] === layer,
  mutations: refused.record.mutations,
  loadedNotice: notice(loaded.doc, "basemap-notice"),
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    assert result["status"] == "map"
    assert result["apiKey"] == "test-key"
    assert result["basemapId"] == "arcgis/light-gray"
    assert result["notice"] == {"hidden": False, "text": result["expected"]}
    assert result["onlyLayer"] is True
    assert result["mutations"] == []
    assert result["loadedNotice"]["hidden"] is True


def test_app_without_the_sdk_shows_the_map_notice_and_still_renders_tables(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        APP_HARNESS
        + r"""
const { status, doc } = await runApp({ withSdk: false });
out({
  status,
  mapNotice: notice(doc, "map-notice"),
  basemapNotice: notice(doc, "basemap-notice"),
  changeRows: doc.elements["changes-table"].children[1].children.length,
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    assert result["status"] == "no-sdk"
    assert result["mapNotice"]["hidden"] is False
    assert "js.arcgis.com" in result["mapNotice"]["text"]
    assert result["basemapNotice"]["hidden"] is True
    assert result["changeRows"] == 4


def test_app_with_no_manifest_shows_the_data_error_and_skips_the_map(
    node: str, tmp_path: Path
) -> None:
    empty = tmp_path / "empty-export"
    empty.mkdir()
    body = (
        APP_HARNESS
        + r"""
const { status, record, doc } = await runApp({});
out({ status, dataError: notice(doc, "data-error"), imports: record.imports });
"""
    )
    result = run_js(node, tmp_path, body, empty)
    assert result["status"] == "no-data"
    assert result["dataError"]["hidden"] is False
    assert "data/manifest.json" in result["dataError"]["text"]
    assert result["imports"] == []


def test_app_loads_config_local_js_only_on_localhost(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        APP_HARNESS
        + r"""
const results = {};
for (const hostname of ["127.0.0.1", "localhost", "dashboard.example"]) {
  const { status, doc } = await runApp({ hostname });
  results[hostname] = { status, srcs: doc.head.children.map((child) => child.src) };
}
out(results);
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    assert result["127.0.0.1"] == {"status": "map", "srcs": ["config.local.js"]}
    assert result["localhost"] == {"status": "map", "srcs": ["config.local.js"]}
    assert result["dashboard.example"]["srcs"] == []


if __name__ == "__main__":
    print(build_preview_data(Path(sys.argv[1]).resolve()))


def test_index_has_colour_by_control() -> None:
    parser = parse_index()
    selects = [
        attrs for tag, attrs in parser.tags if tag == "select" and attrs.get("id") == "colour-by"
    ]
    assert len(selects) == 1
    options = [attrs for tag, attrs in parser.tags if tag == "option"]
    assert [o.get("value") for o in options] == ["trend", "change"]
    assert "selected" in options[0]
    assert "selected" not in options[1]
    assert ("label", {"for": "colour-by"}) in [
        (tag, attrs) for tag, attrs in parser.tags if tag == "label"
    ]
    legends = [attrs for tag, attrs in parser.tags if tag == "ul" and attrs.get("id") == "legend"]
    assert len(legends) == 1
    assert "legend" in (legends[0].get("class") or "").split()
    text = site_text("index.html")
    option_text = re.findall(r"<option[^>]*>([^<]*)</option>", text)
    assert option_text == ["NDVI trend", "Register change"]
    subtitle = re.search(r'<p class="subtitle">(.*?)</p>', text, re.S)
    assert subtitle is not None
    assert "NDVI trend" in subtitle.group(1)
    assert "Colour by" in subtitle.group(1)
    assert 'id="as-of"' in subtitle.group(1)
    meta = re.search(r'<meta name="description" content="([^"]*)"', text)
    assert meta is not None
    assert "NDVI trend" in meta.group(1)
    assert "coloured by this month's register changes," not in text


def test_app_switches_colour_without_fetching(
    node: str, tmp_path: Path, fixture_export: Path
) -> None:
    body = (
        APP_HARNESS
        + r"""
const { record, log, doc } = await runApp({});
const layer = record.layers[0];
const legend = doc.elements["legend"];
const select = doc.elements["colour-by"];
const state = () => ({
  field: layer.renderer.field,
  items: legend.children.length,
  text: legend.children.map(textOf),
  calls: log.calls.length,
  layers: record.layers.length,
  maps: record.maps.length,
  views: record.views.length,
  value: select.value,
  swatches: legend.children.map((li) => li.children[0].attributes["class"]),
});
const initial = state();
const afterLoad = log.calls.length;
const expectedData = await D.loadData(
  exportFetch(EXPORT_DIR, { calls: [], early: [], manifestDone: false })
);
const expected = D.trendCounts(D.withChangeFlag(expectedData.areas, expectedData.trend));
select.value = "change";
fire(select, "change");
const change = state();
select.value = "trend";
fire(select, "change");
const back = state();
out({
  initial,
  afterLoad,
  change,
  back,
  expected,
  listeners: (select.listeners.change || []).length,
});
"""
    )
    result = run_js(node, tmp_path, body, fixture_export)
    areas = read_logical(fixture_export, "project-areas.geojson")
    total = len(areas["features"])
    initial = result["initial"]
    assert result["listeners"] == 1
    assert initial["value"] == "trend"
    assert initial["field"] == "trend_class"
    assert initial["items"] == 4
    legend_text = " ".join(initial["text"])
    assert "+0.005" in legend_text
    assert "-0.005" in legend_text
    counts = [int(n) for n in re.findall(r"(\d+) projects?", legend_text)]
    assert len(counts) == 4
    assert sum(counts) == total
    expected = result["expected"]
    assert counts == [
        expected["rising"],
        expected["flat"],
        expected["falling"],
        expected["none"],
    ]
    assert counts[0] > 0
    assert counts[1] > 0
    change = result["change"]
    assert change["field"] == "change_flag"
    assert change["items"] == 2
    assert "Changed this month" in change["text"][0]
    assert "No register change this month" in change["text"][1]
    assert change["calls"] == result["afterLoad"]
    back = result["back"]
    assert back["field"] == "trend_class"
    assert back["items"] == 4
    assert back["text"] == initial["text"]
    assert back["calls"] == result["afterLoad"]
    for step in (initial, change, back):
        assert step["layers"] == 1
        assert step["maps"] == 1
        assert step["views"] == 1


def css_rgb(selector: str) -> list[int]:
    css = site_text("style.css")
    block = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert block is not None, selector
    colour = re.search(r"background:\s*rgb\((\d+)\s+(\d+)\s+(\d+)\)", block.group(1))
    assert colour is not None, selector
    return [int(n) for n in colour.groups()]


def test_swatch_css_matches_the_trend_colours(node: str, tmp_path: Path) -> None:
    colours = run_js(node, tmp_path, "out({ trend: D.TREND_COLOURS, change: D.CHANGE_COLOURS });")
    for cls, rgb in colours["trend"].items():
        assert css_rgb(f".swatch-{cls}") == rgb, cls
    for cls, rgb in colours["change"].items():
        assert css_rgb(f".swatch-{cls}") == rgb, cls


def test_readme_describes_the_colour_switch() -> None:
    text = site_text("README.md")
    for needle in (
        "Colour by",
        "+0.005",
        "-0.005",
        "trend_class",
        "Carbon Estimation Areas",
        "It was left out of the Sentinel-2 run.",
    ):
        assert needle in text, needle
    assert "—" not in text


def test_readme_names_no_person() -> None:
    text = site_text("README.md")
    assert re.search(r"jarrod", text, re.IGNORECASE) is None
