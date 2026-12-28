import { useRef, useEffect, useId } from "react";
import L from "leaflet";
import { feature } from "topojson-client";
import world from "world-atlas/countries-110m.json";
import "leaflet/dist/leaflet.css";
import { online, kind, fmt } from "./services/api";
const countries = feature(world, world.objects.countries);
// Keep each polygon continuous where Natural Earth crosses the date line.
for (const { geometry } of countries.features) {
  const polygons =
    geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  for (const polygon of polygons) {
    for (const ring of polygon) {
      for (let i = 1; i < ring.length; i++) {
        const delta = ring[i][0] - ring[i - 1][0];
        ring[i] = [ring[i][0] - 360 * Math.round(delta / 360), ring[i][1]];
      }
    }
  }
}
const coords = (p) =>
  p?.latitude != null && p.longitude != null ? [p.latitude, p.longitude] : null;
const colos = {
  BOM: [19.09, 72.87],
  SIN: [1.36, 103.99],
  FRA: [50.04, 8.57],
  ORD: [41.97, -87.9],
};
function marker(map, pt, name, description, color, side, shape = "circle") {
  const glyph =
    shape === "circle"
      ? '<circle cx="14" cy="14" r="6"/>'
      : shape === "square"
        ? '<rect x="8" y="8" width="12" height="12" rx="2"/>'
        : '<path d="M14 5 23 14 14 23 5 14Z"/>';
  const icon = L.divIcon({
    className: "pin",
    iconSize: [28, 28],
    html:
      '<svg width="28" height="28" viewBox="0 0 28 28"><circle cx="14" cy="14" r="14" fill="' +
      color +
      '" opacity=".25"/><g fill="' +
      color +
      '" stroke="white" stroke-width="2">' +
      glyph +
      "</g></svg>",
  });
  const tooltip = document.createElement("b");
  tooltip.textContent = name;
  const popup = document.createElement("span");
  popup.textContent = description;
  L.marker(pt, { icon, title: name })
    .addTo(map)
    .bindTooltip(tooltip, {
      permanent: true,
      direction: side,
      offset: [0, side === "top" ? -9 : 9],
    })
    .bindPopup(popup);
}
function arc(map, a, b, color, dash) {
  const points = Array.from({ length: 61 }, (_, i) => {
    const t = i / 60;
    return [
      a[0] +
        (b[0] - a[0]) * t +
        Math.sin(t * Math.PI) * Math.abs(a[1] - b[1]) * 0.13,
      a[1] + (b[1] - a[1]) * t,
    ];
  });
  L.polyline(points, {
    color,
    weight: 1.7,
    dashArray: dash,
    interactive: false,
    opacity: 0.92,
  }).addTo(map);
}
export default function NetworkMap({ nodes, gateway, selected, full = false }) {
  const host = useRef(null),
    id = useId().replace(/[^a-z0-9]/gi, "");
  const spec = JSON.stringify({ nodes, gateway, selected });
  const ref = useRef(null);
  const viewport = useRef(null);
  useEffect(() => {
    const { nodes, gateway, selected } = JSON.parse(spec);
    const map = L.map(host.current, {
      zoomAnimation: false,
      fadeAnimation: false,
      markerZoomAnimation: false,
      zoomSnap: 0.1,
      zoomDelta: 0.5,
      scrollWheelZoom: false,
      zoomControl: full,
      dragging: full,
      touchZoom: full,
      doubleClickZoom: full,
      keyboard: full,
      attributionControl: true,
      maxZoom: 10,
      minZoom: 0,
    });
    map.attributionControl.setPrefix(false);
    const tiles = import.meta.env.VITE_OSM_TILE_PATH;
    const local =
      tiles?.startsWith("/") &&
      !tiles.startsWith("//") &&
      !tiles.includes("\\");
    if (local)
      L.tileLayer(tiles, { attribution: "© OpenStreetMap contributors" }).addTo(
        map,
      );
    else
      L.geoJSON(countries, {
        interactive: false,
        style: {
          color: "#415c87",
          opacity: 0.8,
          weight: 0.55,
          fillOpacity: 1,
          fillColor: "url(#" + id + ")",
        },
        attribution: "Natural Earth",
      }).addTo(map);
    const home = () =>
      map.fitBounds(
        [
          [-46, -155],
          [73, 159],
        ],
        { padding: [12, 12], animate: false },
      );
    if (full && viewport.current) map.setView(...viewport.current);
    else home();
    const loc = (n) => coords(n.location);
    const places = nodes.filter(loc);
    const core =
      places.find((n) => n.region === gateway?.orchestrator_region) ||
      places.find((n) => n.health);
    if (core)
      for (const n of places.filter((n) => n !== core))
        arc(
          map,
          loc(core),
          loc(n),
          n.region === selected ? "#26e3c2" : "#719aff",
          n.region === selected ? null : "5 5",
        );
    for (const n of places) {
      const sim = kind(n) === "Simulated";
      marker(
        map,
        loc(n),
        n.label,
        n.label +
          " · " +
          kind(n) +
          " · " +
          (sim
            ? "No probes"
            : online(n)
              ? fmt(n.health.edge_probe_ms, " ms")
              : "Offline"),
        sim ? "#9faeff" : online(n) ? "#17d8ad" : "#ff695d",
        n.region === "asia-southeast1" ? "bottom" : "top",
        sim ? "square" : "circle",
      );
    }
    if (full) {
      const client = coords(gateway?.client),
        colo = colos[gateway?.colo];
      if (client && colo) arc(map, client, colo, "#ffa649");
      if (colo && core) arc(map, colo, loc(core), "#ffa649");
      if (client)
        marker(
          map,
          client,
          "Client",
          "Approximate IP location · " + (gateway.client.city || ""),
          "#ffaf55",
          "left",
          "diamond",
        );
      if (colo)
        marker(
          map,
          colo,
          gateway.colo,
          "Cloudflare colo · approximate city",
          "#36bffa",
          "right",
          "square",
        );
    }
    ref.current = {
      map,
      home,
      focus: () => core && map.setView(loc(core), 5, { animate: false }),
    };
    const resize = new ResizeObserver(() => {
      map.invalidateSize();
      if (!full) home();
    });
    resize.observe(host.current);
    return () => {
      resize.disconnect();
      if (full) viewport.current = [map.getCenter(), map.getZoom()];
      map.remove();
      ref.current = null;
    };
  }, [spec, full, id]);
  return (
    <div className={"geomap " + (full ? "fullmap" : "")}>
      <svg width="0" height="0" className="absolute">
        <defs>
          <pattern id={id} width="4" height="4" patternUnits="userSpaceOnUse">
            <rect width="4" height="4" fill="#233e68" />
            <circle cx="2" cy="2" r="1.1" fill="#5374a1" />
          </pattern>
        </defs>
      </svg>
      <div ref={host} className="maphost" />
      {full && (
        <div className="mapbuttons">
          <button onClick={() => ref.current.home()}>World</button>
          <button onClick={() => ref.current.focus()}>Gateway</button>
        </div>
      )}
    </div>
  );
}
