import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { MarkerClusterGroup } from "leaflet.markercluster";
import "leaflet.markercluster/dist/MarkerCluster.Default.css";
import { MapPinIcon } from "../Icons";

const KURNOOL_CENTER = [15.8065, 78.0435];

const COMPLAINT_COLORS = {
  OPEN: "#4338ca",
  Submitted: "#4338ca",
  UNDER_REVIEW: "#d97706",
  "Under Review": "#d97706",
  IN_PROGRESS: "#0284c7",
  "In Progress": "#0284c7",
  RESOLVED: "#16a34a",
  Resolved: "#16a34a",
};

const RISK_COLORS = {
  HIGH: "#dc2626",
  CRITICAL: "#dc2626",
  MEDIUM: "#d97706",
  LOW: "#16a34a",
  UNKNOWN: "#64748b",
};

function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function validCoord(lat, lng) {
  return (
    typeof lat === "number" &&
    typeof lng === "number" &&
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180
  );
}

function makeSubstationIcon(label) {
  return L.divIcon({
    className: "vp-div-icon",
    html: `<div class="vp-pin-substation" title="${esc(label)}">SS</div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    popupAnchor: [0, -15],
  });
}

function makeTransformerIcon(risk, hasOutage) {
  const color = RISK_COLORS[String(risk || "UNKNOWN").toUpperCase()] || RISK_COLORS.UNKNOWN;
  const ring = hasOutage ? " vp-pin-pulse-outage" : "";
  return L.divIcon({
    className: "vp-div-icon",
    html: `<div class="vp-pin-dt${ring}" style="background:${color};">DT</div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    popupAnchor: [0, -13],
  });
}

function makeOutageIcon() {
  return L.divIcon({
    className: "vp-div-icon",
    html: `<div class="vp-pin-outage" title="Active Outage">!</div>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
    popupAnchor: [0, -11],
  });
}

function makeConsumerIcon(status) {
  const active = String(status || "ACTIVE").toUpperCase() === "ACTIVE";
  const color = active ? "#0891b2" : "#64748b";
  return L.divIcon({
    className: "vp-div-icon",
    html: `<div class="vp-pin-consumer" style="background:${color};"></div>`,
    iconSize: [12, 12],
    iconAnchor: [6, 6],
    popupAnchor: [0, -6],
  });
}

function makeMeterIcon() {
  return L.divIcon({
    className: "vp-div-icon",
    html: `<div class="vp-pin-meter"><span></span></div>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
    popupAnchor: [0, -12],
  });
}

