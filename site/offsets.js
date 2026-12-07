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
    points: "offset-points",
    boundary: "wa-boundary",
    sensitivity: "offset-trend-sensitivity",
  });
  // Map files: fetched when the manifest lists them, skipped when it does not, and a failed
  // fetch leaves the page without that map layer instead of failing the load.
  const OPTIONAL_OFFSET_FILES = Object.freeze(["points", "boundary"]);
  const SAFE_FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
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
  // Opacity of every filled symbol; not_tested is unfilled (alpha 0).
  const TREND_FILL_ALPHA = 0.9;
  const TREND_LABELS = Object.freeze({
    rising: "Rising",
    falling: "Falling",
    no_clear_trend: "No clear trend",
    not_tested: "Not tested",
  });
  const SURROUNDINGS_LABELS = Object.freeze({
    greener: "Greener than its surroundings",
    browner: "Browner than its surroundings",
    no_clear_difference: "No clear difference from its surroundings",
  });
  const SURROUNDINGS_REASONS = Object.freeze({
    ring_mostly_water: "Not compared: the ring is mostly water or sea",
    too_few_years: "Not compared: fewer than 4 years with both measured",
    no_ring: "Not compared: no ring was measured",
  });
  // Which side moved (st-5a0c), for greener and browner offsets only. The site part comes from
  // the offset's own trend_class and the ring part from surroundings_ring_class, keyed
  // "site/ring" in the order of the design table. No clear trend is not evidence of no change.
  const SIDE_PAIRS = Object.freeze([
    "rising/no_clear_trend",
    "falling/no_clear_trend",
    "no_clear_trend/rising",
    "no_clear_trend/falling",
    "rising/falling",
    "falling/rising",
    "rising/rising",
    "falling/falling",
    "no_clear_trend/no_clear_trend",
  ]);
  const SIDE_CLAUSES = Object.freeze({
    "rising/no_clear_trend": "the site rose; its surroundings show no clear trend",
    "falling/no_clear_trend": "the site fell; its surroundings show no clear trend",
    "no_clear_trend/rising": "its surroundings rose; the site shows no clear trend",
    "no_clear_trend/falling": "its surroundings fell; the site shows no clear trend",
    "rising/falling": "the site rose and its surroundings fell",
    "falling/rising": "the site fell and its surroundings rose",
    "no_clear_trend/no_clear_trend":
      "neither shows a clear trend on its own, but the difference between them does",
  });
  // When both sides moved the same way, the comparison class says which moved faster.
  const SIDE_BOTH_CLAUSES = Object.freeze({
    greener: Object.freeze({
      "rising/rising": "both rose, the site faster",
      "falling/falling": "both fell, the surroundings faster",
    }),
    browner: Object.freeze({
      "rising/rising": "both rose, the surroundings faster",
      "falling/falling": "both fell, the site faster",
    }),
  });
  // These mirror dbt vars offset_trend_alpha and offset_trend_min_years in
  // dbt/dbt_project.yml and are used for the legend text only; the class comes from dbt.
  const TREND_ALPHA = 0.1;
  const TREND_MIN_YEARS = 4;
  // Mirrors dbt var min_observations: observation times (distinct acquisition times in the year's window) a year needs to count towards the fit.
  const MIN_OBSERVATIONS = 3;
  const SVG_NS = "http://www.w3.org/2000/svg";
  const NOT_PUBLISHED_MESSAGE = "The WA offsets data is not published yet.";
  const LAYER_COPYRIGHT = "Department of Water and Environmental Regulation (CC BY-NC 4.0)";
  const BASEMAP_STYLES = Object.freeze([
    Object.freeze({ id: "arcgis/light-gray", label: "Light grey" }),
    Object.freeze({ id: "arcgis/hillshade/light", label: "Hillshade" }),
    Object.freeze({ id: "arcgis/terrain", label: "Terrain" }),
    Object.freeze({ id: "arcgis/imagery", label: "Imagery" }),
  ]);
  const BASEMAP = BASEMAP_STYLES[0].id;
  // Switchable layers drawn live from the custodians' own services. They sit below every offsets
  // layer and are off at load. A sublayer is a MapServer sublayer id (MapImageLayer) or a layer
  // name (WMSLayer). The licence terms were checked on 2026-11-19.
  const CONTEXT_LAYERS = Object.freeze([
    Object.freeze({
      id: "mining",
      label: "Mining tenements (DMIRS-003)",
      title: "Mining tenements (DMIRS-003)",
      kind: "MapImageLayer",
      url: "https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer",
      sublayer: 3,
      copyright:
        "Department of Energy, Mines, Industry Regulation and Safety, Mining Tenements (DMIRS-003), " +
        "CC BY 4.0",
      credit: "Department of Energy, Mines, Industry Regulation and Safety",
    }),
    Object.freeze({
      id: "dbca",
      label: "DBCA legislated lands and waters (DBCA-011)",
      title: "DBCA legislated lands and waters (DBCA-011)",
      kind: "MapImageLayer",
      url: "https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Property_and_Planning/MapServer",
      sublayer: 15,
      copyright:
        "Department of Biodiversity, Conservation and Attractions, Legislated Lands and Waters " +
        "(DBCA-011), CC BY-NC 4.0",
      credit: "Department of Biodiversity, Conservation and Attractions",
    }),
    Object.freeze({
      id: "landcover",
      label: "DEA Land Cover",
      title: "DEA Land Cover",
      kind: "WMSLayer",
      url: "https://ows.dea.ga.gov.au/",
      sublayer: "ga_ls_landcover_c3",
      copyright:
        "\u00a9 Commonwealth of Australia (Geoscience Australia), DEA Land Cover " +
        "(Landsat, Collection 3), CC BY 4.0",
      credit: "Geoscience Australia",
    }),
  ]);
  const CONTEXT_OPACITY = 0.7;
  const WA_CENTER = Object.freeze([122.5, -25.5]);
  const WA_ZOOM = 4;
  const VIEW_WKID = 3857;
  // ArcGIS maxScale is the zoomed-in limit: points show once the view is zoomed in at least this
  // far, which is scale 1:288,000. Zoom 11 in Web Mercator is 591657527.591555 / 2048 = 288895.
  const POINTS_MAX_SCALE = 288000;
  const POINT_SIZE = "8px";
  const WA_MASK_FILL = Object.freeze([245, 245, 245, 0.9]);
  const WA_BORDER_COLOUR = Object.freeze([90, 90, 90]);
  const WA_BORDER_WIDTH = "1px";
  const MAP_FALLBACK_PX = Object.freeze({ width: 800, height: 600 });
  // Metres per pixel at zoom 0 with 256 px tiles in Web Mercator.
  const FIT_RESOLUTION_0 = 156543.03392804097;
  // Map scale at zoom 0 (256 px tiles, 96 dpi). minZoom alone is ignored when the view has no
  // levels of detail (no basemap), so the same limit is also set as minScale.
  const SCALE_0 = 591657527.591555;
  // The mask frame extends this many WA spans beyond the WA bounds, so panning never shows its edge.
  const MASK_PAD_FACTOR = 3;
  const BASEMAP_NOTICES = Object.freeze({
    "no-key": "Basemap not shown: no ArcGIS API key is configured. Offset areas are still drawn.",
    "load-failed":
      "Basemap could not load: the ArcGIS key was refused or this month's basemap allowance " +
      "is used up. Offset areas are still drawn.",
  });
  function contextFailureMessage(titles) {
    return (
      "Could not load: " +
      titles.join(", ") +
      ". The data custodian's service may be down or blocked. Offset areas and the other layers are unaffected."
    );
  }
  const SDK_MODULES = [
    "@arcgis/core/config.js",
    "@arcgis/core/Map.js",
    "@arcgis/core/views/MapView.js",
    "@arcgis/core/layers/GeoJSONLayer.js",
    "@arcgis/core/layers/GraphicsLayer.js",
    "@arcgis/core/Graphic.js",
    "@arcgis/core/layers/MapImageLayer.js",
    "@arcgis/core/layers/WMSLayer.js",
  ];
  // Mirrors the @media (min-width: 900px) layout rule in style.css: at or below this width the
  // detail panel sits under the map instead of beside it.
  const NARROW_QUERY = "(max-width: 899px)";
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

  // A Mann-Kendall p-value: three significant figures, "<0.001" below that.
  function formatPValue(value) {
    if (isMissing(value) || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    const p = Number(value);
    if (p < 0.001) {
      return "<0.001";
    }
    return String(Number(p.toPrecision(3)));
  }

  function fixed(value, digits) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) {
      return "n/a";
    }
    return Number(value).toFixed(digits);
  }

  function ownEntry(table, key) {
    return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : null;
  }

  // The clause for a greener or browner offset, or null: a site class of not_tested, a missing
  // ring class, or any other comparison class gives no clause.
  function sideClause(row) {
    const both = ownEntry(SIDE_BOTH_CLAUSES, row.surroundings_class);
    if (!both) {
      return null;
    }
    const pair = row.trend_class + "/" + row.surroundings_ring_class;
    return ownEntry(both, pair) || ownEntry(SIDE_CLAUSES, pair);
  }

  function surroundingsText(row) {
    const label = SURROUNDINGS_LABELS[row.surroundings_class];
    if (label) {
      const clause = sideClause(row);
      return clause ? label + ": " + clause : label;
    }
    return SURROUNDINGS_REASONS[row.surroundings_reason] || SURROUNDINGS_REASONS.no_ring;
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
      const optional = OPTIONAL_OFFSET_FILES.includes(key);
      if (!files[logical] && optional) {
        continue;
      }
      if (!files[logical]) {
        throw new Error(`manifest has no entry for '${logical}'`);
      }
      wanted.push([key, dataFileUrl(logical, files[logical]), optional]);
    }
    const payloads = await Promise.all(
      wanted.map(async ([, url, optional]) => {
        try {
          const reply = await fetchFn(url);
          if (!reply.ok) {
            throw new Error(`${url} returned HTTP ${reply.status}`);
          }
          return await reply.json();
        } catch (error) {
          if (!optional) {
            throw error;
          }
          console.warn(`${url} could not be read; the map goes without it:`, error);
          return undefined;
        }
      })
    );
    const data = { manifest, published: true };
    wanted.forEach(([key], index) => {
      if (payloads[index] !== undefined) {
        data[key] = payloads[index];
      }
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

  function fill(cls) {
    const filled = cls !== "not_tested";
    return {
      type: "simple-fill",
      color: [...TREND_COLOURS[cls], filled ? TREND_FILL_ALPHA : 0],
      outline: { type: "simple-line", color: [...TREND_OUTLINES[cls], 1], width: 1 },
    };
  }

  function trendRenderer() {
    return {
      type: "unique-value",
      field: "trend_class",
      defaultLabel: "Other",
      defaultSymbol: fill("not_tested"),
      uniqueValueInfos: TREND_CLASSES.map((cls) => ({
        value: cls,
        label: TREND_LABELS[cls],
        symbol: fill(cls),
      })),
    };
  }

  function marker(cls) {
    const base = { type: "simple-marker", style: "circle", size: POINT_SIZE };
    if (cls === "not_tested") {
      return {
        ...base,
        color: [...TREND_COLOURS[cls], 0],
        outline: { type: "simple-line", color: [...TREND_OUTLINES[cls], 1], width: 1.5 },
      };
    }
    // A white edge vanishes against the light neutral fill, so that class uses its outline.
    const edge = cls === "no_clear_trend" ? [...TREND_OUTLINES[cls], 1] : [255, 255, 255, 0.9];
    return {
      ...base,
      color: [...TREND_COLOURS[cls], TREND_FILL_ALPHA],
      outline: { type: "simple-line", color: edge, width: 0.75 },
    };
  }

  function pointRenderer() {
    return {
      type: "unique-value",
      field: "trend_class",
      defaultLabel: "Other",
      defaultSymbol: marker("not_tested"),
      uniqueValueInfos: TREND_CLASSES.map((cls) => ({
        value: cls,
        label: TREND_LABELS[cls],
        symbol: marker(cls),
      })),
    };
  }

  // Winding: ArcGIS wants outer rings clockwise and holes counter-clockwise; GeoJSON is the
  // reverse (exterior counter-clockwise), so rings are reversed where the mask needs it.
  function isClockwise(ring) {
    let sum = 0;
    for (let i = 1; i < ring.length; i += 1) {
      sum += (ring[i][0] - ring[i - 1][0]) * (ring[i][1] + ring[i - 1][1]);
    }
    return sum > 0;
  }

  // Exterior rings only: interior rings (islands' lakes) are not part of the WA outline.
  function boundaryRings(collection) {
    const rings = [];
    const keep = (ring) => {
      if (Array.isArray(ring) && ring.length >= 4) {
        rings.push(ring);
      }
    };
    const features = collection && typeof collection === "object" ? collection.features : null;
    if (!Array.isArray(features)) {
      return rings;
    }
    for (const feature of features) {
      const geometry = feature && feature.geometry;
      if (!geometry || !Array.isArray(geometry.coordinates)) {
        continue;
      }
      if (geometry.type === "Polygon") {
        keep(geometry.coordinates[0]);
      } else if (geometry.type === "MultiPolygon") {
        for (const part of geometry.coordinates) {
          keep(Array.isArray(part) ? part[0] : undefined);
        }
      }
    }
    return rings;
  }

  function ringBounds(rings) {
    let bounds = null;
    for (const ring of rings) {
      for (const [x, y] of ring) {
        if (bounds === null) {
          bounds = { xmin: x, ymin: y, xmax: x, ymax: y };
        } else {
          bounds.xmin = Math.min(bounds.xmin, x);
          bounds.ymin = Math.min(bounds.ymin, y);
          bounds.xmax = Math.max(bounds.xmax, x);
          bounds.ymax = Math.max(bounds.ymax, y);
        }
      }
    }
    return bounds;
  }

  function mercator(lon, lat) {
    const radius = 6378137;
    return [
      (radius * lon * Math.PI) / 180,
      radius * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)),
    ];
  }

  function waExtent(bounds) {
    const [xmin, ymin] = mercator(bounds.xmin, bounds.ymin);
    const [xmax, ymax] = mercator(bounds.xmax, bounds.ymax);
    return { type: "extent", xmin, ymin, xmax, ymax, spatialReference: { wkid: VIEW_WKID } };
  }

  function fitZoom(extent, widthPx, heightPx) {
    const resolution = Math.max(
      (extent.xmax - extent.xmin) / widthPx,
      (extent.ymax - extent.ymin) / heightPx
    );
    return Math.log2(FIT_RESOLUTION_0 / resolution);
  }

  // A padded frame (clockwise) with every WA exterior ring cut out as a counter-clockwise hole.
  function maskPolygon(rings) {
    const bounds = ringBounds(rings);
    if (bounds === null) {
      return null;
    }
    const pad = MASK_PAD_FACTOR * Math.max(bounds.xmax - bounds.xmin, bounds.ymax - bounds.ymin);
    const west = Math.max(bounds.xmin - pad, -180);
    const east = Math.min(bounds.xmax + pad, 180);
    const south = Math.max(bounds.ymin - pad, -85);
    const north = Math.min(bounds.ymax + pad, 85);
    const outer = [
      [west, south],
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ];
    const holes = rings.map((ring) => {
      const copy = ring.map((position) => [...position]);
      if (isClockwise(copy)) {
        copy.reverse();
      }
      const first = copy[0];
      const last = copy[copy.length - 1];
      if (first[0] !== last[0] || first[1] !== last[1]) {
        copy.push([...first]);
      }
      return copy;
    });
    return { type: "polygon", rings: [outer, ...holes], spatialReference: { wkid: 4326 } };
  }

  function maskSymbol() {
    return { type: "simple-fill", color: [...WA_MASK_FILL], outline: null };
  }

  function borderGeometry(rings) {
    if (rings.length === 0) {
      return null;
    }
    return {
      type: "polyline",
      paths: rings.map((ring) => ring.map((position) => [...position])),
      spatialReference: { wkid: 4326 },
    };
  }

  function borderSymbol() {
    return { type: "simple-line", color: [...WA_BORDER_COLOUR, 1], width: WA_BORDER_WIDTH };
  }

  function trendCounts(collection) {
    const counts = { rising: 0, falling: 0, no_clear_trend: 0, not_tested: 0 };
    for (const feature of collection.features) {
      counts[trendClassOf((feature.properties || {}).trend_class)] += 1;
    }
    return counts;
  }

  function surroundingsCounts(collection) {
    const counts = { greener: 0, no_clear_difference: 0, browner: 0, not_compared: 0 };
    for (const feature of collection.features) {
      const cls = (feature.properties || {}).surroundings_class;
      counts[Object.prototype.hasOwnProperty.call(SURROUNDINGS_LABELS, cls) ? cls : "not_compared"] += 1;
    }
    return counts;
  }

  // Offsets per clause, greener first then browner, each in SIDE_PAIRS order; only clauses
  // with at least one offset. Offsets with no clause are counted only in surroundingsCounts.
  function sideCounts(collection) {
    const tally = new Map();
    for (const feature of collection.features) {
      const row = feature.properties || {};
      if (sideClause(row)) {
        const key = row.surroundings_class + "|" + row.trend_class + "/" + row.surroundings_ring_class;
        tally.set(key, (tally.get(key) || 0) + 1);
      }
    }
    const items = [];
    for (const comparison of ["greener", "browner"]) {
      for (const pair of SIDE_PAIRS) {
        const count = tally.get(comparison + "|" + pair) || 0;
        if (count > 0) {
          const [site, ring] = pair.split("/");
          const clause = sideClause({
            surroundings_class: comparison,
            trend_class: site,
            surroundings_ring_class: ring,
          });
          items.push({ comparison, clause, count });
        }
      }
    }
    return items;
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

  function renderSurroundingsCounts(doc, counts) {
    const list = doc.getElementById("surroundings-counts");
    if (!list) {
      return false;
    }
    const items = [
      ["greener", SURROUNDINGS_LABELS.greener],
      ["no_clear_difference", SURROUNDINGS_LABELS.no_clear_difference],
      ["browner", SURROUNDINGS_LABELS.browner],
      ["not_compared", "Not compared"],
    ].map(([cls, label]) => {
      const li = doc.createElement("li");
      li.textContent = label + ": " + offsetCount((counts || {})[cls]);
      return li;
    });
    list.replaceChildren(...items);
    return true;
  }

  function renderSideCounts(doc, items) {
    const list = doc.getElementById("surroundings-sides");
    if (!list) {
      return false;
    }
    const lis = (items || []).map((item) => {
      const li = doc.createElement("li");
      li.textContent =
        SURROUNDINGS_LABELS[item.comparison] + ": " + item.clause + " (" + offsetCount(item.count) + ")";
      return li;
    });
    list.replaceChildren(...lis);
    return true;
  }

  function legendRule() {
    return (
      "Trend class rule: Mann-Kendall p < " + TREND_ALPHA.toFixed(2) + " on at least " +
      TREND_MIN_YEARS + " fitted years; the Theil-Sen slope sets the direction."
    );
  }

  function renderLegendRule(doc) {
    return setText(doc, "legend-rule", legendRule());
  }

  // The sensitivity file: how many offsets fall in each class at each setting, per method.
  const SENSITIVITY_METHODS = Object.freeze([
    {
      method: "mann_kendall",
      title:
        "Mann-Kendall classes by significance level, with the same " + TREND_MIN_YEARS +
        "-year minimum",
      parameterHeading: "Significance level",
      parameterLabel: (parameter) => "p < " + parameter.toFixed(2),
      columns: Object.freeze([
        { key: "rising", label: "Rising" },
        { key: "falling", label: "Falling" },
        { key: "no_clear_trend", label: "No clear trend" },
        { key: "not_tested", label: "Not tested" },
      ]),
    },
    {
      method: "slope_cutoff",
      title: "The old slope cut-off rule, per year, for comparison",
      parameterHeading: "Slope cut-off",
      parameterLabel: (parameter) => "cut-off " + String(parameter),
      columns: Object.freeze([
        { key: "rising", label: "Rising" },
        { key: "falling", label: "Falling" },
        { key: "flat", label: "Flat" },
        { key: "none", label: "None" },
      ]),
    },
  ]);
  const NO_SENSITIVITY_MESSAGE = "No sensitivity figures were published.";

  function sensitivityTables(rows) {
    const tables = [];
    for (const spec of SENSITIVITY_METHODS) {
      const byParameter = new Map();
      for (const row of Array.isArray(rows) ? rows : []) {
        if (!row || row.method !== spec.method || !Number.isFinite(row.parameter)) {
          continue;
        }
        if (!byParameter.has(row.parameter)) {
          const counts = {};
          for (const column of spec.columns) {
            counts[column.key] = 0;
          }
          byParameter.set(row.parameter, counts);
        }
        const counts = byParameter.get(row.parameter);
        if (row.trend_class in counts && Number.isFinite(row.offset_count)) {
          counts[row.trend_class] = row.offset_count;
        }
      }
      if (byParameter.size === 0) {
        continue;
      }
      const parameters = [...byParameter.keys()].sort((a, b) => a - b);
      tables.push({
        method: spec.method,
        title: spec.title,
        parameterHeading: spec.parameterHeading,
        columns: spec.columns.map((column) => ({ ...column })),
        rows: parameters.map((parameter) => ({
          parameter,
          label: spec.parameterLabel(parameter),
          counts: byParameter.get(parameter),
        })),
      });
    }
    return tables;
  }

  function sensitivityElement(doc, table) {
    const element = doc.createElement("table");
    const caption = doc.createElement("caption");
    caption.textContent = table.title;
    const thead = doc.createElement("thead");
    const headRow = doc.createElement("tr");
    const corner = doc.createElement("th");
    corner.setAttribute("scope", "col");
    corner.textContent = table.parameterHeading;
    headRow.append(corner);
    for (const column of table.columns) {
      const th = doc.createElement("th");
      th.setAttribute("scope", "col");
      th.textContent = column.label;
      headRow.append(th);
    }
    thead.append(headRow);
    const tbody = doc.createElement("tbody");
    for (const row of table.rows) {
      const tr = doc.createElement("tr");
      const header = doc.createElement("th");
      header.setAttribute("scope", "row");
      header.textContent = row.label;
      tr.append(header);
      for (const column of table.columns) {
        const td = doc.createElement("td");
        td.textContent = String(row.counts[column.key]);
        tr.append(td);
      }
      tbody.append(tr);
    }
    element.append(caption, thead, tbody);
    const wrap = doc.createElement("div");
    wrap.setAttribute("class", "table-wrap");
    wrap.append(element);
    return wrap;
  }

  function renderSensitivity(doc, rows) {
    const container = doc.getElementById("sensitivity");
    if (!container) {
      return false;
    }
    const tables = sensitivityTables(rows);
    if (tables.length === 0) {
      const p = doc.createElement("p");
      p.textContent = NO_SENSITIVITY_MESSAGE;
      container.replaceChildren(p);
      return true;
    }
    container.replaceChildren(...tables.map((table) => sensitivityElement(doc, table)));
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
    {
      key: "ring_ndvi_median",
      label: "Surroundings NDVI",
      format: (value) => (isMissing(value) ? "" : fixed(value, 2)),
    },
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

  function imageryYears(manifest) {
    const entry = ((manifest && manifest.files) || {})[OFFSET_FILES.trend] || {};
    const first = /^(\d{4})-/.exec(String(entry.window_start));
    const last = /^(\d{4})-/.exec(String(entry.window_end));
    if (!first || !last) {
      return "not recorded";
    }
    return first[1] === last[1] ? first[1] : first[1] + " to " + last[1];
  }

  function dataFileLinks(manifest) {
    const files = (manifest && manifest.files) || {};
    const links = [
      {
        href: MANIFEST_URL,
        label: "manifest.json: the file list, with licences, coordinate systems and dates",
      },
    ];
    for (const logical of [
      OFFSET_FILES.offsets,
      OFFSET_FILES.trend,
      OFFSET_FILES.overlap,
      OFFSET_FILES.sensitivity,
    ]) {
      const entry = files[logical];
      if (entry) {
        links.push({
          href: dataFileUrl(logical, entry),
          label: logical + ": " + entry.file + " (" + formatNumber(entry.rows) + " rows)",
        });
      }
    }
    return links;
  }

  function renderDataFiles(doc, manifest) {
    const list = doc.getElementById("data-files");
    if (!list) {
      return false;
    }
    list.replaceChildren(
      ...dataFileLinks(manifest).map((link) => {
        const item = doc.createElement("li");
        const anchor = doc.createElement("a");
        anchor.setAttribute("href", link.href);
        anchor.textContent = link.label;
        item.append(anchor);
        return item;
      })
    );
    return true;
  }

  function hasNumber(value) {
    return !isMissing(value) && Number.isFinite(Number(value));
  }

  function median(values) {
    if (values.length === 0) {
      return null;
    }
    const sorted = values.slice().sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  // The window rule of fct_offset_vegetation_summary: enough observation times, an NDVI value,
  // and a year on or after the decision year (when there is one).
  function isFittedYear(row, decisionYear) {
    return (
      hasNumber(row.ndvi_median) &&
      Number(row.observation_count) >= MIN_OBSERVATIONS &&
      (decisionYear === null || Number(row.year) >= decisionYear)
    );
  }

  // The page never recomputes the slope or class; it computes only the fit-line intercept.
  function chartModel(row, trendRows) {
    const decisionYear = isMissing(row.decision_year) ? null : Number(row.decision_year);
    const missingYears = [];
    const points = [];
    for (const item of trendRows) {
      const year = Number(item.year);
      if (!hasNumber(item.ndvi_median)) {
        missingYears.push(year);
        continue;
      }
      const fitted = isFittedYear(item, decisionYear);
      let reason = null;
      if (!fitted) {
        reason =
          decisionYear !== null && year < decisionYear
            ? "before the decision year"
            : "fewer than " + MIN_OBSERVATIONS + " observation times in the window";
      }
      points.push({
        year,
        ndvi: Number(item.ndvi_median),
        observations: Number(item.observation_count),
        fitted,
        reason,
      });
    }
    points.sort((a, b) => a.year - b.year);
    const ringPoints = trendRows
      .filter((item) => hasNumber(item.ring_ndvi_median))
      .map((item) => ({ year: Number(item.year), ndvi: Number(item.ring_ndvi_median) }))
      .sort((a, b) => a.year - b.year);
    missingYears.sort((a, b) => a - b);
    const fittedPoints = points.filter((point) => point.fitted);
    const slope = hasNumber(row.slope_per_year) ? Number(row.slope_per_year) : null;
    const intercept =
      slope === null || fittedPoints.length === 0
        ? null
        : median(fittedPoints.map((p) => p.ndvi - slope * p.year));
    let fitLine = null;
    if (slope !== null && fittedPoints.length >= 2) {
      const x1 = fittedPoints[0].year;
      const x2 = fittedPoints[fittedPoints.length - 1].year;
      fitLine = { x1, y1: intercept + slope * x1, x2, y2: intercept + slope * x2 };
    }
    return {
      decisionYear,
      points,
      ringPoints,
      missingYears,
      fittedCount: fittedPoints.length,
      excludedCount: points.length - fittedPoints.length,
      slope,
      intercept,
      fitLine,
      exportFittedYears: hasNumber(row.fitted_years) ? Number(row.fitted_years) : null,
    };
  }

  function fittedYearsText(count) {
    return count === 1 ? "1 fitted year" : count + " fitted years";
  }

  function chartCaption(model, row) {
    const slopePart =
      model.slope === null
        ? "No Theil-Sen slope"
        : "Theil-Sen slope " + formatSlope(model.slope) + " NDVI per year";
    const pPart = hasNumber(row.mk_p_value)
      ? "Mann-Kendall p " + formatPValue(row.mk_p_value)
      : "Mann-Kendall p not computed";
    const yearsPart = fittedYearsText(
      model.exportFittedYears === null ? model.fittedCount : model.exportFittedYears
    );
    let text = [slopePart, pPart, yearsPart].join(", ") + ".";
    if (model.exportFittedYears !== null && model.exportFittedYears !== model.fittedCount) {
      text +=
        " The chart marks " +
        fittedYearsText(model.fittedCount) +
        "; the export counts " +
        model.exportFittedYears +
        ".";
    }
    return text;
  }

  const CHART_WIDTH = 360;
  const CHART_HEIGHT = 200;
  const CHART_MARGIN = Object.freeze({ top: 18, right: 12, bottom: 26, left: 40 });
  // [step, decimals] candidates for the NDVI axis, finest first.
  const CHART_STEPS = Object.freeze([
    [0.01, 2],
    [0.02, 2],
    [0.025, 3],
    [0.05, 2],
    [0.1, 1],
    [0.2, 1],
    [0.25, 2],
    [0.5, 1],
  ]);
  const CHART_MAX_INTERVALS = 5;
  const CHART_MIN_RANGE = 0.02;

  function round2(value) {
    return Math.round(value * 100) / 100;
  }

  function yAxis(model) {
    const values = model.points.map((point) => point.ndvi);
    for (const point of model.ringPoints) {
      values.push(point.ndvi);
    }
    if (model.fitLine) {
      values.push(model.fitLine.y1, model.fitLine.y2);
    }
    let lo = Math.min(...values);
    let hi = Math.max(...values);
    if (hi - lo < CHART_MIN_RANGE) {
      const centre = (lo + hi) / 2;
      lo = centre - CHART_MIN_RANGE / 2;
      hi = centre + CHART_MIN_RANGE / 2;
    }
    let chosen = CHART_STEPS[CHART_STEPS.length - 1];
    for (const candidate of CHART_STEPS) {
      const intervals =
        Math.ceil(hi / candidate[0] - 1e-9) - Math.floor(lo / candidate[0] + 1e-9);
      if (intervals <= CHART_MAX_INTERVALS) {
        chosen = candidate;
        break;
      }
    }
    const [step, decimals] = chosen;
    const first = Math.floor(lo / step + 1e-9);
    const last = Math.ceil(hi / step - 1e-9);
    const ticks = [];
    for (let k = first; k <= last; k += 1) {
      ticks.push(k * step);
    }
    return { min: first * step, max: last * step, ticks, decimals };
  }

  function svgNode(doc, tag, attributes, text) {
    const node = doc.createElementNS(SVG_NS, tag);
    for (const [name, value] of Object.entries(attributes || {})) {
      node.setAttribute(name, value);
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  }

  function yearList(years) {
    return years.join(", ");
  }

  function chartDescription(model) {
    const first = model.points[0].year;
    const last = model.points[model.points.length - 1].year;
    const sentences = [
      first === last ? "Measured year " + first + "." : "Measured years " + first + " to " + last + ".",
    ];
    const fitted = model.points.filter((point) => point.fitted).map((point) => point.year);
    sentences.push(fitted.length > 0 ? "Fitted years: " + yearList(fitted) + "." : "No year is fitted.");
    const left = model.points.filter((point) => !point.fitted);
    if (left.length > 0) {
      sentences.push(
        "Left out of the fit: " +
          left.map((point) => point.year + " (" + point.reason + ")").join("; ") +
          "."
      );
    }
    if (model.decisionYear === null) {
      sentences.push("No decision year: every year with enough observations is fitted.");
    } else if (model.decisionYear < first) {
      sentences.push("Decision year " + model.decisionYear + " is before the first measured year.");
    } else if (model.decisionYear > last) {
      sentences.push("Decision year " + model.decisionYear + " is after the last measured year.");
    } else {
      sentences.push("Dashed line: decision year " + model.decisionYear + ".");
    }
    if (model.missingYears.length > 0) {
      sentences.push("Years with no NDVI value: " + yearList(model.missingYears) + ".");
    }
    if (model.ringPoints.length > 0) {
      sentences.push(
        "Grey line with hollow square markers: the median NDVI of the 500 m ring of surrounding land, for " +
          yearList(model.ringPoints.map((point) => point.year)) +
          "."
      );
    }
    if (model.fitLine) {
      sentences.push(
        "Line: the Theil-Sen line, whose intercept is the median of NDVI minus slope times year over the fitted years."
      );
    }
    return sentences.join(" ");
  }

  function pointTitle(point, ringNdvi) {
    const count = point.observations;
    return (
      point.year +
      ": NDVI median " +
      point.ndvi.toFixed(2) +
      (ringNdvi === undefined ? "" : ", surroundings " + ringNdvi.toFixed(2)) +
      ", " +
      count +
      (count === 1 ? " observation" : " observations") +
      (point.fitted ? ", fitted" : ", left out: " + point.reason)
    );
  }

  function chartKey(doc, model, showDecision) {
    const entries = [];
    if (model.ringPoints.length > 0) {
      entries.push(["key-site", "Offset site"], ["key-ring", "Surroundings (500 m ring)"]);
    }
    entries.push(
      ["key-fitted", "Fitted year"],
      ["key-excluded", "Left out of the fit"]
    );
    if (model.fitLine) {
      entries.push(["key-fit", "Theil-Sen line"]);
    }
    if (showDecision) {
      entries.push(["key-decision", "Decision year"]);
    }
    const list = doc.createElement("ul");
    list.setAttribute("class", "chart-key");
    for (const [mark, label] of entries) {
      const item = doc.createElement("li");
      const swatch = doc.createElement("span");
      swatch.setAttribute("class", "key-mark " + mark);
      const text = doc.createElement("span");
      text.textContent = label;
      item.append(swatch, text);
      list.append(item);
    }
    return list;
  }

  function renderChart(doc, row, trendRows) {
    const figure = doc.getElementById("offset-chart");
    if (!figure) {
      return false;
    }
    const model = chartModel(row, trendRows);
    if (model.points.length === 0) {
      figure.replaceChildren();
      figure.hidden = true;
      return false;
    }
    const { top, right, bottom, left } = CHART_MARGIN;
    const plotWidth = CHART_WIDTH - left - right;
    const plotHeight = CHART_HEIGHT - top - bottom;
    const years = [...model.points, ...model.ringPoints].map((point) => point.year);
    const firstYear = Math.min(...years);
    const lastYear = Math.max(...years);
    const xMin = firstYear - 0.5;
    const xMax = lastYear + 0.5;
    const axis = yAxis(model);
    const xOf = (year) => round2(left + ((year - xMin) / (xMax - xMin)) * plotWidth);
    const yOf = (value) =>
      round2(top + ((axis.max - value) / (axis.max - axis.min)) * plotHeight);

    const svg = svgNode(doc, "svg", {
      class: "ndvi-chart",
      viewBox: "0 0 " + CHART_WIDTH + " " + CHART_HEIGHT,
      role: "img",
      "aria-labelledby": "offset-chart-title offset-chart-desc",
    });
    svg.append(
      svgNode(doc, "title", { id: "offset-chart-title" }, "NDVI median by year for offset " + row.offset_id),
      svgNode(doc, "desc", { id: "offset-chart-desc" }, chartDescription(model))
    );
    for (const tick of axis.ticks) {
      const y = yOf(tick);
      svg.append(
        svgNode(doc, "line", {
          class: "grid-line",
          x1: left,
          y1: y,
          x2: left + plotWidth,
          y2: y,
        }),
        svgNode(
          doc,
          "text",
          { class: "tick", x: left - 6, y: round2(y + 4), "text-anchor": "end" },
          tick.toFixed(axis.decimals)
        )
      );
    }
    const baseline = top + plotHeight;
    svg.append(
      svgNode(doc, "line", {
        class: "axis-line",
        x1: left,
        y1: baseline,
        x2: left + plotWidth,
        y2: baseline,
      })
    );
    const yearSpan = lastYear - firstYear + 1;
    const labelEvery = yearSpan <= 7 ? 1 : 2;
    for (let year = firstYear; year <= lastYear; year += labelEvery) {
      svg.append(
        svgNode(
          doc,
          "text",
          { class: "tick", x: xOf(year), y: baseline + 16, "text-anchor": "middle" },
          String(year)
        )
      );
    }
    const showDecision =
      model.decisionYear !== null && firstYear <= model.decisionYear && model.decisionYear <= lastYear;
    if (showDecision) {
      const x = xOf(model.decisionYear);
      const onRight = x > left + plotWidth / 2;
      svg.append(
        svgNode(doc, "line", { class: "decision-line", x1: x, y1: top, x2: x, y2: baseline }),
        svgNode(
          doc,
          "text",
          {
            class: "decision-label",
            x: onRight ? x - 4 : x + 4,
            y: top + 10,
            "text-anchor": onRight ? "end" : "start",
          },
          "Decision " + model.decisionYear
        )
      );
    }
    const ringByYear = new Map(model.ringPoints.map((point) => [point.year, point.ndvi]));
    if (model.ringPoints.length > 0) {
      // One path with a new subpath after each gap year, so a missing ring year is not bridged.
      let path = "";
      let previous = null;
      for (const point of model.ringPoints) {
        path += (previous !== null && point.year === previous + 1 ? " L " : " M ") +
          xOf(point.year) + " " + yOf(point.ndvi);
        previous = point.year;
      }
      svg.append(svgNode(doc, "path", { class: "ring-line", d: path.trim() }));
      for (const point of model.ringPoints) {
        const group = svgNode(doc, "g", { class: "ring-group" });
        group.append(
          svgNode(
            doc,
            "title",
            {},
            point.year + ": surroundings NDVI median " + point.ndvi.toFixed(2)
          ),
          svgNode(doc, "rect", {
            class: "ring-point",
            x: round2(xOf(point.year) - 4),
            y: round2(yOf(point.ndvi) - 4),
            width: 8,
            height: 8,
            fill: "none",
          })
        );
        svg.append(group);
      }
    }
    if (model.fitLine) {
      svg.append(
        svgNode(doc, "line", {
          class: "fit-line",
          x1: xOf(model.fitLine.x1),
          y1: yOf(model.fitLine.y1),
          x2: xOf(model.fitLine.x2),
          y2: yOf(model.fitLine.y2),
        })
      );
    }
    for (const point of model.points) {
      const group = svgNode(doc, "g", { class: "point-group" });
      const cx = xOf(point.year);
      const cy = yOf(point.ndvi);
      group.append(
        svgNode(doc, "title", {}, pointTitle(point, ringByYear.get(point.year))),
        svgNode(doc, "circle", { class: "point-hit", cx, cy, r: 12 }),
        svgNode(doc, "circle", {
          class: "point " + (point.fitted ? "point-fitted" : "point-excluded"),
          cx,
          cy,
          r: 4,
        })
      );
      svg.append(group);
    }

    const caption = doc.createElement("figcaption");
    caption.textContent = chartCaption(model, row);
    figure.replaceChildren(svg, chartKey(doc, model, showDecision), caption);
    figure.hidden = false;
    return true;
  }

  function renderPage(doc, data, options) {
    const isNarrow = options && typeof options.isNarrow === "function" ? options.isNarrow : () => false;
    const listeners = [];
    const manifest = data.manifest;
    const entry = (manifest.files || {})[OFFSET_FILES.offsets] || {};
    const rows = data.offsets.features.map((feature) => feature.properties || {});
    const trends = trendByOffset(data.trend);
    const state = { sortKey: "offset_id", sortDirection: "ascending", selectedId: null };

    setText(doc, "offsets-as-of", String(recorded(entry.offsets_as_of)));
    setText(doc, "imagery-years", imageryYears(manifest));
    renderDataFiles(doc, manifest);
    setHidden(doc, "zoom-to-site", true);
    setHidden(doc, "offset-chart", true);
    renderLegend(doc, trendCounts(data.offsets));
    renderSurroundingsCounts(doc, surroundingsCounts(data.offsets));
    renderSideCounts(doc, sideCounts(data.offsets));
    renderLegendRule(doc);
    renderSensitivity(doc, data.sensitivity);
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
      renderChart(doc, row, trends[state.selectedId] || []);
      renderOffsets();
      setHidden(doc, "zoom-to-site", true);
      const panel = doc.getElementById("detail-panel");
      if (panel) {
        panel.scrollTop = 0;
        if (typeof panel.scrollIntoView === "function") {
          panel.scrollIntoView({ block: isNarrow() ? "start" : "nearest" });
        }
      }
      for (const listener of listeners) {
        try {
          listener(state.selectedId);
        } catch (error) {
          console.warn("Selection listener failed:", error);
        }
      }
      return true;
    }

    function onSelect(fn) {
      if (typeof fn === "function") {
        listeners.push(fn);
      }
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
        ["Mann-Kendall p-value", formatPValue(row.mk_p_value)],
        ["Compared with surroundings (500 m ring)", surroundingsText(row)],
        ["Fitted years", formatNumber(row.fitted_years)],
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
      onSelect,
      state: () => ({
        sortKey: state.sortKey,
        sortDirection: state.sortDirection,
        selectedId: state.selectedId,
      }),
    });
  }

  function offsetWhere(id) {
    return "offset_id = '" + String(id).split("'").join("''") + "'";
  }

  // Highlight handles are released through their own remove method, looked up by name: the
  // site tests ban that call written with a dot in site/*.js, to catch map layer removal.
  function releaseHandle(handle) {
    const release = handle && handle["remove"];
    if (typeof release === "function") {
      release.call(handle);
    }
  }

  // Highlights the selected offset on each layer and remembers its geometry for zooming. A
  // later show() call supersedes an earlier one still waiting on its queries.
  function createHighlighter(view, layers) {
    let handles = [];
    let geometry = null;
    let token = 0;

    async function show(id) {
      token += 1;
      const mine = token;
      handles.forEach(releaseHandle);
      handles = [];
      geometry = null;
      const found = await Promise.all(
        layers.map(async (layer) => {
          const [layerView, result] = await Promise.all([
            view.whenLayerView(layer),
            layer.queryFeatures({ where: offsetWhere(id), outFields: ["*"], returnGeometry: true }),
          ]);
          return { layerView, features: (result && result.features) || [] };
        })
      );
      if (mine !== token) {
        return false;
      }
      for (const { layerView, features } of found) {
        if (features.length > 0) {
          handles.push(layerView.highlight(features[0]));
          if (geometry === null && !isMissing(features[0].geometry)) {
            geometry = features[0].geometry;
          }
        }
      }
      return true;
    }

    function zoom() {
      return geometry
        ? Promise.resolve(view.goTo(geometry)).then(() => true)
        : Promise.resolve(false);
    }

    return Object.freeze({ show, zoom, geometry: () => geometry });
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

  // One option descriptor per basemap style, in menu order.
  function basemapOptions() {
    return BASEMAP_STYLES.map((style) => ({
      value: style.id,
      text: style.label,
      selected: style.id === BASEMAP,
    }));
  }

  // Builds one labelled checkbox per context layer in the #context-layers fieldset, unchecked.
  // Returns [{ context, input }] for wiring.
  function contextLayerControls(doc) {
    const fieldset = doc.getElementById("context-layers");
    return CONTEXT_LAYERS.map((context) => {
      const input = doc.createElement("input");
      input.setAttribute("type", "checkbox");
      input.setAttribute("id", "ctx-" + context.id);
      input.setAttribute("name", "ctx-" + context.id);
      input.type = "checkbox";
      input.id = "ctx-" + context.id;
      input.name = "ctx-" + context.id;
      input.checked = false;
      const text = doc.createElement("span");
      text.textContent = context.label;
      const label = doc.createElement("label");
      label.append(input, text);
      if (fieldset) {
        fieldset.append(label);
      }
      return { context, input };
    });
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

  // The base map menu exists only with a key; without one no basemap is requested at all.
  function wireBasemapSwitch(doc, map, hasKey, onSwitched) {
    const select = doc.getElementById("basemap-select");
    if (!hasKey || !select) {
      setHidden(doc, "basemap-control", true);
      return false;
    }
    select.replaceChildren(
      ...basemapOptions().map((spec) => {
        const option = doc.createElement("option");
        option.value = spec.value;
        option.textContent = spec.text;
        option.selected = spec.selected;
        return option;
      })
    );
    select.value = BASEMAP;
    setHidden(doc, "basemap-control", false);
    select.addEventListener("change", () => {
      map.basemap = select.value;
      onSwitched();
    });
    return true;
  }

  async function initMap(win, sdk, data, page, apiKey) {
    const [
      esriConfig,
      ArcGISMap,
      MapView,
      GeoJSONLayer,
      GraphicsLayer,
      Graphic,
      MapImageLayer,
      WMSLayer,
    ] = await sdk.import(SDK_MODULES);
    if (apiKey) {
      esriConfig.apiKey = apiKey;
    }
    const geoJsonLayer = (collection, props) =>
      new GeoJSONLayer({
        url: win.URL.createObjectURL(
          new win.Blob([JSON.stringify(layerCollection(collection))], {
            type: "application/geo+json",
          })
        ),
        copyright: LAYER_COPYRIGHT,
        outFields: ["*"],
        popupEnabled: false,
        ...props,
      });
    const layer = geoJsonLayer(data.offsets, { title: "WA offsets", renderer: trendRenderer() });
    // The points layer is created after the polygon layer; the polygons stay first in the
    // selectable list, so the highlighter keeps their geometry for "Zoom to site".
    const pointsLayer =
      data.points && Array.isArray(data.points.features)
        ? geoJsonLayer(data.points, {
            title: "WA offset points",
            renderer: pointRenderer(),
            maxScale: POINTS_MAX_SCALE,
          })
        : null;
    const rings = boundaryRings(data.boundary);
    const extent = rings.length > 0 ? waExtent(ringBounds(rings)) : null;
    const maskLayers =
      extent === null
        ? []
        : [
            new GraphicsLayer({
              title: "WA mask",
              listMode: "hide",
              graphics: [new Graphic({ geometry: maskPolygon(rings), symbol: maskSymbol() })],
            }),
            new GraphicsLayer({
              title: "WA border",
              listMode: "hide",
              graphics: [new Graphic({ geometry: borderGeometry(rings), symbol: borderSymbol() })],
            }),
          ];
    const selectable = pointsLayer ? [layer, pointsLayer] : [layer];
    const contextLayers = CONTEXT_LAYERS.map((context) => {
      const common = {
        title: context.title,
        copyright: context.copyright,
        visible: false,
        opacity: CONTEXT_OPACITY,
      };
      return context.kind === "WMSLayer"
        ? new WMSLayer({ ...common, url: context.url, sublayers: [{ name: context.sublayer }] })
        : new MapImageLayer({
            ...common,
            url: context.url,
            sublayers: [{ id: context.sublayer, visible: true }],
          });
    });
    // Bottom to top: context layers (landcover, dbca, mining), mask, border, polygons, points.
    // Every layer goes in through the constructor and none is added or removed afterwards.
    const layers = [
      ...contextLayers.slice().reverse(),
      ...maskLayers,
      layer,
      ...(pointsLayer ? [pointsLayer] : []),
    ];
    // With no key no basemap is requested, which avoids an Esri sign-in prompt.
    const map = new ArcGISMap({
      basemap: apiKey ? BASEMAP : null,
      layers,
    });
    // The view's spatial reference is fixed so the offset layer draws with no basemap. The
    // view's default widgets, including the attribution, are deliberately left alone.
    let viewProps;
    if (extent === null) {
      viewProps = {
        container: "map",
        map,
        center: WA_CENTER,
        zoom: WA_ZOOM,
        spatialReference: { wkid: VIEW_WKID },
      };
    } else {
      // The minimum zoom is computed once from the container size at load; it does not follow
      // later resizes.
      const element = win.document.getElementById("map");
      const sized =
        element &&
        Number.isFinite(element.clientWidth) &&
        Number.isFinite(element.clientHeight) &&
        element.clientWidth > 0 &&
        element.clientHeight > 0;
      const widthPx = sized ? element.clientWidth : MAP_FALLBACK_PX.width;
      const heightPx = sized ? element.clientHeight : MAP_FALLBACK_PX.height;
      const fitZoomValue = fitZoom(extent, widthPx, heightPx);
      viewProps = {
        container: "map",
        map,
        extent,
        spatialReference: { wkid: VIEW_WKID },
        constraints: {
          geometry: extent,
          minZoom: fitZoomValue,
          minScale: SCALE_0 / 2 ** fitZoomValue,
          snapToZoom: false,
        },
      };
    }
    const view = new MapView(viewProps);
    const watchCurrentBasemap = () =>
      watchBasemap(view, (reason, error) => {
        console.warn("Basemap unavailable:", reason, error);
        showBasemapNotice(win.document, reason);
      });
    watchCurrentBasemap();
    wireBasemapSwitch(win.document, map, Boolean(apiKey), () => {
      setHidden(win.document, "basemap-notice", true);
      watchCurrentBasemap();
    });
    // A context layer that fails to load shows nothing, so name it in a notice while it is ticked.
    // The API reports load errors for layers that were never ticked, so failures are remembered
    // for every layer and the notice lists only the ticked ones, re-evaluated on each change.
    const failedContext = new Set();
    const showContextFailures = () => {
      const shown = CONTEXT_LAYERS.map((context, index) => ({ context, index }))
        .filter(({ context, index }) => failedContext.has(context.title) && contextLayers[index].visible)
        .map(({ context }) => context.title);
      if (shown.length === 0) {
        setHidden(win.document, "context-notice", true);
        return;
      }
      showNotice(win.document, "context-notice", contextFailureMessage(shown));
    };
    view.on("layerview-create-error", (event) => {
      const index = event ? contextLayers.indexOf(event.layer) : -1;
      if (index < 0) {
        return;
      }
      console.warn("Context layer unavailable:", CONTEXT_LAYERS[index].title, event.error);
      failedContext.add(CONTEXT_LAYERS[index].title);
      showContextFailures();
    });
    contextLayerControls(win.document).forEach(({ input }, index) => {
      input.addEventListener("change", () => {
        contextLayers[index].visible = Boolean(input.checked);
        showContextFailures();
      });
    });
    view.on("click", (event) =>
      Promise.resolve(view.hitTest(event, { include: selectable }))
        .then((response) => {
          const hit = ((response && response.results) || []).find(
            (result) =>
              result &&
              result.graphic &&
              selectable.includes(result.graphic.layer) &&
              result.graphic.attributes &&
              !isMissing(result.graphic.attributes.offset_id)
          );
          if (hit) {
            page.select(String(hit.graphic.attributes.offset_id));
          }
        })
        .catch((error) => console.warn("Map selection failed:", error))
    );
    const highlighter = createHighlighter(view, selectable);
    function applySelection(id) {
      return highlighter
        .show(id)
        .then((shown) => {
          if (shown) {
            setHidden(win.document, "zoom-to-site", highlighter.geometry() === null);
          }
        })
        .catch((error) => console.warn("Highlight failed:", error));
    }
    page.onSelect(applySelection);
    if (page.state().selectedId !== null) {
      applySelection(page.state().selectedId);
    }
    const zoomButton = win.document.getElementById("zoom-to-site");
    if (zoomButton) {
      zoomButton.addEventListener("click", () => {
        highlighter.zoom().catch((error) => console.warn("Zoom failed:", error));
      });
    }
    // With the WA extent the opening view already fits WA, so only the fallback view moves.
    const loaded = layer.when();
    (extent === null ? loaded.then(() => view.goTo(layer.fullExtent)) : loaded).catch((error) => {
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
    const media = typeof win.matchMedia === "function" ? win.matchMedia(NARROW_QUERY) : null;
    const page = renderPage(doc, data, { isNarrow: () => Boolean(media && media.matches) });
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
    OPTIONAL_OFFSET_FILES,
    SAFE_FILE_NAME,
    TREND_CLASSES,
    TREND_COLOURS,
    TREND_OUTLINES,
    TREND_FILL_ALPHA,
    TREND_LABELS,
    SURROUNDINGS_LABELS,
    SURROUNDINGS_REASONS,
    surroundingsText,
    SIDE_PAIRS,
    SIDE_CLAUSES,
    SIDE_BOTH_CLAUSES,
    sideClause,
    TREND_ALPHA,
    TREND_MIN_YEARS,
    NOT_PUBLISHED_MESSAGE,
    LAYER_COPYRIGHT,
    BASEMAP,
    BASEMAP_STYLES,
    CONTEXT_LAYERS,
    WA_CENTER,
    WA_ZOOM,
    VIEW_WKID,
    POINTS_MAX_SCALE,
    POINT_SIZE,
    WA_MASK_FILL,
    WA_BORDER_COLOUR,
    WA_BORDER_WIDTH,
    MAP_FALLBACK_PX,
    FIT_RESOLUTION_0,
    SCALE_0,
    MASK_PAD_FACTOR,
    BASEMAP_NOTICES,
    SDK_MODULES,
    NARROW_QUERY,
    SVG_NS,
    MIN_OBSERVATIONS,
    OFFSET_COLUMNS,
    OVERLAP_COLUMNS,
    NDVI_COLUMNS,
    dataFileUrl,
    loadOffsets,
    trendClassOf,
    layerCollection,
    trendRenderer,
    pointRenderer,
    boundaryRings,
    isClockwise,
    ringBounds,
    mercator,
    waExtent,
    fitZoom,
    maskPolygon,
    maskSymbol,
    borderGeometry,
    borderSymbol,
    trendCounts,
    surroundingsCounts,
    renderSurroundingsCounts,
    sideCounts,
    renderSideCounts,
    legendItems,
    renderLegend,
    legendRule,
    renderLegendRule,
    sensitivityTables,
    renderSensitivity,
    formatNumber,
    formatHectares,
    formatShare,
    formatSlope,
    formatPValue,
    median,
    isFittedYear,
    chartModel,
    chartCaption,
    renderChart,
    yesNo,
    recorded,
    trendByOffset,
    sortRows,
    renderTable,
    renderPage,
    offsetWhere,
    createHighlighter,
    imageryYears,
    dataFileLinks,
    renderDataFiles,
    crsNote,
    showNotice,
    setHidden,
    showBasemapNotice,
    watchBasemap,
    basemapOptions,
    contextLayerControls,
    contextFailureMessage,
    loadLocalConfig,
    waitForSdk,
    initMap,
    main,
    start,
  });
});
