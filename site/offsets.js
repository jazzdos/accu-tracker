// Page logic and SDK glue for site/offsets.html; tested under node by tests/test_offsets_site.py.
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module && module.exports) {
    module.exports = api;
  } else {
    root.AccuOffsets = api;
    api.start(root);
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const MANIFEST_URL = "data/manifest.json";
  const DATA_DIR = "data/";
  const FORMAT_VERSION = 1;
  const OFFSET_FILES = Object.freeze({
    offsets: "offsets",
    trend: "offset-trend",
    overlap: "offset-overlap",
  });
  // Published with the offsets files and required in the manifest, but not fetched by the page:
  // a manifest without it comes from a pre-v2 export, whose trend classes this page cannot read.
  const REQUIRED_UNFETCHED = Object.freeze(["offset-trend-sensitivity"]);
  const SAFE_FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
  const TREND_CLASSES = Object.freeze(["rising", "falling", "no_clear_trend", "not_tested"]);
  const TREND_COLOURS = Object.freeze({
    rising: Object.freeze([0, 158, 115]),
    falling: Object.freeze([204, 121, 167]),
    no_clear_trend: Object.freeze([240, 228, 66]),
    not_tested: Object.freeze([94, 114, 128]),
  });
  const TREND_LABELS = Object.freeze({
    rising: "Rising",
    falling: "Falling",
    no_clear_trend: "No clear trend",
    not_tested: "Not tested",
  });
  // These mirror dbt vars offset_trend_alpha and offset_trend_min_years in
  // dbt/dbt_project.yml and are used for the legend text only; the class comes from dbt.
  const TREND_ALPHA = 0.1;
  const TREND_MIN_YEARS = 4;
  const NOT_PUBLISHED_MESSAGE = "The WA offsets data is not published yet.";
  const LAYER_COPYRIGHT = "Department of Water and Environmental Regulation (CC BY-NC 4.0)";
  const BASEMAP = "arcgis/light-gray";
  const WA_CENTER = Object.freeze([122.5, -25.5]);
  const WA_ZOOM = 4;
  const VIEW_WKID = 3857;
  const BASEMAP_NOTICES = Object.freeze({
    "no-key": "Basemap not shown: no ArcGIS API key is configured. Offset areas are still drawn.",
    "load-failed":
      "Basemap could not load: the ArcGIS key was refused or this month's basemap allowance " +
      "is used up. Offset areas are still drawn.",
  });
  const SDK_MODULES = [
    "@arcgis/core/config.js",
    "@arcgis/core/Map.js",
    "@arcgis/core/views/MapView.js",
    "@arcgis/core/layers/GeoJSONLayer.js",
  ];
  const SDK_POLL_MS = 100;
  const SDK_MAX_POLLS = 200;
  const LOCAL_HOSTS = Object.freeze(["localhost", "127.0.0.1", "[::1]"]);

  function isMissing(value) {
    return value === null || value === undefined || value === "";
  }

  function formatNumber(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    return Number(value).toLocaleString("en-AU");
  }

  function formatHectares(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    return Number(value).toLocaleString("en-AU", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  // A share is a fraction from 0 to 1, shown as a percentage. A share too small for two decimals
  // is shown as "<0.01%" so it is not mistaken for no overlap.
  function formatShare(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    const percent = Number(value) * 100;
    if (percent > 0 && percent < 0.01) {
      return "<0.01%";
    }
    return percent.toFixed(2) + "%";
  }

  function formatSlope(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    const slope = Number(value);
    return (slope >= 0 ? "+" : "") + slope.toFixed(4);
  }

  function fixed(value, digits) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    return Number(value).toFixed(digits);
  }

  function yesNo(value) {
    if (value === true) {
      return "Yes";
    }
    if (value === false) {
      return "No";
    }
    return "Not known";
  }

  function recorded(value) {
    return isMissing(value) ? "not recorded" : value;
  }

  function joined(value) {
    if (Array.isArray(value)) {
      return value.length > 0 ? value.join(", ") : "not recorded";
    }
    return String(recorded(value));
  }

  function dataFileUrl(logical, entry) {
    const file = entry && typeof entry === "object" ? entry.file : undefined;
    if (typeof file !== "string" || !SAFE_FILE_NAME.test(file) || file.includes("..")) {
      throw new Error("manifest entry '" + logical + "' has an unsafe or missing file name");
    }
    return DATA_DIR + file;
  }

  // The offsets files are all-or-nothing: no offsets entry means the export did not publish them.
  async function loadOffsets(fetchFn) {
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
    if (!files[OFFSET_FILES.offsets]) {
      return { manifest, published: false };
    }
    const wanted = [];
    for (const [key, logical] of Object.entries(OFFSET_FILES)) {
      if (!files[logical]) {
        throw new Error(`manifest has no entry for '${logical}'`);
      }
      wanted.push([key, dataFileUrl(logical, files[logical])]);
    }
    for (const logical of REQUIRED_UNFETCHED) {
      if (!files[logical]) {
        throw new Error(`manifest has no entry for '${logical}'`);
      }
      dataFileUrl(logical, files[logical]);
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
    const data = { manifest, published: true };
    wanted.forEach(([key], index) => {
      data[key] = payloads[index];
    });
    return data;
  }

  function trendClassOf(value) {
    return TREND_CLASSES.includes(value) ? value : "not_tested";
  }

  // GeoJSONLayer has no boolean field type, and the layer needs only the id and the class.
  function layerCollection(collection) {
    const features = collection.features.map((feature) => {
      const p = feature.properties || {};
      return {
        type: "Feature",
        geometry: feature.geometry,
        properties: { offset_id: String(p.offset_id), trend_class: trendClassOf(p.trend_class) },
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

  function trendRenderer() {
    return {
      type: "unique-value",
      field: "trend_class",
      defaultLabel: "Other",
      defaultSymbol: fill(TREND_COLOURS.not_tested),
      uniqueValueInfos: TREND_CLASSES.map((cls) => ({
        value: cls,
        label: TREND_LABELS[cls],
        symbol: fill(TREND_COLOURS[cls]),
      })),
    };
  }

  function trendCounts(collection) {
    const counts = { rising: 0, falling: 0, no_clear_trend: 0, not_tested: 0 };
    for (const feature of collection.features) {
      counts[trendClassOf((feature.properties || {}).trend_class)] += 1;
    }
    return counts;
  }

  function offsetCount(count) {
    const n = Number.isFinite(count) ? count : 0;
    return n + (n === 1 ? " offset" : " offsets");
  }

  function legendItems(counts) {
    const c = counts || {};
    const alpha = TREND_ALPHA.toFixed(2);
    return [
      {
        cls: "rising",
        label:
          "Rising (Mann-Kendall p below " + alpha + ", Theil-Sen slope above 0): " +
          offsetCount(c.rising),
      },
      {
        cls: "falling",
        label: "Falling (p below " + alpha + ", slope below 0): " + offsetCount(c.falling),
      },
      {
        cls: "no_clear_trend",
        label:
          "No clear trend (p " + alpha + " or above, at least " + TREND_MIN_YEARS +
          " fitted years): " + offsetCount(c.no_clear_trend),
      },
      {
        cls: "not_tested",
        label:
          "Not tested (fewer than " + TREND_MIN_YEARS + " fitted years, or not measured): " +
          offsetCount(c.not_tested),
      },
    ];
  }

  function renderLegend(doc, counts) {
    const legend = doc.getElementById("legend");
    if (!legend) {
      return false;
    }
    const items = legendItems(counts).map((item) => {
      const li = doc.createElement("li");
      const swatch = doc.createElement("span");
      swatch.setAttribute("class", "swatch swatch-offset-" + item.cls);
      const label = doc.createElement("span");
      label.textContent = item.label;
      li.append(swatch, label);
      return li;
    });
    legend.replaceChildren(...items);
    return true;
  }

  function trendByOffset(rows) {
    const byOffset = {};
    for (const row of rows || []) {
      const key = String(row.offset_id);
      (byOffset[key] = byOffset[key] || []).push(row);
    }
    for (const list of Object.values(byOffset)) {
      list.sort((a, b) => a.year - b.year);
    }
    return byOffset;
  }

  const OFFSET_COLUMNS = Object.freeze([
    { key: "offset_id", label: "Offset" },
    { key: "offset_type", label: "Type" },
    { key: "statutory_part", label: "Statutory part" },
    { key: "stated_area_ha", label: "Stated area (ha)", format: formatHectares },
    { key: "computed_area_ha", label: "Computed area (ha)", format: formatHectares },
    { key: "decision_year", label: "Decision year" },
    {
      key: "trend_class",
      label: "Trend class",
      format: (value) => TREND_LABELS[trendClassOf(value)],
      sortValue: (value) => TREND_CLASSES.indexOf(trendClassOf(value)),
    },
    { key: "slope_per_year", label: "NDVI slope per year", format: formatSlope },
  ]);

  const COLLATION = { numeric: true, sensitivity: "base" };

  function compareValues(a, b) {
    if (typeof a === "number" && typeof b === "number") {
      return a - b;
    }
    return String(a).localeCompare(String(b), "en-AU", COLLATION);
  }

  // Missing values sort last in both directions; ties fall back to the offset id.
  function sortRows(rows, key, direction) {
    const column = OFFSET_COLUMNS.find((item) => item.key === key);
    const valueOf = (row) => (column && column.sortValue ? column.sortValue(row[key]) : row[key]);
    const sign = direction === "descending" ? -1 : 1;
    return [...rows].sort((a, b) => {
      const missingA = isMissing(a[key]);
      const missingB = isMissing(b[key]);
      if (missingA !== missingB) {
        return missingA ? 1 : -1;
      }
      const order = missingA ? 0 : sign * compareValues(valueOf(a), valueOf(b));
      return order !== 0 ? order : compareValues(a.offset_id, b.offset_id);
    });
  }

  // hooks are optional: decorateHeader(th, column), decorateRow(tr, row), decorateCell(td, column, row).
  function renderTable(doc, tableId, columns, rows, emptyText, hooks) {
    const table = doc.getElementById(tableId);
    if (!table) {
      return false;
    }
    const extra = hooks || {};
    const thead = doc.createElement("thead");
    const headRow = doc.createElement("tr");
    for (const column of columns) {
      const th = doc.createElement("th");
      th.setAttribute("scope", "col");
      th.textContent = column.label;
      if (extra.decorateHeader) {
        extra.decorateHeader(th, column);
      }
      headRow.append(th);
    }
    thead.append(headRow);
    const tbody = doc.createElement("tbody");
    for (const row of rows) {
      const tr = doc.createElement("tr");
      if (extra.decorateRow) {
        extra.decorateRow(tr, row);
      }
      for (const column of columns) {
        const td = doc.createElement("td");
        td.textContent = column.format
          ? column.format(row[column.key], row)
          : String(row[column.key] ?? "");
        if (extra.decorateCell) {
          extra.decorateCell(td, column, row);
        }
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

  function setText(doc, id, text) {
    const el = doc.getElementById(id);
    if (!el) {
      return false;
    }
    el.textContent = String(text);
    return true;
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

  function setHidden(doc, id, hidden) {
    const el = doc.getElementById(id);
    if (!el) {
      return false;
    }
    el.hidden = Boolean(hidden);
    return true;
  }

  function showBasemapNotice(doc, reason) {
    return showNotice(
      doc,
      "basemap-notice",
      BASEMAP_NOTICES[reason] || BASEMAP_NOTICES["load-failed"]
    );
  }

  function crsNote(manifest) {
    const files = (manifest && manifest.files) || {};
    const o = files[OFFSET_FILES.offsets] || {};
    const t = files[OFFSET_FILES.trend] || {};
    return (
      "Offset areas: source " +
      joined(o.source_crs) +
      ", simplified by " +
      joined(o.simplify_tolerance) +
      " " +
      joined(o.simplify_unit) +
      " in " +
      joined(o.simplify_crs) +
      ", then transformed to " +
      joined(o.target_crs) +
      " (" +
      joined(o.transformation) +
      "); offsets as of " +
      joined(o.offsets_as_of) +
      ". Areas and overlaps were measured in " +
      joined(o.area_crs) +
      ", in " +
      joined(o.area_unit) +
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

  const NDVI_COLUMNS = Object.freeze([
    { key: "year", label: "Year" },
    { key: "ndvi_median", label: "NDVI median", format: (value) => fixed(value, 2) },
    { key: "valid_fraction", label: "Valid fraction", format: (value) => fixed(value, 2) },
    { key: "observation_count", label: "Observations", format: formatNumber },
  ]);

  const OVERLAP_COLUMNS = Object.freeze([
    { key: "offset_id", label: "Offset" },
    { key: "project_id", label: "ACCU project" },
    { key: "project_name", label: "Project name" },
    { key: "overlap_ha", label: "Overlap (ha)", format: formatHectares },
    { key: "share_of_offset", label: "Share of offset", format: formatShare },
    { key: "share_of_project", label: "Share of project", format: formatShare },
    { key: "touches_cea", label: "Touches a CEA", format: yesNo },
    { key: "is_sliver", label: "Sliver", format: yesNo },
  ]);

  function renderPage(doc, data) {
    const manifest = data.manifest;
    const entry = (manifest.files || {})[OFFSET_FILES.offsets] || {};
    const rows = data.offsets.features.map((feature) => feature.properties || {});
    const trends = trendByOffset(data.trend);
    const state = { sortKey: "offset_id", sortDirection: "ascending", selectedId: null };

    setText(doc, "offsets-as-of", String(recorded(entry.offsets_as_of)));
    renderLegend(doc, trendCounts(data.offsets));
    const fundOnly = Number.isFinite(entry.fund_only_offsets) ? entry.fund_only_offsets : 0;
    setText(
      doc,
      "offsets-summary",
      offsetCount(rows.length) +
        " on the map. " +
        offsetCount(fundOnly) +
        " with no site (offset funds only) " +
        (fundOnly === 1 ? "is" : "are") +
        " not shown."
    );
    renderTable(
      doc,
      "overlap-table",
      OVERLAP_COLUMNS,
      data.overlap,
      "No offset overlaps an ACCU project area."
    );
    setText(doc, "crs-note", crsNote(manifest));

    function sortBy(key) {
      if (state.sortKey === key) {
        state.sortDirection = state.sortDirection === "ascending" ? "descending" : "ascending";
      } else {
        state.sortKey = key;
        state.sortDirection = "ascending";
      }
      renderOffsets();
    }

    function select(id) {
      const row = rows.find((item) => String(item.offset_id) === String(id));
      if (!row) {
        return false;
      }
      state.selectedId = String(row.offset_id);
      setHidden(doc, "detail-hint", true);
      renderDetail(row);
      renderTable(
        doc,
        "offset-ndvi-table",
        NDVI_COLUMNS,
        trends[state.selectedId] || [],
        "No NDVI measured for this offset."
      );
      renderOffsets();
      return true;
    }

    function renderDetail(row) {
      const detail = doc.getElementById("offset-detail");
      if (!detail) {
        return false;
      }
      const pairs = [
        ["Offset", String(row.offset_id)],
        ["Type", String(recorded(row.offset_type))],
        ["Statutory part", String(recorded(row.statutory_part))],
        ["Bioregions", String(recorded(row.offset_bioregions))],
        ["Stated area", formatHectares(row.stated_area_ha) + " ha"],
        ["Computed area", formatHectares(row.computed_area_ha) + " ha"],
        ["Decision year", String(recorded(row.decision_year))],
        ["Trend class", TREND_LABELS[trendClassOf(row.trend_class)]],
        ["NDVI slope per year", formatSlope(row.slope_per_year)],
        ["Small site", yesNo(row.is_small_site)],
      ];
      detail.replaceChildren(
        ...pairs.map(([label, value]) => {
          const group = doc.createElement("div");
          const term = doc.createElement("dt");
          term.textContent = label;
          const description = doc.createElement("dd");
          description.textContent = value;
          group.append(term, description);
          return group;
        })
      );
      return true;
    }

    function renderOffsets() {
      return renderTable(
        doc,
        "offsets-table",
        OFFSET_COLUMNS,
        sortRows(rows, state.sortKey, state.sortDirection),
        "No offsets in this export.",
        {
          decorateHeader(th, column) {
            th.setAttribute(
              "aria-sort",
              column.key === state.sortKey ? state.sortDirection : "none"
            );
            const button = doc.createElement("button");
            button.setAttribute("type", "button");
            button.setAttribute("class", "sort-button");
            button.textContent = column.label;
            button.addEventListener("click", () => sortBy(column.key));
            th.textContent = "";
            th.append(button);
          },
          decorateRow(tr, row) {
            tr.setAttribute("class", String(row.offset_id) === state.selectedId ? "selected" : "");
          },
          decorateCell(td, column, row) {
            if (column.key !== "offset_id") {
              return;
            }
            const button = doc.createElement("button");
            button.setAttribute("type", "button");
            button.setAttribute("class", "link-button");
            button.textContent = String(row.offset_id);
            button.addEventListener("click", () => select(row.offset_id));
            td.textContent = "";
            td.append(button);
          },
        }
      );
    }

    renderOffsets();
    return Object.freeze({
      select,
      sortBy,
      state: () => ({
        sortKey: state.sortKey,
        sortDirection: state.sortDirection,
        selectedId: state.selectedId,
      }),
    });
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

  // config.local.js holds a developer's own key. It is only requested on a local host.
  function loadLocalConfig(win) {
    return new Promise((resolve) => {
      if (!LOCAL_HOSTS.includes(win.location.hostname)) {
        resolve();
        return;
      }
      const script = win.document.createElement("script");
      script.src = "config.local.js";
      script.onload = () => resolve();
      script.onerror = () => resolve();
      win.document.head.append(script);
    });
  }

  // The SDK is one module script that defines the global $arcgis. Count polls, not time.
  function waitForSdk(win) {
    return new Promise((resolve, reject) => {
      let polls = 0;
      function check() {
        const sdk = win.$arcgis;
        if (sdk && typeof sdk.import === "function") {
          resolve(sdk);
          return;
        }
        polls += 1;
        if (polls >= SDK_MAX_POLLS) {
          reject(new Error("the ArcGIS Maps SDK did not load from js.arcgis.com"));
          return;
        }
        win.setTimeout(check, SDK_POLL_MS);
      }
      check();
    });
  }

  async function initMap(win, sdk, data, page, apiKey) {
    const [esriConfig, ArcGISMap, MapView, GeoJSONLayer] = await sdk.import(SDK_MODULES);
    if (apiKey) {
      esriConfig.apiKey = apiKey;
    }
    const blob = new win.Blob([JSON.stringify(layerCollection(data.offsets))], {
      type: "application/geo+json",
    });
    const layer = new GeoJSONLayer({
      url: win.URL.createObjectURL(blob),
      title: "WA offsets",
      copyright: LAYER_COPYRIGHT,
      outFields: ["*"],
      renderer: trendRenderer(),
      popupEnabled: false,
    });
    // With no key no basemap is requested, which avoids an Esri sign-in prompt.
    const map = new ArcGISMap({
      basemap: apiKey ? BASEMAP : null,
      layers: [layer],
    });
    // The view's spatial reference is fixed so the offset layer draws with no basemap. The
    // view's default widgets, including the attribution, are deliberately left alone.
    const view = new MapView({
      container: "map",
      map,
      center: WA_CENTER,
      zoom: WA_ZOOM,
      spatialReference: { wkid: VIEW_WKID },
    });
    watchBasemap(view, (reason, error) => {
      console.warn("Basemap unavailable:", reason, error);
      showBasemapNotice(win.document, reason);
    });
    view.on("click", (event) =>
      Promise.resolve(view.hitTest(event))
        .then((response) => {
          const hit = ((response && response.results) || []).find(
            (result) => result && result.graphic && result.graphic.layer === layer
          );
          if (hit && hit.graphic.attributes) {
            page.select(String(hit.graphic.attributes.offset_id));
          }
        })
        .catch((error) => console.warn("Map selection failed:", error))
    );
    layer
      .when()
      .then(() => view.goTo(layer.fullExtent))
      .catch((error) => {
        console.error(error);
        showNotice(
          win.document,
          "map-notice",
          "Offset areas could not be drawn on the map. The tables below are unaffected."
        );
      });
  }

  async function main(win) {
    const doc = win.document;
    await loadLocalConfig(win);
    const config = win.ACCU_TRACKER_CONFIG || {};
    let data;
    try {
      data = await loadOffsets(win.fetch.bind(win));
    } catch (error) {
      console.error(error);
      showNotice(doc, "data-error", "Data could not load: " + error.message);
      setHidden(doc, "offsets-content", true);
      return "no-data";
    }
    if (!data.published) {
      showNotice(doc, "offsets-notice", NOT_PUBLISHED_MESSAGE);
      setHidden(doc, "offsets-content", true);
      return "not-published";
    }
    const page = renderPage(doc, data);
    let sdk;
    try {
      sdk = await waitForSdk(win);
    } catch (error) {
      console.error(error);
      showNotice(
        doc,
        "map-notice",
        "The map could not load because the ArcGIS Maps SDK did not load from js.arcgis.com. " +
          "The tables below are unaffected."
      );
      return "no-sdk";
    }
    try {
      await initMap(win, sdk, data, page, String(config.arcgisApiKey || ""));
      return "map";
    } catch (error) {
      console.error(error);
      showNotice(doc, "map-notice", "The map could not load. The tables below are unaffected.");
      return "map-error";
    }
  }

  function start(win) {
    const ready = new Promise((resolve) => {
      const go = () => resolve(main(win));
      if (win.document.readyState === "loading") {
        win.document.addEventListener("DOMContentLoaded", go, { once: true });
      } else {
        go();
      }
    });
    win.AccuOffsetsApp = Object.freeze({ ready });
    return ready;
  }

  return Object.freeze({
    MANIFEST_URL,
    DATA_DIR,
    FORMAT_VERSION,
    OFFSET_FILES,
    SAFE_FILE_NAME,
    TREND_CLASSES,
    TREND_COLOURS,
    TREND_LABELS,
    TREND_ALPHA,
    TREND_MIN_YEARS,
    NOT_PUBLISHED_MESSAGE,
    LAYER_COPYRIGHT,
    BASEMAP,
    WA_CENTER,
    WA_ZOOM,
    VIEW_WKID,
    BASEMAP_NOTICES,
    SDK_MODULES,
    OFFSET_COLUMNS,
    OVERLAP_COLUMNS,
    NDVI_COLUMNS,
    dataFileUrl,
    loadOffsets,
    trendClassOf,
    layerCollection,
    trendRenderer,
    trendCounts,
    legendItems,
    renderLegend,
    formatNumber,
    formatHectares,
    formatShare,
    formatSlope,
    yesNo,
    recorded,
    trendByOffset,
    sortRows,
    renderTable,
    renderPage,
    crsNote,
    showNotice,
    setHidden,
    showBasemapNotice,
    watchBasemap,
    loadLocalConfig,
    waitForSdk,
    initMap,
    main,
    start,
  });
});
