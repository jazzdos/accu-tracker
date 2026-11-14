// SDK glue for the dashboard: loads the data, renders the page, then draws the map with the
// ArcGIS Maps SDK for JavaScript. The page logic lives in dashboard.js (tested under node).
(function () {
  "use strict";

  const D = window.AccuDashboard;

  const SDK_MODULES = [
    "@arcgis/core/config.js",
    "@arcgis/core/Map.js",
    "@arcgis/core/views/MapView.js",
    "@arcgis/core/layers/GeoJSONLayer.js",
  ];
  const SDK_POLL_MS = 100;
  const SDK_MAX_POLLS = 200;
  const LOCAL_HOSTS = ["localhost", "127.0.0.1", "[::1]"];

  // config.local.js holds a developer's own key. It is only requested on a local host.
  function loadLocalConfig() {
    return new Promise((resolve) => {
      if (!LOCAL_HOSTS.includes(location.hostname)) {
        resolve();
        return;
      }
      const script = document.createElement("script");
      script.src = "config.local.js";
      script.onload = () => resolve();
      script.onerror = () => resolve();
      document.head.append(script);
    });
  }

  // The SDK is one module script that defines the global $arcgis. Count polls, not time.
  function waitForSdk() {
    return new Promise((resolve, reject) => {
      let polls = 0;
      function check() {
        const sdk = window.$arcgis;
        if (sdk && typeof sdk.import === "function") {
          resolve(sdk);
          return;
        }
        polls += 1;
        if (polls >= SDK_MAX_POLLS) {
          reject(new Error("the ArcGIS Maps SDK did not load from js.arcgis.com"));
          return;
        }
        setTimeout(check, SDK_POLL_MS);
      }
      check();
    });
  }

  async function initMap(sdk, data, apiKey) {
    const [esriConfig, ArcGISMap, MapView, GeoJSONLayer] = await sdk.import(SDK_MODULES);
    if (apiKey) {
      esriConfig.apiKey = apiKey;
    }
    const flagged = D.withChangeFlag(data.areas, data.trend);
    const blob = new Blob([JSON.stringify(flagged)], {
      type: "application/geo+json",
    });
    const projectLayer = new GeoJSONLayer({
      url: URL.createObjectURL(blob),
      title: "WA project areas",
      copyright: D.LAYER_COPYRIGHT,
      outFields: ["*"],
      renderer: D.rendererFor(D.DEFAULT_COLOUR_MODE),
      popupTemplate: {
        title: "{name}",
        outFields: ["*"],
        content: (feature) => D.popupHtml(feature.graphic.attributes, data),
      },
    });
    // Switching the colouring swaps the renderer and the legend only: no fetch, Blob or new layer.
    const counts = D.trendCounts(flagged);
    D.applyColourMode(projectLayer, document, D.DEFAULT_COLOUR_MODE, counts);
    const select = document.getElementById("colour-by");
    if (select) {
      select.value = D.DEFAULT_COLOUR_MODE;
      select.addEventListener("change", () => {
        D.applyColourMode(projectLayer, document, select.value, counts);
      });
    }
    // With no key no basemap is requested, which avoids an Esri sign-in prompt.
    const map = new ArcGISMap({
      basemap: apiKey ? D.BASEMAP : null,
      layers: [projectLayer],
    });
    // The view's spatial reference is fixed so the project layer draws with no basemap (no key,
    // key refused, or allowance used up). The default view UI (zoom and the attribution widget,
    // which shows Powered by Esri and the data providers) is deliberately left alone.
    const view = new MapView({
      container: "map",
      map,
      center: D.WA_CENTER,
      zoom: D.WA_ZOOM,
      spatialReference: { wkid: D.VIEW_WKID },
    });
    D.watchBasemap(view, (reason, error) => {
      console.warn("Basemap unavailable:", reason, error);
      D.showBasemapNotice(document, reason);
    });
    projectLayer
      .when()
      .then(() => view.goTo(projectLayer.fullExtent))
      .catch((error) => {
        console.error(error);
        D.showNotice(
          document,
          "map-notice",
          "Project areas could not be drawn on the map. The tables below are unaffected."
        );
      });
  }

  async function main() {
    await loadLocalConfig();
    const config = window.ACCU_TRACKER_CONFIG || {};
    let data;
    try {
      data = await D.loadData(window.fetch.bind(window));
    } catch (error) {
      console.error(error);
      D.showNotice(document, "data-error", "Data could not load: " + error.message);
      return "no-data";
    }
    D.renderPage(document, data);
    let sdk;
    try {
      sdk = await waitForSdk();
    } catch (error) {
      console.error(error);
      D.showNotice(
        document,
        "map-notice",
        "The map could not load because the ArcGIS Maps SDK did not load from js.arcgis.com. " +
          "The tables below are unaffected."
      );
      return "no-sdk";
    }
    try {
      await initMap(sdk, data, String(config.arcgisApiKey || ""));
      return "map";
    } catch (error) {
      console.error(error);
      D.showNotice(document, "map-notice", "The map could not load. The tables below are unaffected.");
      return "map-error";
    }
  }

  const ready = new Promise((resolve) => {
    const start = () => resolve(main());
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", start, { once: true });
    } else {
      start();
    }
  });
  window.AccuApp = Object.freeze({ ready });
})();
