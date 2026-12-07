// Page logic for site/index.html; no SDK; tested under node by tests/test_site.py.
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module && module.exports) {
    module.exports = api;
  } else {
    root.AccuDashboard = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const MANIFEST_URL = "data/manifest.json";
  const DATA_DIR = "data/";
  const FORMAT_VERSION = 1;
  const REQUIRED_FILES = Object.freeze({
    summary: "summary.json",
    trend: "trend-by-project.json",
    changes: "changes.json",
    issuance: "issuance.json",
    areas: "project-areas.geojson",
  });
  const BASEMAP = "arcgis/light-gray";
  const WA_CENTER = Object.freeze([122.5, -25.5]);
  const WA_ZOOM = 4;
  const VIEW_WKID = 3857;
  const CHANGE_COLOURS = Object.freeze({
    changed: Object.freeze([230, 97, 0]),
    unchanged: Object.freeze([94, 114, 128]),
  });
  // The class comes from the export (trend_class, set in dbt by marts.fct_vegetation_summary);
  // the page never recomputes it. Same classes, labels and colours as site/offsets.js.
  const TREND_CLASSES = Object.freeze(["rising", "falling", "no_clear_trend", "not_tested"]);
  const TREND_COLOURS = Object.freeze({
    rising: Object.freeze([0, 158, 115]),
    falling: Object.freeze([204, 121, 167]),
    no_clear_trend: Object.freeze([220, 220, 220]),
    // not_tested has no fill: this is its outline colour.
    not_tested: Object.freeze([40, 40, 40]),
  });
  const TREND_OUTLINES = Object.freeze({
    rising: Object.freeze([0, 158, 115]),
    falling: Object.freeze([204, 121, 167]),
    no_clear_trend: Object.freeze([90, 90, 90]),
    not_tested: Object.freeze([40, 40, 40]),
  });
  // Opacity of every filled trend symbol; not_tested is unfilled (alpha 0).
  const TREND_FILL_ALPHA = 0.9;
  const TREND_LABELS = Object.freeze({
    rising: "Rising",
    falling: "Falling",
    no_clear_trend: "No clear trend",
    not_tested: "Not tested",
  });
  // These mirror dbt vars offset_trend_alpha and offset_trend_min_years in
  // dbt/dbt_project.yml and are used for the legend and popup text only; the class comes from dbt.
  const TREND_ALPHA = 0.1;
  const TREND_MIN_YEARS = 4;
  const DEFAULT_COLOUR_MODE = "trend";
  const LAYER_COPYRIGHT = "Clean Energy Regulator (CC BY 4.0)";
  const BASEMAP_NOTICES = Object.freeze({
    "no-key": "Basemap not shown: no ArcGIS API key is configured. Project areas are still drawn.",
    "load-failed":
      "Basemap could not load: the ArcGIS key was refused or this month's basemap allowance " +
      "is used up. Project areas are still drawn.",
  });

  const SAFE_FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

  function escapeHtml(value) {
    if (value === null || value === undefined) {
      return "";
    }
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNumber(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    return Number(value).toLocaleString("en-AU");
  }

  function dataFileUrl(logical, entry) {
    const file = entry && typeof entry === "object" ? entry.file : undefined;
    if (typeof file !== "string" || !SAFE_FILE_NAME.test(file) || file.includes("..")) {
      throw new Error("manifest entry '" + logical + "' has an unsafe or missing file name");
    }
    return DATA_DIR + file;
  }

  async function loadData(fetchFn) {
    const response = await fetchFn(MANIFEST_URL, { cache: "no-cache" });
    if (!response.ok) {
      throw new Error(`${MANIFEST_URL} returned HTTP ${response.status}`);
    }
    const manifest = await response.json();
    if (manifest.format_version !== FORMAT_VERSION) {
      throw new Error(
        `manifest format_version ${manifest.format_version} is not ${FORMAT_VERSION}`
      );
    }
    const files = manifest.files || {};
    const wanted = [];
    for (const [key, logical] of Object.entries(REQUIRED_FILES)) {
      if (!files[logical]) {
        throw new Error(`manifest has no entry for '${logical}'`);
      }
      wanted.push([key, dataFileUrl(logical, files[logical])]);
    }
    const payloads = await Promise.all(
      wanted.map(async ([, url]) => {
        const reply = await fetchFn(url);
        if (!reply.ok) {
          throw new Error(`${url} returned HTTP ${reply.status}`);
        }
        return reply.json();
      })
    );
    const data = { manifest };
    wanted.forEach(([key], index) => {
      data[key] = payloads[index];
    });
    return data;
  }

  function trendClassOf(value) {
    return TREND_CLASSES.includes(value) ? value : "not_tested";
  }

  function numberOrNull(value) {
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }

  // GeoJSONLayer has no boolean field type, so the changed flag becomes a string field. The
  // trend class and its numbers pass through from the export's feature properties.
  function withChangeFlag(collection) {
    const features = collection.features.map((feature) => {
      const p = feature.properties || {};
      return {
        type: "Feature",
        geometry: feature.geometry,
        properties: {
          project_id: p.project_id,
          name: p.name,
          method_family: p.method_family,
          change_flag: p.changed === true ? "changed" : "unchanged",
          trend_class: trendClassOf(p.trend_class),
          slope_per_year: numberOrNull(p.slope_per_year),
          mk_p_value: numberOrNull(p.mk_p_value),
          fitted_years: numberOrNull(p.fitted_years),
        },
      };
    });
    return { type: "FeatureCollection", features };
  }

  function fill(rgb) {
    return {
      type: "simple-fill",
      color: [...rgb, 0.55],
      outline: { type: "simple-line", color: [...rgb, 1], width: 1 },
    };
  }

  function trendFill(cls) {
    const filled = cls !== "not_tested";
    return {
      type: "simple-fill",
      color: [...TREND_COLOURS[cls], filled ? TREND_FILL_ALPHA : 0],
      outline: { type: "simple-line", color: [...TREND_OUTLINES[cls], 1], width: 1 },
    };
  }

  function projectRenderer() {
    return {
      type: "unique-value",
      field: "change_flag",
      defaultLabel: "Other",
      defaultSymbol: fill(CHANGE_COLOURS.unchanged),
      uniqueValueInfos: [
        { value: "changed", label: "Changed this month", symbol: fill(CHANGE_COLOURS.changed) },
        {
          value: "unchanged",
          label: "No register change this month",
          symbol: fill(CHANGE_COLOURS.unchanged),
        },
      ],
    };
  }

  function trendRenderer() {
    return {
      type: "unique-value",
      field: "trend_class",
      defaultLabel: "Other",
      defaultSymbol: trendFill("not_tested"),
      uniqueValueInfos: TREND_CLASSES.map((cls) => ({
        value: cls,
        label: TREND_LABELS[cls],
        symbol: trendFill(cls),
      })),
    };
  }

  function rendererFor(mode) {
    return mode === "change" ? projectRenderer() : trendRenderer();
  }

  function trendCounts(collection) {
    const counts = { rising: 0, falling: 0, no_clear_trend: 0, not_tested: 0 };
    for (const feature of collection.features) {
      counts[trendClassOf((feature.properties || {}).trend_class)] += 1;
    }
    return counts;
  }

  function projectCount(count) {
    const n = Number.isFinite(count) ? count : 0;
    return n + (n === 1 ? " project" : " projects");
  }

  function legendItems(mode, counts) {
    if (mode === "change") {
      return [
        { cls: "changed", label: "Changed this month" },
        { cls: "unchanged", label: "No register change this month" },
      ];
    }
    const c = counts || {};
    const alpha = TREND_ALPHA.toFixed(2);
    const tested = "Mann-Kendall p below " + alpha + ", at least " + TREND_MIN_YEARS + " fitted years";
    return [
      { cls: "rising", label: "Rising (" + tested + "): " + projectCount(c.rising) },
      { cls: "falling", label: "Falling (" + tested + "): " + projectCount(c.falling) },
      {
        cls: "no_clear_trend",
        label:
          "No clear trend (at least " +
          TREND_MIN_YEARS +
          " fitted years, p " +
          alpha +
          " or above): " +
          projectCount(c.no_clear_trend),
      },
      {
        cls: "not_tested",
        label:
          "Not tested (fewer than " +
          TREND_MIN_YEARS +
          " fitted years or not measured): " +
          projectCount(c.not_tested),
      },
    ];
  }

  function renderLegend(doc, mode, counts) {
    const legend = doc.getElementById("legend");
    if (!legend) {
      return false;
    }
    const items = legendItems(mode, counts).map((item) => {
      const li = doc.createElement("li");
      const swatch = doc.createElement("span");
      swatch.setAttribute("class", "swatch swatch-" + item.cls);
      const label = doc.createElement("span");
      label.textContent = item.label;
      li.append(swatch, label);
      return li;
    });
    legend.replaceChildren(...items);
    return true;
  }

  function applyColourMode(layer, doc, mode, counts) {
    const normalised = mode === "change" ? "change" : "trend";
    layer.renderer = rendererFor(normalised);
    renderLegend(doc, normalised, counts);
    return normalised;
  }

  function issuanceTotalsByProject(rows) {
    const totals = {};
    for (const row of rows) {
      totals[row.project_id] = (totals[row.project_id] || 0) + row.units_issued;
    }
    return totals;
  }

  function issuanceByYear(rows) {
    const unitTypes = [...new Set(rows.map((row) => row.unit_type))].sort();
    const years = new Map();
    for (const row of rows) {
      let year = years.get(row.financial_year);
      if (!year) {
        const byUnit = {};
        for (const unit of unitTypes) {
          byUnit[unit] = 0;
        }
        year = {
          financial_year: row.financial_year,
          fy_start_year: row.fy_start_year,
          byUnit,
          total: 0,
        };
        years.set(row.financial_year, year);
      }
      year.byUnit[row.unit_type] += row.units_issued;
      year.total += row.units_issued;
    }
    const sorted = [...years.values()].sort((a, b) => b.fy_start_year - a.fy_start_year);
    return { unitTypes, rows: sorted };
  }

  function changeFor(changes, projectId) {
    return (changes || []).find((row) => row.project_id === projectId) || null;
  }

  function fixed(value, digits) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    return Number(value).toFixed(digits);
  }

  // A Mann-Kendall p-value for the popup: "below 0.001" under that, otherwise 3 decimals.
  function formatPValue(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    const p = Number(value);
    return p < 0.001 ? "below 0.001" : p.toFixed(3);
  }

  function signedSlope(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    const slope = Number(value);
    return (slope >= 0 ? "+" : "") + slope.toFixed(3);
  }

  // The class, p-value, fitted years and slope are the export's; nothing is recomputed here.
  // The fitted years are the export's post-registration years with enough observations; the series
  // range printed after them is the whole measured series and is labelled as such.
  function trendSentence(attributes, series) {
    const cls = trendClassOf(attributes.trend_class);
    const p = numberOrNull(attributes.mk_p_value);
    const years = numberOrNull(attributes.fitted_years);
    if (cls === "not_tested" || p === null || years === null || years < TREND_MIN_YEARS) {
      if (years === null || attributes.trend_class === undefined) {
        return "NDVI median trend: Not tested";
      }
      return (
        "NDVI median trend: Not tested (" +
        years +
        " fitted years; at least " +
        TREND_MIN_YEARS +
        " needed)"
      );
    }
    return (
      "NDVI median trend: " +
      TREND_LABELS[cls] +
      " (Mann-Kendall p " +
      formatPValue(p) +
      " over " +
      years +
      " fitted years; Theil-Sen slope " +
      signedSlope(attributes.slope_per_year) +
      " NDVI per year). NDVI series " +
      series[0].year +
      " to " +
      series[series.length - 1].year +
      " (" +
      series.length +
      (series.length === 1 ? " year)" : " years)")
    );
  }

  function recorded(value) {
    return value === null || value === undefined || value === "" ? "not recorded" : value;
  }

  function extentSentence(series) {
    const inCea = series.filter((item) => item && item.extent === "cea").length;
    if (inCea === series.length) {
      return "Measured inside the project's Carbon Estimation Areas.";
    }
    if (inCea === 0) {
      return "Measured over the whole project area.";
    }
    return "Measured over a mix of Carbon Estimation Areas and the whole project area.";
  }

  // Mirrors s2_trend.FAMILIES, the families the Sentinel-2 run measures; a test checks they match.
  const MEASURED_FAMILIES = [
    "environmental plantings",
    "plantation forestry",
    "other vegetation",
  ];

  function noTrendReason(methodFamily) {
    const family = String(methodFamily).trim().toLowerCase();
    if (MEASURED_FAMILIES.includes(family)) {
      return "It was left out of the Sentinel-2 run.";
    }
    return (
      "NDVI is measured only for environmental plantings, plantation forestry " +
      "and other vegetation projects."
    );
  }

  function popupHtml(attributes, data) {
    const id = attributes.project_id;
    const parts = [];
    parts.push(
      "<p><strong>" + escapeHtml(attributes.name) + "</strong> (" + escapeHtml(id) + ")</p>"
    );
    parts.push("<p>Method family: " + escapeHtml(attributes.method_family) + "</p>");

    const change = changeFor(data.changes, id);
    if (change) {
      let line = "Register change at " + change.as_of + ": " + change.change_type;
      if (change.changed_columns) {
        line += " (" + String(change.changed_columns).split(",").join(", ") + ")";
      }
      parts.push("<p>" + escapeHtml(line) + "</p>");
    } else {
      parts.push("<p>No register change this month.</p>");
    }

    const totals = issuanceTotalsByProject(data.issuance || []);
    parts.push("<p>ACCUs issued, all years: " + escapeHtml(formatNumber(totals[id] || 0)) + "</p>");

    const series = (data.trend && data.trend[id]) || [];
    if (series.length === 0) {
      parts.push("<p>No NDVI trend for this project.</p>");
      parts.push("<p>" + escapeHtml(noTrendReason(attributes.method_family)) + "</p>");
      return parts.join("\n");
    }
    const first = series[0];
    parts.push("<p>" + escapeHtml(trendSentence(attributes, series)) + "</p>");
    parts.push("<p>" + escapeHtml(extentSentence(series)) + "</p>");
    const rows = series.map(
      (item) =>
        "<tr><td>" +
        escapeHtml(item.year) +
        "</td><td>" +
        escapeHtml(fixed(item.ndvi_median, 2)) +
        "</td><td>" +
        escapeHtml(fixed(item.valid_fraction, 2)) +
        "</td><td>" +
        escapeHtml(formatNumber(item.observation_count)) +
        "</td></tr>"
    );
    parts.push(
      "<table><thead><tr><th>Year</th><th>NDVI median</th><th>Valid fraction</th>" +
        "<th>Observations</th></tr></thead><tbody>" +
        rows.join("") +
        "</tbody></table>"
    );
    const start = String(recorded(first.window_start)).slice(5, 10);
    const end = String(recorded(first.window_end)).slice(5, 10);
    parts.push(
      "<p>" +
        escapeHtml(
          "Window " +
            start +
            " to " +
            end +
            " each year; " +
            recorded(first.crs) +
            " grid, " +
            recorded(first.resolution_m) +
            " m cells."
        ) +
        "</p>"
    );
    return parts.join("\n");
  }

  function joined(value) {
    if (Array.isArray(value)) {
      return value.length > 0 ? value.join(", ") : "not recorded";
    }
    return String(recorded(value));
  }

  function crsNote(manifest) {
    const files = (manifest && manifest.files) || {};
    const a = files["project-areas.geojson"] || {};
    const t = files["trend-by-project.json"] || {};
    return (
      "Project areas: source " +
      joined(a.source_crs) +
      ", simplified by " +
      joined(a.simplify_tolerance) +
      " " +
      joined(a.simplify_unit) +
      " in " +
      joined(a.simplify_crs) +
      ", then transformed to " +
      joined(a.target_crs) +
      " (" +
      joined(a.transformation) +
      "); boundaries as of " +
      joined(a.boundaries_as_of) +
      ". The map displays them in EPSG:3857 (Web Mercator), for display only; nothing is " +
      "measured in it. NDVI statistics: " +
      joined(t.crs) +
      " grid, " +
      joined(t.resolution_m) +
      " " +
      joined(t.resolution_unit) +
      " cells."
    );
  }

  function downloadLinks(manifest) {
    const files = manifest.files || {};
    return Object.keys(files)
      .sort()
      .map((logical) => ({
        logical,
        href: dataFileUrl(logical, files[logical]),
        rows: files[logical].rows,
      }));
  }

  function layerList(collection) {
    if (collection === null || collection === undefined) {
      return [];
    }
    if (Array.isArray(collection)) {
      return collection;
    }
    if (typeof collection.toArray === "function") {
      return collection.toArray();
    }
    return [];
  }

  function basemapLayers(basemap) {
    return [...layerList(basemap.baseLayers), ...layerList(basemap.referenceLayers)];
  }

  function isBasemapLayer(basemap, layer) {
    return Boolean(layer) && basemapLayers(basemap).includes(layer);
  }

  // Reports a blocked basemap at most once. It never touches the map's own layers.
  function watchBasemap(view, onBlocked) {
    let reported = false;
    function report(reason, error) {
      if (reported) {
        return;
      }
      reported = true;
      onBlocked(reason, error);
    }
    const basemap = view && view.map ? view.map.basemap : null;
    if (!basemap) {
      report("no-key");
      return Promise.resolve();
    }
    if (typeof view.on === "function") {
      view.on("layerview-create-error", (event) => {
        if (event && isBasemapLayer(basemap, event.layer)) {
          report("load-failed", event.error);
        }
      });
    }
    let loading;
    try {
      if (typeof basemap.loadAll === "function") {
        loading = basemap.loadAll();
      } else if (typeof basemap.load === "function") {
        loading = basemap.load();
      } else {
        return Promise.resolve();
      }
    } catch (error) {
      report("load-failed", error);
      return Promise.resolve();
    }
    return Promise.resolve(loading).then(
      () => {
        if (basemapLayers(basemap).some((layer) => layer && layer.loadStatus === "failed")) {
          report("load-failed");
        }
      },
      (error) => {
        report("load-failed", error);
      }
    );
  }

  function showNotice(doc, id, message) {
    const el = doc.getElementById(id);
    if (!el) {
      return false;
    }
    el.textContent = String(message);
    el.hidden = false;
    return true;
  }

  function showBasemapNotice(doc, reason) {
    return showNotice(
      doc,
      "basemap-notice",
      BASEMAP_NOTICES[reason] || BASEMAP_NOTICES["load-failed"]
    );
  }

  function renderTable(doc, tableId, columns, rows, emptyText) {
    const table = doc.getElementById(tableId);
    if (!table) {
      return false;
    }
    const thead = doc.createElement("thead");
    const headRow = doc.createElement("tr");
    for (const column of columns) {
      const th = doc.createElement("th");
      th.setAttribute("scope", "col");
      th.textContent = column.label;
      headRow.append(th);
    }
    thead.append(headRow);
    const tbody = doc.createElement("tbody");
    for (const row of rows) {
      const tr = doc.createElement("tr");
      for (const column of columns) {
        const td = doc.createElement("td");
        td.textContent = column.format
          ? column.format(row[column.key], row)
          : String(row[column.key] ?? "");
        tr.append(td);
      }
      tbody.append(tr);
    }
    if (rows.length === 0) {
      const tr = doc.createElement("tr");
      const td = doc.createElement("td");
      td.setAttribute("colspan", String(columns.length));
      td.textContent = emptyText;
      tr.append(td);
      tbody.append(tr);
    }
    table.replaceChildren(thead, tbody);
    return true;
  }

  function renderPage(doc, data) {
    const manifest = data.manifest;
    const asOf = doc.getElementById("as-of");
    if (asOf) {
      asOf.textContent = manifest.as_of;
    }

    const summary = doc.getElementById("summary");
    if (summary) {
      const pairs = [
        ["Register snapshot", manifest.as_of],
        ["Projects", data.summary.projects],
        ["WA projects", data.summary.wa_projects],
        [
          "ACCUs issued, all projects and years",
          formatNumber(data.summary.issuance.total_units),
        ],
        ["Register changes this month", data.changes.length],
        ["WA project areas on the map", data.areas.features.length],
      ];
      const nodes = [];
      for (const [term, value] of pairs) {
        const dt = doc.createElement("dt");
        dt.textContent = term;
        const dd = doc.createElement("dd");
        dd.textContent = String(value);
        const pair = doc.createElement("div");
        pair.append(dt, dd);
        nodes.push(pair);
      }
      summary.replaceChildren(...nodes);
    }

    renderTable(
      doc,
      "changes-table",
      [
        { key: "project_id", label: "Project" },
        { key: "project_name", label: "Name" },
        { key: "change_type", label: "Change" },
        {
          key: "changed_columns",
          label: "Columns changed",
          format: (value) => String(value || "").split(",").filter(Boolean).join(", "),
        },
        { key: "method", label: "Method" },
        { key: "proponent", label: "Proponent" },
        { key: "is_revoked", label: "Revoked", format: (value) => (value ? "Yes" : "No") },
      ],
      data.changes,
      "No register changes at this snapshot."
    );

    const years = issuanceByYear(data.issuance);
    const flat = years.rows.map((row) => ({
      financial_year: row.financial_year,
      ...row.byUnit,
      total: row.total,
    }));
    const number = (value) => formatNumber(value);
    renderTable(
      doc,
      "issuance-table",
      [
        { key: "financial_year", label: "Financial year" },
        ...years.unitTypes.map((unit) => ({ key: unit, label: unit, format: number })),
        { key: "total", label: "Total", format: number },
      ],
      flat,
      "No issuance recorded."
    );

    const crs = doc.getElementById("crs-note");
    if (crs) {
      crs.textContent = crsNote(manifest);
    }

    const downloads = doc.getElementById("downloads");
    if (downloads) {
      const items = downloadLinks(manifest).map((link) => {
        const li = doc.createElement("li");
        const a = doc.createElement("a");
        a.setAttribute("href", link.href);
        a.textContent = link.logical + " (" + formatNumber(link.rows) + " rows)";
        li.append(a);
        return li;
      });
      downloads.replaceChildren(...items);
    }
  }

  return Object.freeze({
    MANIFEST_URL,
    DATA_DIR,
    FORMAT_VERSION,
    REQUIRED_FILES,
    BASEMAP,
    WA_CENTER,
    WA_ZOOM,
    VIEW_WKID,
    CHANGE_COLOURS,
    TREND_CLASSES,
    TREND_COLOURS,
    TREND_OUTLINES,
    TREND_FILL_ALPHA,
    TREND_LABELS,
    TREND_ALPHA,
    TREND_MIN_YEARS,
    DEFAULT_COLOUR_MODE,
    LAYER_COPYRIGHT,
    BASEMAP_NOTICES,
    escapeHtml,
    formatNumber,
    formatPValue,
    dataFileUrl,
    loadData,
    withChangeFlag,
    projectRenderer,
    trendClassOf,
    trendRenderer,
    rendererFor,
    trendCounts,
    legendItems,
    renderLegend,
    applyColourMode,
    issuanceTotalsByProject,
    issuanceByYear,
    changeFor,
    extentSentence,
    noTrendReason,
    popupHtml,
    crsNote,
    downloadLinks,
    basemapLayers,
    isBasemapLayer,
    watchBasemap,
    showNotice,
    showBasemapNotice,
    renderTable,
    renderPage,
  });
});