function makePickerIcon() {
  return L.divIcon({
    className: "vp-div-icon",
    html: `<div class="vp-pin-picker">📍</div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 28],
    popupAnchor: [0, -26],
  });
}

/**
 * Full-featured interactive Leaflet Maps API component for VidyutPravah.
 *
 * - Correct [latitude, longitude] ordering verified against Kurnool dataset bounds.
 * - Marker clustering (leaflet.markercluster) for 400 consumer meters.
 * - Cascade filters: Substation -> Feeder -> Transformer with auto-bounds fit.
 * - Base maps: OpenStreetMap Street, CartoDB Clean GIS, Esri Satellite.
 * - Overlays: Substations, Transformers (risk + outage ring), Simulated Topology Links,
 *   Active Outages, Complaints, Clustered Consumer Meters, Consumer Self Pin.
 * - Fullscreen / Presentation mode with automatic invalidateSize().
 * - Click/drag GPS picker (`pickable={true}`) for Consumer complaint submission.
 */
export function GridMap({
  title = "Kurnool Distribution Network — Live GIS Map",
  subtitle = "Real OpenStreetMap / Satellite tiles with PostgreSQL asset & meter coordinates.",
  substations = [],
  feeders = [],
  transformers = [],
  consumers = [],
  outages = [],
  complaints = [],
  topologyLinks = [],
  topologyDisclaimer = "Visualized connections are simulated database relationships, not verified physical electrical line routes.",
  filterOptions = null,
  filters = null,
  onFilterChange = null,
  consumerPin = null,
  focusedId = null,
  onSelectComplaint = null,
  onSelectTransformer = null,
  pickable = false,
  pickedLocation = null,
  onPickLocation = null,
  height = 480,
  showTopology = true,
  defaultSatellite = false,
}) {
  const panelRef = useRef(null);
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layersRef = useRef({});
  const markerIndexRef = useRef({});
  const pickerMarkerRef = useRef(null);
  const allBoundsRef = useRef([]);
  const [activeLayerInfo, setActiveLayerInfo] = useState(defaultSatellite ? "Esri Satellite" : "OpenStreetMap Street");
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [gpsStatus, setGpsStatus] = useState("");

  // Initialize Leaflet map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const osm = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    });
    const carto = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
      {
        attribution: "&copy; OpenStreetMap &copy; CARTO",
        subdomains: "abcd",
        maxZoom: 20,
      }
    );
    const satellite = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{x}/{y}",
      {
        attribution: "Tiles &copy; Esri — Source: Esri, Maxar, Earthstar Geographics",
        maxZoom: 19,
      }
    );

    const map = L.map(containerRef.current, {
      center: KURNOOL_CENTER,
      zoom: 13,
      scrollWheelZoom: true,
      layers: [defaultSatellite ? satellite : osm],
    });

    L.control.scale({ metric: true, imperial: false, position: "bottomleft" }).addTo(map);

    const topologyLayer = L.layerGroup().addTo(map);
    const consumersCluster = new MarkerClusterGroup({
      chunkedLoading: true,
      maxClusterRadius: 42,
      spiderfyOnMaxZoom: true,
      showCoverageOnHover: false,
      iconCreateFunction: (cluster) => {
        const count = cluster.getChildCount();
        const sizeClass = count >= 100 ? "lg" : count >= 25 ? "md" : "sm";
        return L.divIcon({
          html: `<div class="vp-cluster vp-cluster-${sizeClass}">${count}</div>`,
          className: "vp-div-icon",
          iconSize: sizeClass === "lg" ? [38, 38] : sizeClass === "md" ? [32, 32] : [26, 26],
        });
      },
    }).addTo(map);
    const complaintsLayer = L.layerGroup().addTo(map);
    const outagesLayer = L.layerGroup().addTo(map);
    const transformersLayer = L.layerGroup().addTo(map);
    const substationsLayer = L.layerGroup().addTo(map);
    const consumerSelfLayer = L.layerGroup().addTo(map);

    layersRef.current = {
      topologyLayer,
      consumersCluster,
      complaintsLayer,
      outagesLayer,
      transformersLayer,
      substationsLayer,
      consumerSelfLayer,
    };

    const baseMaps = {
      "OpenStreetMap Street": osm,
      "CartoDB Clean GIS": carto,
      "Esri Satellite": satellite,
    };
    const overlays = {
      "Simulated Links (SS → DT)": topologyLayer,
      "Substations": substationsLayer,
      "Transformers (Risk)": transformersLayer,
      "Active Outages": outagesLayer,
      "Complaints": complaintsLayer,
      "Consumer Meters (Clustered)": consumersCluster,
    };

    L.control.layers(baseMaps, overlays, { collapsed: true, position: "topright" }).addTo(map);
    map.on("baselayerchange", (e) => setActiveLayerInfo(e.name));

    if (pickable) {
      map.on("click", (e) => {
        onPickLocation?.({
          lat: Number(e.latlng.lat.toFixed(6)),
          lng: Number(e.latlng.lng.toFixed(6)),
        });
      });
    }

    mapRef.current = map;

    const ro = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
    });
    ro.observe(containerRef.current);
    const initTimer = setTimeout(() => map.invalidateSize({ animate: false }), 220);

    return () => {
      clearTimeout(initTimer);
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      layersRef.current = {};
      markerIndexRef.current = {};
      pickerMarkerRef.current = null;
    };
  }, [pickable, defaultSatellite]);

  // Listen to native fullscreen changes and keep tiles crisp
  useEffect(() => {
    const onFsChange = () => {
      const active = document.fullscreenElement === panelRef.current;
      setIsFullscreen(active);
      setTimeout(() => mapRef.current?.invalidateSize({ animate: false }), 220);
    };
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  // Refresh map size whenever CSS-fallback fullscreen toggles
  useEffect(() => {
    const t = setTimeout(() => mapRef.current?.invalidateSize({ animate: false }), 220);
    return () => clearTimeout(t);
  }, [isFullscreen]);

  // Populate all layers cleanly
  useEffect(() => {
    const map = mapRef.current;
    const layers = layersRef.current;
    if (!map || !layers.substationsLayer) return;

    layers.topologyLayer.clearLayers();
    layers.consumersCluster.clearLayers();
    layers.complaintsLayer.clearLayers();
    layers.outagesLayer.clearLayers();
    layers.transformersLayer.clearLayers();
    layers.substationsLayer.clearLayers();
    layers.consumerSelfLayer.clearLayers();
    markerIndexRef.current = {};

    const bounds = [];
    const ssById = {};

    // 1. Substations
    substations.forEach((s) => {
      if (!validCoord(s.latitude, s.longitude)) return;
      ssById[s.asset_id] = s;
      const m = L.marker([s.latitude, s.longitude], { icon: makeSubstationIcon(s.asset_id) });
      m.bindPopup(`
        <div class="vp-popup">
          <div class="vp-popup-title">Substation ${esc(s.asset_id)}</div>
          <div class="vp-popup-row"><strong>Zone:</strong> ${esc(s.name)}</div>
          <div class="vp-popup-row"><strong>Voltage:</strong> ${esc(s.metadata?.supply_voltage || "33/11 kV")}</div>
          <div class="vp-popup-row"><strong>Feeders / DTs:</strong> ${esc(s.metadata?.active_feeders ?? "—")} / ${esc(s.metadata?.active_transformers ?? "—")}</div>
          <div class="vp-popup-row"><strong>Consumers:</strong> ${esc(s.connected_consumer_count ?? "—")}</div>
          <div class="vp-popup-coords">${s.latitude.toFixed(5)}, ${s.longitude.toFixed(5)}</div>
        </div>
      `);
      m.addTo(layers.substationsLayer);
      markerIndexRef.current[s.asset_id] = { marker: m, lat: s.latitude, lng: s.longitude };
      bounds.push([s.latitude, s.longitude]);
    });

    // 2. Simulated Topology Connections (DB relationship, NOT verified line route)
    if (showTopology) {
      if (topologyLinks.length > 0) {
        topologyLinks.forEach((lnk) => {
          if (!Array.isArray(lnk.from_coords) || !Array.isArray(lnk.to_coords)) return;
          const color = lnk.has_active_outage
            ? "#dc2626"
            : RISK_COLORS[String(lnk.risk_band || "LOW").toUpperCase()] || "#4f46e5";
          L.polyline([lnk.from_coords, lnk.to_coords], {
            color,
            weight: lnk.has_active_outage ? 2.5 : 1.8,
            opacity: 0.6,
            dashArray: "6 5",
          })
            .bindTooltip(
              `${esc(lnk.from_id)} → ${esc(lnk.feeder_id || "")} → ${esc(lnk.to_id)} (Simulated link — not verified route)`,
              { sticky: true }
            )
            .addTo(layers.topologyLayer);
        });
      } else {
        transformers.forEach((t) => {
          const parentSs = ssById[t.substation_id];
          if (parentSs && validCoord(parentSs.latitude, parentSs.longitude) && validCoord(t.latitude, t.longitude)) {
            const color = RISK_COLORS[String(t.latest_risk_band || "LOW").toUpperCase()] || "#4f46e5";
            L.polyline(
              [
                [parentSs.latitude, parentSs.longitude],
                [t.latitude, t.longitude],
              ],
              { color, weight: 1.8, opacity: 0.55, dashArray: "6 5" }
            )
              .bindTooltip(`${esc(t.substation_id)} → ${esc(t.parent_id)} → ${esc(t.asset_id)} (Simulated)`, { sticky: true })
              .addTo(layers.topologyLayer);
          }
        });
      }
    }

    // 3. Transformers (risk-colored + pulsing ring for active outage)
    transformers.forEach((t) => {
      if (!validCoord(t.latitude, t.longitude)) return;
      const risk = String(t.latest_risk_band || "UNKNOWN").toUpperCase();
      const color = RISK_COLORS[risk] || RISK_COLORS.UNKNOWN;
      const activeOut = Number(t.active_outage_count || 0);
      const m = L.marker([t.latitude, t.longitude], { icon: makeTransformerIcon(risk, activeOut > 0) });

      const popupEl = document.createElement("div");
      popupEl.className = "vp-popup";
      popupEl.innerHTML = `
        <div class="vp-popup-title">Transformer ${esc(t.asset_id)}</div>
        <div class="vp-popup-row"><strong>Rated Capacity:</strong> ${esc(t.rated_capacity_kva)} kVA</div>
        <div class="vp-popup-row"><strong>Feeder / SS:</strong> ${esc(t.parent_id)} / ${esc(t.substation_id)}</div>
        <div class="vp-popup-row"><strong>Latest Peak:</strong> ${esc(t.latest_peak_kva ?? "—")} kVA (${esc(t.latest_utilisation_pct ?? "—")}%)</div>
        <div class="vp-popup-row"><strong>Risk (mock 70/90):</strong> <span style="font-weight:700;color:${color}">${esc(risk)}</span></div>
        ${activeOut > 0 ? `<div class="vp-popup-row" style="color:#dc2626;font-weight:700;">Active Outage Events: ${activeOut}</div>` : ""}
        <div class="vp-popup-row"><strong>Consumers:</strong> ${esc(t.connected_consumer_count ?? "—")}</div>
        <div class="vp-popup-row"><strong>Oil Temp / Voltage:</strong> ${esc(t.metadata?.oil_temp_c ?? "—")} °C / ${esc(t.metadata?.secondary_voltage_v ?? "—")} V</div>
        <div class="vp-popup-coords">${t.latitude.toFixed(5)}, ${t.longitude.toFixed(5)}</div>
      `;
      if (onSelectTransformer) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "vp-popup-btn";
        btn.textContent = "Load 7-Day Forecast";
        btn.onclick = () => onSelectTransformer(t.asset_id);
        popupEl.appendChild(btn);
      }
      m.bindPopup(popupEl);
      m.addTo(layers.transformersLayer);
      markerIndexRef.current[t.asset_id] = { marker: m, lat: t.latitude, lng: t.longitude };
      bounds.push([t.latitude, t.longitude]);
    });

    // 4. Active Outages (slight deterministic jitter so stacked events on same DT stay selectable)
    outages.forEach((o, idx) => {
      if (!validCoord(o.latitude, o.longitude)) return;
      const angle = (idx % 8) * (Math.PI / 4);
      const offset = 0.00028 + (Math.floor(idx / 8) % 3) * 0.0001;
      const lat = o.latitude + Math.sin(angle) * offset;
      const lng = o.longitude + Math.cos(angle) * offset;
      const m = L.marker([lat, lng], { icon: makeOutageIcon() });
      m.bindPopup(`
        <div class="vp-popup">
          <div class="vp-popup-title" style="color:#b91c1c;">Outage ${esc(o.event_id)}</div>
          <div class="vp-popup-row"><strong>Type:</strong> ${esc(o.event_type)}</div>
          <div class="vp-popup-row"><strong>Asset:</strong> ${esc(o.feeder_id || "—")} / ${esc(o.transformer_id || "—")}</div>
          <div class="vp-popup-row"><strong>Affected:</strong> ${esc(o.affected_consumer_count ?? "—")} consumers</div>
          <div class="vp-popup-row"><strong>Restoration:</strong> ${esc(o.restoration_status)}</div>
          ${o.field_note ? `<div class="vp-popup-row">${esc(o.field_note.slice(0, 130))}</div>` : ""}
        </div>
      `);
      m.addTo(layers.outagesLayer);
      bounds.push([lat, lng]);
    });

    // 5. Consumer Meters (clustered via leaflet.markercluster; strictly masked PII)
    consumers.forEach((cm) => {
      if (!validCoord(cm.latitude, cm.longitude)) return;
      if (consumerPin && cm.service_number === consumerPin.service_number) return;
      const m = L.marker([cm.latitude, cm.longitude], { icon: makeConsumerIcon(cm.connection_status) });
      m.bindPopup(`
        <div class="vp-popup">
          <div class="vp-popup-title">Meter ${esc(cm.service_number)}</div>
          <div class="vp-popup-row"><strong>Consumer:</strong> ${esc(cm.masked_name || "Masked")}</div>
          <div class="vp-popup-row"><strong>Contact:</strong> ${esc(cm.masked_contact || "***")}</div>
          <div class="vp-popup-row"><strong>Hierarchy:</strong> ${esc(cm.substation_id || "—")} → ${esc(cm.feeder_id || "—")} → ${esc(cm.transformer_id || "—")}</div>
          <div class="vp-popup-row"><strong>Category / Load:</strong> ${esc(cm.consumer_category || "—")} · ${esc(cm.sanctioned_load_kw ?? "—")} kW</div>
          <div class="vp-popup-row"><strong>Status:</strong> ${esc(cm.connection_status || "ACTIVE")}</div>
          <div class="vp-popup-coords">${cm.latitude.toFixed(5)}, ${cm.longitude.toFixed(5)}</div>
        </div>
      `);
      layers.consumersCluster.addLayer(m);
      bounds.push([cm.latitude, cm.longitude]);
    });

    // 6. Complaints
    complaints.forEach((c) => {
      const id = c.complaint_id || c.id;
      const lat = c.latitude ?? c.lat;
      const lng = c.longitude ?? c.lng;
      if (!validCoord(lat, lng)) return;
      const color = COMPLAINT_COLORS[c.status] || "#4338ca";
      const marker = L.circleMarker([lat, lng], {
        radius: 6.5,
        fillColor: color,
        color: "#ffffff",
        weight: 2,
        opacity: 1,
        fillOpacity: 0.92,
      });

      const popupEl = document.createElement("div");
      popupEl.className = "vp-popup";
      popupEl.innerHTML = `
        <div class="vp-popup-title">${esc(id)} · ${esc(c.category)}</div>
        <div class="vp-popup-row"><strong>Asset:</strong> ${esc(c.feeder_id || "—")} / ${esc(c.transformer_id || "—")}</div>
        <div class="vp-popup-row"><strong>Area:</strong> ${esc(c.area || "—")} · <strong>Lang:</strong> ${esc(c.language || "EN")}</div>
        <div class="vp-popup-row">${esc((c.complaint_text || c.description || "").slice(0, 140))}</div>
        <div class="vp-popup-row" style="font-weight:700;color:${color}">Status: ${esc(c.status)} · ${esc(c.priority || "MEDIUM")}</div>
        <div class="vp-popup-coords">${lat.toFixed(5)}, ${lng.toFixed(5)}</div>
      `;
      if (onSelectComplaint) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "vp-popup-btn";
        btn.textContent = "Inspect Complaint";
        btn.onclick = () => onSelectComplaint(id);
        popupEl.appendChild(btn);
      }
      marker.bindPopup(popupEl);
      marker.addTo(layers.complaintsLayer);
      markerIndexRef.current[id] = { marker, lat, lng };
      bounds.push([lat, lng]);
    });

    // 7. Consumer self meter pin
    if (consumerPin && validCoord(consumerPin.latitude, consumerPin.longitude)) {
      const m = L.marker([consumerPin.latitude, consumerPin.longitude], { icon: makeMeterIcon() });
      m.bindPopup(`
        <div class="vp-popup">
          <div class="vp-popup-title">Your Meter: ${esc(consumerPin.service_number)}</div>
          <div class="vp-popup-row"><strong>Substation:</strong> ${esc(consumerPin.substation_id || "—")}</div>
          <div class="vp-popup-row"><strong>Feeder / DT:</strong> ${esc(consumerPin.feeder_id || "—")} / ${esc(consumerPin.transformer_id || "—")}</div>
          <div class="vp-popup-row"><strong>Sanctioned Load:</strong> ${esc(consumerPin.sanctioned_load_kw ?? "—")} kW</div>
          <div class="vp-popup-coords">${consumerPin.latitude.toFixed(5)}, ${consumerPin.longitude.toFixed(5)}</div>
        </div>
      `);
      m.addTo(layers.consumerSelfLayer);
      bounds.push([consumerPin.latitude, consumerPin.longitude]);
    }

    allBoundsRef.current = bounds;
    if (bounds.length > 0 && !focusedId && !pickable) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
    }
  }, [
    substations,
    transformers,
    consumers,
    outages,
    complaints,
    topologyLinks,
    consumerPin,
    showTopology,
    focusedId,
    pickable,
    onSelectComplaint,
    onSelectTransformer,
  ]);

  // Draggable picker marker for Consumer complaints
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !pickable || !pickedLocation || !validCoord(pickedLocation.lat, pickedLocation.lng)) return;

    if (!pickerMarkerRef.current) {
      const pm = L.marker([pickedLocation.lat, pickedLocation.lng], {
        icon: makePickerIcon(),
        draggable: true,
      }).addTo(map);
      pm.on("dragend", () => {
        const pos = pm.getLatLng();
        onPickLocation?.({
          lat: Number(pos.lat.toFixed(6)),
          lng: Number(pos.lng.toFixed(6)),
        });
      });
      pm.bindTooltip("Drag to refine fault pin", { direction: "top", offset: [0, -24] });
      pickerMarkerRef.current = pm;
    } else {
      pickerMarkerRef.current.setLatLng([pickedLocation.lat, pickedLocation.lng]);
    }
    map.setView([pickedLocation.lat, pickedLocation.lng], Math.max(map.getZoom(), 15), { animate: true });
  }, [pickable, pickedLocation, onPickLocation]);

  // Focus on selected asset or complaint
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusedId) return;
    const entry = markerIndexRef.current[focusedId];
    if (entry) {
      map.flyTo([entry.lat, entry.lng], 16, { duration: 0.6 });
      entry.marker.openPopup();
    }
  }, [focusedId]);

  const handleFitAll = () => {
    const map = mapRef.current;
    if (!map) return;
    if (allBoundsRef.current.length > 0) {
      map.fitBounds(allBoundsRef.current, { padding: [36, 36], maxZoom: 15 });
    } else {
      map.setView(KURNOOL_CENTER, 13);
    }
  };

  const handleToggleFullscreen = async () => {
    const el = panelRef.current;
    if (!el) return;
    try {
      if (document.fullscreenElement === el) {
        await document.exitFullscreen();
      } else if (!isFullscreen && el.requestFullscreen) {
        await el.requestFullscreen();
      } else {
        setIsFullscreen((v) => !v);
      }
    } catch {
      setIsFullscreen((v) => !v);
    }
  };

  const handleUseDeviceGps = () => {
    if (!navigator.geolocation) {
      setGpsStatus("Geolocation unavailable in this browser.");
      return;
    }
    setGpsStatus("Locating...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = {
          lat: Number(pos.coords.latitude.toFixed(6)),
          lng: Number(pos.coords.longitude.toFixed(6)),
        };
        onPickLocation?.(coords);
        setGpsStatus(`GPS set: ${coords.lat}, ${coords.lng}`);
      },
      () => setGpsStatus("Location permission denied — click the map instead."),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  };

  const ssOptions = filterOptions?.substations || [];
  const fdOptions = (filterOptions?.feeders || []).filter(
    (f) => !filters?.substation_id || f.substation_id === filters.substation_id
  );
  const dtOptions = (filterOptions?.transformers || []).filter(
    (t) =>
      (!filters?.substation_id || t.substation_id === filters.substation_id) &&
      (!filters?.feeder_id || t.feeder_id === filters.feeder_id)
  );

  return (
    <section
      ref={panelRef}
      className={`panel vp-map-panel${isFullscreen ? " vp-map-fullscreen" : ""}`}
      aria-label={title}
    >
      <div className="panel-header">
        <div className="panel-title-wrap">
          <div className="panel-icon"><MapPinIcon /></div>
          <div>
            <h2>{title}</h2>
            <p>{subtitle}</p>
          </div>
        </div>
        <div className="filters-bar">
          <span className="count-pill" style={{ background: "#f1f5f9", color: "#334155" }}>
            {activeLayerInfo}
          </span>
          {pickable && consumerPin && validCoord(consumerPin.latitude, consumerPin.longitude) && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                onPickLocation?.({
                  lat: Number(consumerPin.latitude.toFixed(6)),
                  lng: Number(consumerPin.longitude.toFixed(6)),
                });
                setGpsStatus("Reset to your meter location.");
              }}
            >
              My Meter Pin
            </button>
          )}
          {pickable && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleUseDeviceGps}>
              Use Device GPS
            </button>
          )}
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleFitAll}>
            Fit Bounds
          </button>
          <button type="button" className="btn btn-primary btn-sm" onClick={handleToggleFullscreen}>
            {isFullscreen ? "Exit Fullscreen" : "Fullscreen"}
          </button>
        </div>
      </div>

      {/* Hierarchy Filters (Admin & Employee) */}
      {filterOptions && onFilterChange && (
        <div className="vp-map-filters">
          <select
            className="control"
            aria-label="Filter by substation"
            value={filters?.substation_id || ""}
            onChange={(e) => onFilterChange({ substation_id: e.target.value, feeder_id: "", transformer_id: "" })}
          >
            <option value="">All Substations ({ssOptions.length})</option>
            {ssOptions.map((s) => (
              <option key={s.id} value={s.id}>{s.id} — {s.name}</option>
            ))}
          </select>

          <select
            className="control"
            aria-label="Filter by feeder"
            value={filters?.feeder_id || ""}
            onChange={(e) => onFilterChange({ ...filters, feeder_id: e.target.value, transformer_id: "" })}
          >
            <option value="">All Feeders ({fdOptions.length})</option>
            {fdOptions.map((f) => (
              <option key={f.id} value={f.id}>{f.id} — {f.name}</option>
            ))}
          </select>

          <select
            className="control"
            aria-label="Filter by transformer"
            value={filters?.transformer_id || ""}
            onChange={(e) => onFilterChange({ ...filters, transformer_id: e.target.value })}
          >
            <option value="">All Transformers ({dtOptions.length})</option>
            {dtOptions.map((t) => (
              <option key={t.id} value={t.id}>
                {t.id} ({t.risk_band || "LOW"})
              </option>
            ))}
          </select>

          {(filters?.substation_id || filters?.feeder_id || filters?.transformer_id) && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onFilterChange({ substation_id: "", feeder_id: "", transformer_id: "" })}
            >
              Reset Filters
            </button>
          )}
        </div>
      )}

      <div className="map-wrapper">
        <div
          ref={containerRef}
          className="leaflet-map-box"
          style={{ height: isFullscreen ? "calc(100vh - 185px)" : height }}
        />
      </div>

      <div className="vp-map-footer">
        <div className="map-legend">
          {substations.length > 0 && (
            <span className="legend-item">
              <span className="vp-legend-ss">SS</span> Substations ({substations.length})
            </span>
          )}
          {feeders.length > 0 && (
            <span className="legend-item">Feeders: <strong>{feeders.length}</strong></span>
          )}
          {transformers.length > 0 && (
            <>
              <span className="legend-item"><span className="legend-dot" style={{ background: RISK_COLORS.HIGH }} /> DT High</span>
              <span className="legend-item"><span className="legend-dot" style={{ background: RISK_COLORS.MEDIUM }} /> DT Med</span>
              <span className="legend-item"><span className="legend-dot" style={{ background: RISK_COLORS.LOW }} /> DT Low ({transformers.length})</span>
            </>
          )}
          {outages.length > 0 && (
            <span className="legend-item"><span className="vp-legend-outage">!</span> Active Outages ({outages.length})</span>
          )}
          {consumers.length > 0 && (
            <span className="legend-item"><span className="legend-dot" style={{ background: "#0891b2" }} /> Meters ({consumers.length})</span>
          )}
          {complaints.length > 0 && (
            <span className="legend-item"><span className="legend-dot" style={{ background: COMPLAINT_COLORS.OPEN }} /> Complaints ({complaints.length})</span>
          )}
        </div>
        <div className="vp-map-disclaimer">
          {pickable && pickedLocation
            ? `Fault pin: ${pickedLocation.lat.toFixed(5)}, ${pickedLocation.lng.toFixed(5)}${gpsStatus ? ` · ${gpsStatus}` : ""}`
            : topologyDisclaimer}
        </div>
      </div>
    </section>
  );
}
