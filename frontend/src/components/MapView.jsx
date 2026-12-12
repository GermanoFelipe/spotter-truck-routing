import { useEffect, useMemo, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// The production bundle does not ship maplibre's worker next to its module; emit it as an asset.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { RISK_COLORS, formatTime } from "../risk.js";

maplibregl.setWorkerUrl(workerUrl);

const EMPTY = { type: "FeatureCollection", features: [] };
const heatVal = (hour) => ["get", "h" + hour];
const heatColor = (hour) => ["interpolate", ["linear"], heatVal(hour), 0, RISK_COLORS[0], 1, RISK_COLORS[1], 2, RISK_COLORS[2], 3, RISK_COLORS[3], 4, RISK_COLORS[4]];
const heatOpacity = (hour) => ["interpolate", ["linear"], heatVal(hour), 0, 0.06, 1, 0.3, 2, 0.45, 4, 0.6];
const selSort = (id) => ["case", ["==", ["get", "route"], id ?? -1], 1, 0];

function row(label, value) {
  const d = document.createElement("div");
  d.className = "popup-row";
  const a = document.createElement("span");
  a.textContent = label;
  const b = document.createElement("b");
  b.textContent = value;
  d.append(a, b);
  return d;
}

function popupContent(p) {
  const box = document.createElement("div");
  box.className = "popup";
  const head = document.createElement("div");
  head.className = "popup-head";
  head.textContent = `Mile ${Math.round(p.mile)} · ${formatTime(p.eta)}`;
  const pill = document.createElement("span");
  pill.className = "popup-pill";
  pill.textContent = p.level_name;
  pill.style.background = RISK_COLORS[p.level];
  if (p.level === 1) pill.style.color = "#1d2730";
  const reason = p.reason === "load" ? "load weight" : p.reason;
  box.append(head, pill, row("Wind", `${Number(p.wind_mph).toFixed(1)} mph`), row("Rain", `${Number(p.rain_in).toFixed(2)} in/h`), row("Snow", `${Number(p.snow_in).toFixed(2)} in/h`), row("Driven by:", reason));
  return box;
}
const levelColor = ["match", ["get", "level"], 0, RISK_COLORS[0], 1, RISK_COLORS[1], 2, RISK_COLORS[2], 3, RISK_COLORS[3], RISK_COLORS[4]];

export default function MapView({ result, selectedRouteId, onSelectRoute, hour }) {
  const el = useRef(null);
  const mapRef = useRef(null);
  const ready = useRef(false);
  const latest = useRef({});
  latest.current = { result, selectedRouteId, onSelectRoute, hour };

  const data = useMemo(() => {
    if (!result) return null;
    const routes = result.routes.map((r) => ({
      type: "Feature",
      properties: { id: r.id, rank: r.rank },
      geometry: { type: "LineString", coordinates: r.geometry },
    }));
    const checkpoints = result.routes.flatMap((r) =>
      r.checkpoints.map((c) => ({
        type: "Feature",
        properties: { route: r.id, ...c },
        geometry: { type: "Point", coordinates: [c.lon, c.lat] },
      }))
    );
    const heat = result.heatmap.cells.map((c) => ({
      type: "Feature",
      properties: Object.fromEntries(c.s.map((v, i) => ["h" + i, v])),
      geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    }));
    const bounds = new maplibregl.LngLatBounds();
    result.routes.forEach((r) => r.geometry.forEach((p) => bounds.extend(p)));
    const fc = (features) => ({ type: "FeatureCollection", features });
    // Circle radius that covers one grid cell on the ground at every zoom (doubles per zoom level).
    const lats = [...new Set(result.heatmap.cells.map((c) => c.lat))].sort((a, b) => a - b);
    const stepDeg = lats.length > 1 ? Math.min(...lats.slice(1).map((v, i) => v - lats[i])) : 0.5;
    const metersPerPxZ0 = (40075016 * Math.cos((bounds.getCenter().lat * Math.PI) / 180)) / 512;
    const r0 = (stepDeg * 111320 * 1.1) / metersPerPxZ0;
    const heatRadius = ["interpolate", ["exponential", 2], ["zoom"], 0, r0, 20, r0 * 2 ** 20];
    return { routes: fc(routes), checkpoints: fc(checkpoints), heat: fc(heat), bounds, heatRadius };
  }, [result]);

  // create the map once
  useEffect(() => {
    const map = new maplibregl.Map({
      container: el.current,
      style: "https://tiles.openfreemap.org/styles/positron",
      center: [-98, 38.5],
      zoom: 3.6,
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    map.on("load", () => {
      for (const id of ["heat", "routes", "checkpoints"]) map.addSource(id, { type: "geojson", data: EMPTY });
      map.addLayer({
        id: "heat", type: "circle", source: "heat",
        paint: {
          "circle-color": heatColor(0),
          "circle-opacity": heatOpacity(0),
          "circle-blur": 1,
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 14, 6, 40, 9, 120],
        },
      });
      map.addLayer({
        id: "routes-bg", type: "line", source: "routes",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#8a949e", "line-width": 4 },
      });
      map.addLayer({
        id: "routes-sel", type: "line", source: "routes", filter: ["==", ["get", "id"], -1],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#1c3d5a", "line-width": 6 },
      });
      map.addLayer({
        id: "checkpoints", type: "circle", source: "checkpoints",
        layout: { "circle-sort-key": selSort(null) },
        paint: { "circle-color": levelColor, "circle-radius": 5, "circle-stroke-color": "#fff", "circle-stroke-width": 1, "circle-opacity": 1 },
      });
      ready.current = true;
      map.fire("appsync");
    });

    map.on("click", (e) => {
      const { onSelectRoute } = latest.current;
      const [cp] = map.queryRenderedFeatures(e.point, { layers: ["checkpoints"] });
      if (cp) {
        const p = cp.properties;
        new maplibregl.Popup({ offset: 8 }).setLngLat(cp.geometry.coordinates).setDOMContent(popupContent(p)).addTo(map);
        return;
      }
      const [line] = map.queryRenderedFeatures(e.point, { layers: ["routes-bg", "routes-sel"] });
      if (line) onSelectRoute(line.properties.id);
    });
    for (const l of ["checkpoints", "routes-bg", "routes-sel"]) {
      map.on("mouseenter", l, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", l, () => (map.getCanvas().style.cursor = ""));
    }
    return () => { ready.current = false; map.remove(); };
  }, []);

  // new result: swap source data, fit bounds
  useEffect(() => {
    const map = mapRef.current;
    const apply = () => {
      map.getSource("routes").setData(data?.routes ?? EMPTY);
      map.getSource("checkpoints").setData(data?.checkpoints ?? EMPTY);
      map.getSource("heat").setData(data?.heat ?? EMPTY);
      if (data) map.setPaintProperty("heat", "circle-radius", data.heatRadius);
      if (data) map.fitBounds(data.bounds, { padding: { top: 60, bottom: 110, left: 60, right: 60 }, duration: 600 });
    };
    if (ready.current) apply();
    else map.once("appsync", apply);
  }, [data]);

  // selection: filter + checkpoint emphasis
  useEffect(() => {
    const map = mapRef.current;
    const apply = () => {
      map.setFilter("routes-sel", ["==", ["get", "id"], selectedRouteId ?? -1]);
      map.setLayoutProperty("checkpoints", "circle-sort-key", selSort(selectedRouteId));
      map.setPaintProperty("checkpoints", "circle-opacity", ["case", ["==", ["get", "route"], selectedRouteId ?? -1], 1, 0.35]);
    };
    if (ready.current) apply();
    else map.once("appsync", apply);
  }, [selectedRouteId]);

  // slider: paint property only
  useEffect(() => {
    const map = mapRef.current;
    const apply = () => {
      const h = latest.current.hour;
      map.setPaintProperty("heat", "circle-color", heatColor(h));
      map.setPaintProperty("heat", "circle-opacity", heatOpacity(h));
    };
    if (ready.current) apply();
    else map.once("appsync", apply);
  }, [hour]);

  return <div className="map" ref={el} />;
}
