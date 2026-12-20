import { LocateFixed, MapPin, Navigation, Pause, Play, RotateCcw } from "lucide-react";
import maplibregl from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { useI18n, type LangCode } from "../lib/i18n";
import {
  VEHICLE_LABELS,
  buildTrailCoordinates,
  compileRouteTrack,
  createVehicle3DLayer,
  sampleRouteTrack,
  type Vehicle3DLayerController,
  type VehicleKind,
} from "../lib/vehicle3d";
import type { RouteHop, RouteOption, StopNode } from "../types/api";

function haversineKm(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const R = 6371;
  const dLat = ((bLat - aLat) * Math.PI) / 180;
  const dLon = ((bLon - aLon) * Math.PI) / 180;
  const s1 = Math.sin(dLat / 2);
  const s2 = Math.sin(dLon / 2);
  const a =
    s1 * s1 +
    Math.cos((aLat * Math.PI) / 180) * Math.cos((bLat * Math.PI) / 180) * s2 * s2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function closestPointOnSegment(
  pLat: number,
  pLon: number,
  aLat: number,
  aLon: number,
  bLat: number,
  bLon: number,
): { lat: number; lon: number; t: number; distKm: number } {
  const dLat = bLat - aLat;
  const dLon = bLon - aLon;
  const denom = dLat * dLat + dLon * dLon;
  const t =
    denom > 1e-12
      ? Math.max(0, Math.min(1, ((pLat - aLat) * dLat + (pLon - aLon) * dLon) / denom))
      : 0;
  const cLat = aLat + t * dLat;
  const cLon = aLon + t * dLon;
  return { lat: cLat, lon: cLon, t, distKm: haversineKm(pLat, pLon, cLat, cLon) };
}

interface MapCanvasProps {
  stops: StopNode[];
  routes: RouteOption[];
  selectedRouteId: string;
  focusedHopStep: number | null;
  navigating: boolean;
  userLocation?: { lat: number; lon: number } | null;
  pinMode?: "from" | "to" | null;
  onSetPinMode?: (mode: "from" | "to" | null) => void;
  onMapPickPin?: (lat: number, lon: number) => void;
  onToggleNavigate: () => void;
  onSelectHop: (step: number | null) => void;
}

function hopLineColor(hop: RouteHop): string {
  if (hop.mode === "walk") return "#475569";
  if (hop.mode === "airplane") return "#0284c7";
  if (hop.mode === "train") return "#2563eb";
  if (hop.mode === "metro" || hop.mode === "mmts") return "#0d9488";
  if (hop.mode === "ship") return "#0891b2";
  if (hop.traffic_status === "heavy") return "#dc2626";
  if (hop.traffic_status === "moderate") return "#d97706";
  return "#16a34a";
}

function shortStopName(name: string): string {
  return name.split(" (")[0].split(" X ")[0].split(" Bus")[0];
}

function stopLetter(index: number): string {
  let n = index;
  let out = "";
  while (n >= 0) {
    out = String.fromCharCode((n % 26) + 65) + out;
    n = Math.floor(n / 26) - 1;
  }
  return out;
}

function createPinElement(
  letter: string,
  label: string,
  kind: "start" | "mid" | "end",
  showLabel: boolean,
) {
  const wrap = document.createElement("button");
  wrap.type = "button";
  wrap.setAttribute("aria-label", `Stop ${letter}: ${label}`);
  wrap.className =
    "flex flex-col items-center cursor-pointer select-none border-0 bg-transparent p-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-green-600 rounded";

  if (showLabel) {
    const pill = document.createElement("div");
    pill.textContent = label;
    pill.style.marginBottom = "4px";
    pill.style.padding = "3px 8px";
    pill.style.borderRadius = "8px";
    pill.style.backgroundColor = "#ffffff";
    pill.style.color = "#0f172a";
    pill.style.fontSize = "11px";
    pill.style.fontWeight = "600";
    pill.style.boxShadow = "0 2px 8px rgba(15, 23, 42, 0.14)";
    pill.style.border = "1px solid #e2e8f0";
    pill.style.whiteSpace = "nowrap";
    wrap.appendChild(pill);
  }

  const circle = document.createElement("div");
  circle.textContent = letter;
  circle.style.width = kind === "mid" ? "22px" : "26px";
  circle.style.height = kind === "mid" ? "22px" : "26px";
  circle.style.borderRadius = "9999px";
  circle.style.display = "flex";
  circle.style.alignItems = "center";
  circle.style.justifyContent = "center";
  circle.style.fontWeight = "700";
  circle.style.fontSize = kind === "mid" ? "10px" : "11px";
  circle.style.boxShadow = "0 2px 6px rgba(15, 23, 42, 0.28)";

  if (kind === "start") {
    circle.style.backgroundColor = "#16a34a";
    circle.style.color = "#ffffff";
    circle.style.border = "2.5px solid #ffffff";
  } else if (kind === "end") {
    circle.style.backgroundColor = "#dc2626";
    circle.style.color = "#ffffff";
    circle.style.border = "2.5px solid #ffffff";
  } else {
    circle.style.backgroundColor = "#ffffff";
    circle.style.color = "#0f172a";
    circle.style.border = "2px solid #16a34a";
  }

  wrap.appendChild(circle);
  return wrap;
}

function createVehicleMarkerElement() {
  const el = document.createElement("div");
  el.style.width = "18px";
  el.style.height = "18px";
  el.style.borderRadius = "9999px";
  el.style.backgroundColor = "#16a34a";
  el.style.border = "3px solid #ffffff";
  el.style.boxShadow = "0 0 0 5px rgba(22, 163, 74, 0.25), 0 2px 8px rgba(0, 0, 0, 0.3)";
  return el;
}

function createUserGpsDotElement() {
  const el = document.createElement("div");
  el.setAttribute("aria-label", "Your current GPS location");
  el.style.width = "14px";
  el.style.height = "14px";
  el.style.borderRadius = "9999px";
  el.style.backgroundColor = "#2563eb";
  el.style.border = "2.5px solid #ffffff";
  el.style.boxShadow = "0 0 0 5px rgba(37, 99, 235, 0.24), 0 1px 4px rgba(0, 0, 0, 0.28)";
  return el;
}

const DEFAULT_VECTOR_STYLE = "https://tiles.openfreemap.org/styles/bright";

function applyMapLanguage(map: maplibregl.Map, _lang: LangCode) {
  // OpenFreeMap glyph fonts cover Latin script reliably; keep map labels strictly in English/Latin
  // to avoid blank/missing Indic glyphs while UI chrome translates across all 8 languages.
  const layers = map.getStyle()?.layers ?? [];
  const expr = [
    "coalesce",
    ["get", "name:en"],
    ["get", "name_en"],
    ["get", "name:latin"],
    ["get", "name"],
  ];
  for (const layer of layers) {
    if (layer.type !== "symbol") continue;
    const layout = (layer as { layout?: Record<string, unknown> }).layout;
    const tf = layout?.["text-field"];
    if (!tf) continue;
    const raw = JSON.stringify(tf);
    if (!raw.includes("name")) continue;
    if (raw.includes('"ref"') || raw.includes("housenumber")) continue;
    try {
      map.setLayoutProperty(layer.id, "text-field", expr);
    } catch {
      // Ignore layers that reject expression override
    }
  }
}

export function MapCanvas({
  stops,
  routes,
  selectedRouteId,
  focusedHopStep,
  navigating,
  userLocation = null,
  pinMode = null,
  onSetPinMode,
  onMapPickPin,
  onToggleNavigate,
  onSelectHop,
}: MapCanvasProps) {
  const { lang, t } = useI18n();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const vehicleMarkerRef = useRef<maplibregl.Marker | null>(null);
  const userGpsMarkerRef = useRef<maplibregl.Marker | null>(null);
  const vehicle3DRef = useRef<Vehicle3DLayerController | null>(null);
  const navProgressRef = useRef(0);
  const lastUiSyncRef = useRef(0);
  const lastTrailSyncRef = useRef(0);
  const followCameraRef = useRef(true);
  const followCenterRef = useRef<{ lat: number; lon: number } | null>(null);
  const cameraPauseUntilRef = useRef(0);
  const isPointerDownRef = useRef(false);
  const [followCamera, setFollowCamera] = useState(true);
  const [navProgress, setNavProgress] = useState(0);
  const [activeVehicleKind, setActiveVehicleKind] = useState<VehicleKind>("bus");
  const [activeNavHopState, setActiveNavHopState] = useState<RouteHop | null>(null);
  const [liveGps, setLiveGps] = useState<{ lat: number; lon: number } | null>(null);

  const activeRoute = useMemo(
    () => routes.find((r) => r.id === selectedRouteId) ?? routes[0],
    [routes, selectedRouteId],
  );

  const compiledTrack = useMemo(() => {
    if (!activeRoute) return null;
    return compileRouteTrack(activeRoute.hops, activeRoute.polyline, activeRoute.primary_mode);
  }, [activeRoute]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const displayGps = liveGps ?? userLocation;
    if (!displayGps) {
      userGpsMarkerRef.current?.remove();
      userGpsMarkerRef.current = null;
      return;
    }
    if (!userGpsMarkerRef.current) {
      userGpsMarkerRef.current = new maplibregl.Marker({ element: createUserGpsDotElement() })
        .setLngLat([displayGps.lon, displayGps.lat])
        .addTo(map);
    } else {
      userGpsMarkerRef.current.setLngLat([displayGps.lon, displayGps.lat]);
    }
    if (!activeRoute && userLocation && !liveGps) {
      map.flyTo({ center: [userLocation.lon, userLocation.lat], zoom: 13.5, duration: 600 });
    }
  }, [liveGps, userLocation, activeRoute]);

  useEffect(() => {
    navProgressRef.current = 0;
    followCenterRef.current = null;
    followCameraRef.current = true;
    setFollowCamera(true);
    setNavProgress(0);
    setActiveNavHopState(null);
  }, [selectedRouteId]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (map.isStyleLoaded()) {
      applyMapLanguage(map, lang);
    } else {
      const handler = () => applyMapLanguage(map, lang);
      map.once("load", handler);
      return () => {
        map.off("load", handler);
      };
    }
  }, [lang]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getCanvas().style.cursor = pinMode ? "crosshair" : "";
    if (!pinMode || !onMapPickPin) return;
    const handleClick = (e: maplibregl.MapMouseEvent) => {
      onMapPickPin(e.lngLat.lat, e.lngLat.lng);
    };
    map.on("click", handleClick);
    return () => {
      map.off("click", handleClick);
      map.getCanvas().style.cursor = "";
    };
  }, [pinMode, onMapPickPin]);

  useEffect(() => {
    if (!navigating || !compiledTrack || compiledTrack.totalDist <= 0) {
      setLiveGps(null);
      return;
    }
    let watchId: number | null = null;
    if (navigator.geolocation) {
      watchId = navigator.geolocation.watchPosition(
        (pos) => {
          setLiveGps({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        },
        () => {
          // Device GPS is optional; 3D animation always follows the exact route path.
        },
        { enableHighAccuracy: true, maximumAge: 3000 },
      );
    }
    return () => {
      if (watchId !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchId);
      }
    };
  }, [navigating, compiledTrack]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const customRaster = import.meta.env.VITE_MAP_TILE_URL?.trim();
    const mapStyle: string | maplibregl.StyleSpecification = customRaster
      ? {
          version: 8,
          sources: {
            custom: {
              type: "raster",
              tiles: [customRaster],
              tileSize: 256,
              attribution: "© OpenStreetMap",
            },
          },
          layers: [{ id: "custom-tiles", type: "raster", source: "custom" }],
        }
      : DEFAULT_VECTOR_STYLE;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: mapStyle,
      center: [78.9629, 20.5937],
      zoom: 4.5,
      attributionControl: false,
    });

    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    if (window.innerWidth < 640) {
      map
        .getContainer()
        .querySelector(".maplibregl-ctrl-attrib")
        ?.classList.remove("maplibregl-compact-show");
    }
    // Make mouse wheel & trackpad zooming snappy and effortless (default 1/450 feels sluggish)
    map.scrollZoom.setWheelZoomRate(1 / 220);
    map.scrollZoom.setZoomRate(1 / 75);
    mapRef.current = map;

    const add3DLayer = () => {
      if (!vehicle3DRef.current && !map.getLayer("fastroute-3d-vehicle")) {
        try {
          const ctrl = createVehicle3DLayer("fastroute-3d-vehicle");
          map.addLayer(ctrl.layer);
          vehicle3DRef.current = ctrl;
        } catch {
          // Fallback to 2D DOM marker if WebGL custom layer fails.
          vehicle3DRef.current = null;
        }
      }
    };
    const onStyleReady = () => {
      applyMapLanguage(map, lang);
      add3DLayer();
      if (window.innerWidth < 640) {
        map
          .getContainer()
          .querySelector(".maplibregl-ctrl-attrib")
          ?.classList.remove("maplibregl-compact-show");
      }
    };
    if (map.isStyleLoaded()) {
      onStyleReady();
    } else {
      map.once("load", onStyleReady);
    }

    const onUserDrag = () => {
      followCameraRef.current = false;
      setFollowCamera(false);
    };
    const onUserWheel = () => {
      // Pause auto-follow briefly so scroll-zoom toward cursor completes with zero interference
      cameraPauseUntilRef.current = performance.now() + 900;
    };
    const onPointerDown = () => {
      isPointerDownRef.current = true;
    };
    const onPointerUp = () => {
      isPointerDownRef.current = false;
    };
    const containerEl = containerRef.current;
    map.on("dragstart", onUserDrag);
    map.on("rotatestart", onUserDrag);
    containerEl.addEventListener("wheel", onUserWheel, { passive: true, capture: true });
    containerEl.addEventListener("pointerdown", onPointerDown, { passive: true });
    window.addEventListener("pointerup", onPointerUp, { passive: true });

    const resizeObserver = new ResizeObserver(() => map.resize());
    resizeObserver.observe(containerEl);

    return () => {
      map.off("dragstart", onUserDrag);
      map.off("rotatestart", onUserDrag);
      containerEl.removeEventListener("wheel", onUserWheel, { capture: true });
      containerEl.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointerup", onPointerUp);
      map.off("load", onStyleReady);
      resizeObserver.disconnect();
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      vehicleMarkerRef.current?.remove();
      vehicleMarkerRef.current = null;
      userGpsMarkerRef.current?.remove();
      userGpsMarkerRef.current = null;
      vehicle3DRef.current?.dispose();
      vehicle3DRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !activeRoute || stops.length === 0) return;

    const drawOverlay = () => {
      const altFeatures = routes
        .filter((r) => r.id !== activeRoute.id)
        .map((r) => ({
          type: "Feature" as const,
          properties: { id: r.id },
          geometry: {
            type: "LineString" as const,
            coordinates: r.polyline.map(([lat, lon]) => [lon, lat]),
          },
        }));

      const altData = { type: "FeatureCollection" as const, features: altFeatures };
      const altSource = map.getSource("fastroute-alt-lines") as
        | maplibregl.GeoJSONSource
        | undefined;
      if (altSource) {
        altSource.setData(altData);
      } else {
        map.addSource("fastroute-alt-lines", { type: "geojson", data: altData });
        map.addLayer({
          id: "fastroute-alt-layer",
          type: "line",
          source: "fastroute-alt-lines",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": "#94a3b8",
            "line-width": 3.5,
            "line-opacity": 0.45,
          },
        });
      }

      const hopFeatures = activeRoute.hops.flatMap((hop) => {
        const fromStop = stops.find((s) => s.id === hop.from_id);
        const toStop = stops.find((s) => s.id === hop.to_id);
        const pts: [number, number][] =
          hop.geometry.length >= 2
            ? hop.geometry
            : fromStop && toStop
              ? [
                  [fromStop.lat, fromStop.lon],
                  [toStop.lat, toStop.lon],
                ]
              : [];
        if (pts.length < 2) return [];

        const isDimmed = focusedHopStep !== null && focusedHopStep !== hop.step_number;
        return [
          {
            type: "Feature" as const,
            properties: {
              color: hopLineColor(hop),
              width: focusedHopStep === hop.step_number ? 7 : 5,
              opacity: isDimmed ? 0.35 : 0.95,
            },
            geometry: {
              type: "LineString" as const,
              coordinates: pts.map(([lat, lon]) => [lon, lat]),
            },
          },
        ];
      });

      const activeData = { type: "FeatureCollection" as const, features: hopFeatures };
      const activeSource = map.getSource("fastroute-active-hops") as
        | maplibregl.GeoJSONSource
        | undefined;
      if (activeSource) {
        activeSource.setData(activeData);
      } else {
        map.addSource("fastroute-active-hops", { type: "geojson", data: activeData });
        map.addLayer({
          id: "fastroute-active-layer",
          type: "line",
          source: "fastroute-active-hops",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": ["get", "color"],
            "line-width": ["get", "width"],
            "line-opacity": ["get", "opacity"],
          },
        });
      }

      // MapAnim-style glowing progress trail drawn right behind the 3D vehicle
      const emptyTrail = {
        type: "FeatureCollection" as const,
        features: [] as {
          type: "Feature";
          properties: Record<string, never>;
          geometry: { type: "LineString"; coordinates: [number, number][] };
        }[],
      };
      if (!map.getSource("fastroute-progress-trail")) {
        map.addSource("fastroute-progress-trail", { type: "geojson", data: emptyTrail });
        map.addLayer({
          id: "fastroute-trail-casing",
          type: "line",
          source: "fastroute-progress-trail",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": "#ffffff",
            "line-width": 10,
            "line-opacity": 0.9,
          },
        });
        map.addLayer({
          id: "fastroute-trail-line",
          type: "line",
          source: "fastroute-progress-trail",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": "#16a34a",
            "line-width": 6,
            "line-opacity": 1,
          },
        });
      }

      // Ensure 3D vehicle layer always renders on top of route lines and trail casing
      if (map.getLayer("fastroute-3d-vehicle")) {
        map.moveLayer("fastroute-3d-vehicle");
      }

      markersRef.current.forEach((m) => m.remove());
      const stopMap = new Map(stops.map((s) => [s.id, s]));
      const nextMarkers: maplibregl.Marker[] = [];

      activeRoute.stops.forEach((stopId, idx) => {
        const stop = stopMap.get(stopId);
        if (!stop) return;
        const letter = stopLetter(idx);
        const kind =
          idx === 0 ? "start" : idx === activeRoute.stops.length - 1 ? "end" : "mid";
        const label = shortStopName(stop.name);
        const pinEl = createPinElement(letter, label, kind, kind !== "mid" || focusedHopStep !== null);
        pinEl.addEventListener("click", () => {
          if (pinMode) return;
          if (idx < activeRoute.hops.length) {
            onSelectHop(activeRoute.hops[idx].step_number);
          }
        });

        const lastArrive = activeRoute.hops[activeRoute.hops.length - 1]?.arrive_time;
        const hopInfo =
          idx < activeRoute.hops.length
            ? `${activeRoute.hops[idx].bus_or_service} · ${activeRoute.hops[idx].depart_time}`
            : lastArrive
              ? `Arrive ${lastArrive}`
              : "Destination";

        const popupNode = document.createElement("div");
        popupNode.style.color = "#0f172a";
        popupNode.style.fontSize = "12px";
        const titleEl = document.createElement("strong");
        titleEl.textContent = `${letter} · ${stop.name}`;
        const brEl = document.createElement("br");
        const infoEl = document.createElement("span");
        infoEl.style.color = "#15803d";
        infoEl.textContent = hopInfo;
        popupNode.append(titleEl, brEl, infoEl);

        const marker = new maplibregl.Marker({ element: pinEl, anchor: "bottom" })
          .setLngLat([stop.lon, stop.lat])
          .setPopup(new maplibregl.Popup({ offset: 22 }).setDOMContent(popupNode))
          .addTo(map);
        nextMarkers.push(marker);
      });
      markersRef.current = nextMarkers;

      const targetHop =
        focusedHopStep !== null
          ? activeRoute.hops.find((h) => h.step_number === focusedHopStep)
          : null;
      const ptsToFit =
        targetHop && targetHop.geometry.length >= 2
          ? targetHop.geometry
          : activeRoute.polyline;

      if (ptsToFit.length >= 2) {
        const isNarrow = window.innerWidth < 640;
        const bounds = new maplibregl.LngLatBounds();
        ptsToFit.forEach(([lat, lon]) => bounds.extend([lon, lat]));
        map.fitBounds(bounds, {
          padding: isNarrow
            ? { top: 56, bottom: 36, left: 28, right: 28 }
            : { top: 64, bottom: 48, left: 40, right: 40 },
          maxZoom: targetHop ? 13.5 : 12.2,
          duration: 450,
        });
      }
    };

    if (map.isStyleLoaded()) {
      drawOverlay();
    } else {
      map.once("load", drawOverlay);
    }
    return () => {
      map.off("load", drawOverlay);
    };
  }, [stops, routes, activeRoute, focusedHopStep, onSelectHop, pinMode]);

  // Track live GPS distance/off-route telemetry as a non-intrusive HUD readout
  // (never overrides the 3D animated vehicle's exact position on the route).
  const gpsTracking = useMemo(() => {
    if (!activeRoute || activeRoute.polyline.length < 2 || !liveGps) return null;
    const pts = activeRoute.polyline;
    let totalPolyKm = 0;
    const segStarts: number[] = [0];
    for (let i = 1; i < pts.length; i += 1) {
      totalPolyKm += haversineKm(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]);
      segStarts.push(totalPolyKm);
    }
    let bestDistKm = Infinity;
    let bestCumKm = 0;
    for (let i = 1; i < pts.length; i += 1) {
      const segLen = segStarts[i] - segStarts[i - 1];
      const proj = closestPointOnSegment(
        liveGps.lat,
        liveGps.lon,
        pts[i - 1][0],
        pts[i - 1][1],
        pts[i][0],
        pts[i][1],
      );
      if (proj.distKm < bestDistKm) {
        bestDistKm = proj.distKm;
        bestCumKm = segStarts[i - 1] + proj.t * segLen;
      }
    }
    const progress = totalPolyKm > 0.05 ? Math.max(0, Math.min(1, bestCumKm / totalPolyKm)) : 0;
    const totalHopKm = activeRoute.hops.reduce((acc, h) => acc + h.distance_km, 0);
    const doneHopKm = progress * totalHopKm;
    let accKm = 0;
    let distToHopEndKm = 0;
    for (const h of activeRoute.hops) {
      accKm += h.distance_km;
      if (doneHopKm <= accKm || h === activeRoute.hops[activeRoute.hops.length - 1]) {
        const endPt =
          h.geometry.length > 0
            ? h.geometry[h.geometry.length - 1]
            : (() => {
                const st = stops.find((s) => s.id === h.to_id);
                return st ? ([st.lat, st.lon] as [number, number]) : null;
              })();
        distToHopEndKm = endPt
          ? haversineKm(liveGps.lat, liveGps.lon, endPt[0], endPt[1])
          : Math.max(0, accKm - doneHopKm);
        break;
      }
    }
    return {
      progress,
      offRouteMeters: Math.round(bestDistKm * 1000),
      isOffRoute: bestDistKm > 0.25,
      distToHopEndKm: Math.round(distToHopEndKm * 10) / 10,
    };
  }, [activeRoute, liveGps, stops]);

  // Smooth 60fps MapAnim-style Three.js route animation (EXACTLY locked to route polyline)
  useEffect(() => {
    const map = mapRef.current;
    const clearTrail = () => {
      const trailSrc = map?.getSource("fastroute-progress-trail") as
        | maplibregl.GeoJSONSource
        | undefined;
      if (trailSrc) {
        trailSrc.setData({ type: "FeatureCollection", features: [] });
      }
      if (map?.getLayer("fastroute-active-layer")) {
        map.setPaintProperty("fastroute-active-layer", "line-opacity", ["get", "opacity"]);
      }
    };

    if (!map || !compiledTrack || compiledTrack.totalDist <= 0 || !navigating) {
      vehicle3DRef.current?.setState({
        visible: false,
        lat: 0,
        lon: 0,
        bearingRad: 0,
        kind: "bus",
        hopProgress: 0,
        reducedMotion: false,
      });
      vehicleMarkerRef.current?.remove();
      vehicleMarkerRef.current = null;
      followCenterRef.current = null;
      clearTrail();
      if (map && !navigating && map.getPitch() > 1) {
        map.easeTo({ pitch: 0, duration: 500 });
      }
      if (map) {
        map.triggerRepaint();
      }
      return;
    }

    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Reset cinematic camera follow when starting Navigate
    followCameraRef.current = !reducedMotion;
    setFollowCamera(!reducedMotion);
    if (map.getLayer("fastroute-3d-vehicle")) {
      map.moveLayer("fastroute-3d-vehicle");
    }
    // Dim un-traveled route path slightly so the live drawn trail pops like MapAnim
    if (map.getLayer("fastroute-active-layer")) {
      map.setPaintProperty("fastroute-active-layer", "line-opacity", 0.38);
    }

    // Gentle 3D perspective tilt when navigation starts so 3D vehicles stand out crisply
    // Defer follow-panning until the pitch ease completes so nothing cancels it.
    if (!reducedMotion && map.getPitch() < 34) {
      cameraPauseUntilRef.current = performance.now() + 750;
      map.easeTo({ pitch: 48, duration: 700 });
    }

    // Complete route traversal smoothly in ~20s (slower under reduced motion)
    const cycleMs = reducedMotion ? 48000 : 20000;
    let rafId = 0;
    let prevMs = performance.now();
    let prevHopIdx = -1;

    const step = (now: number) => {
      const dt = Math.min(50, Math.max(0, now - prevMs));
      prevMs = now;

      const next = navProgressRef.current + dt / cycleMs;
      navProgressRef.current = next >= 1 ? 0 : next;

      const sample = sampleRouteTrack(compiledTrack, navProgressRef.current);
      if (sample) {
        // NEVER override with live GPS — the animated vehicle stays pixel-locked to the route!
        if (vehicle3DRef.current) {
          vehicle3DRef.current.setState({
            visible: true,
            lat: sample.lat,
            lon: sample.lon,
            bearingRad: sample.bearingRad,
            kind: sample.kind,
            hopProgress: sample.hopProgress,
            reducedMotion,
          });
          vehicleMarkerRef.current?.remove();
          vehicleMarkerRef.current = null;
          map.triggerRepaint();
        } else {
          if (!vehicleMarkerRef.current) {
            vehicleMarkerRef.current = new maplibregl.Marker({
              element: createVehicleMarkerElement(),
            })
              .setLngLat([sample.lon, sample.lat])
              .addTo(map);
          } else {
            vehicleMarkerRef.current.setLngLat([sample.lon, sample.lat]);
          }
        }

        // Smoothly grow the glowing MapAnim trail line right behind the vehicle (~30 Hz)
        if (now - lastTrailSyncRef.current > 32) {
          lastTrailSyncRef.current = now;
          const trailSrc = map.getSource("fastroute-progress-trail") as
            | maplibregl.GeoJSONSource
            | undefined;
          if (trailSrc) {
            trailSrc.setData({
              type: "FeatureCollection",
              features: [
                {
                  type: "Feature",
                  properties: {},
                  geometry: {
                    type: "LineString",
                    coordinates: buildTrailCoordinates(compiledTrack, sample),
                  },
                },
              ],
            });
          }
        }

        // Gentle camera follow ONLY when user is not scrolling, dragging, clicking, or easing.
        // Calling jumpTo every frame cancels MapLibre scrollZoom inertia and breaks hover!
        const cameraFree =
          followCameraRef.current &&
          !isPointerDownRef.current &&
          now >= cameraPauseUntilRef.current &&
          !map.isMoving() &&
          !map.isZooming() &&
          !map.isRotating() &&
          !map.isEasing();

        if (cameraFree) {
          const curCenter = map.getCenter();
          const projVeh = map.project([sample.lon, sample.lat]);
          const canvas = map.getCanvas();
          const rectW = canvas.clientWidth || 1;
          const rectH = canvas.clientHeight || 1;
          const dxPx = Math.abs(projVeh.x - rectW * 0.5);
          const dyPx = Math.abs(projVeh.y - rectH * 0.5);

          // Only re-center softly when the vehicle moves past a comfortable inner deadzone
          // (keeps hover, clicks, and wheel-zoom completely fluid and glitch-free!)
          if (dxPx > rectW * 0.16 || dyPx > rectH * 0.16) {
            if (!followCenterRef.current) {
              followCenterRef.current = { lat: curCenter.lat, lon: curCenter.lng };
            }
            const camAlpha = Math.min(1, (dt / 1000) * 3.0);
            followCenterRef.current.lat +=
              (sample.lat - followCenterRef.current.lat) * camAlpha;
            followCenterRef.current.lon +=
              (sample.lon - followCenterRef.current.lon) * camAlpha;
            map.setCenter([followCenterRef.current.lon, followCenterRef.current.lat]);
          } else {
            followCenterRef.current = { lat: curCenter.lat, lon: curCenter.lng };
          }
        }

        // Throttled UI pill sync (~5 Hz or instantly on hop change)
        if (sample.hopIndex !== prevHopIdx || now - lastUiSyncRef.current > 200) {
          prevHopIdx = sample.hopIndex;
          lastUiSyncRef.current = now;
          setNavProgress(navProgressRef.current);
          setActiveVehicleKind(sample.kind);
          setActiveNavHopState(sample.hop);
        }
      }

      rafId = window.requestAnimationFrame(step);
    };

    rafId = window.requestAnimationFrame(step);
    return () => {
      window.cancelAnimationFrame(rafId);
    };
  }, [navigating, compiledTrack]);

  const activeNavHop = useMemo(() => {
    if (activeNavHopState) return activeNavHopState;
    if (!activeRoute || activeRoute.hops.length === 0) return null;
    return activeRoute.hops[0];
  }, [activeNavHopState, activeRoute]);

  return (
    <div className="relative h-full w-full overflow-hidden bg-slate-100">
      <div
        ref={containerRef}
        role="region"
        aria-label="Route map"
        className="h-full w-full"
      />

      {/* Minimal Floating Top Bar (Pin From/To always available; Route summary & Navigate when active) */}
      {(activeRoute || onSetPinMode) && (
        <div className="absolute top-2 left-2 right-2 z-10 flex flex-wrap items-center justify-between gap-1.5 pointer-events-none sm:top-3 sm:left-3 sm:right-3 sm:gap-2">
          <div className="pointer-events-auto flex max-w-full items-center gap-1.5 rounded-full border border-slate-200 bg-white/95 px-2.5 py-1 text-[10px] font-medium text-slate-800 shadow-sm sm:gap-2 sm:bg-white sm:px-3 sm:py-1.5 sm:text-xs">
            <Navigation className="h-3 w-3 shrink-0 text-green-600 sm:h-3.5 sm:w-3.5" />
            {pinMode ? (
              <span className="text-green-700 font-semibold">{t.tapMapToDrop}</span>
            ) : navigating && activeNavHop ? (
              <span className="truncate">
                <span className="mr-1 inline-flex items-center rounded-full bg-green-100 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-green-800 transition-colors duration-300 sm:mr-1.5 sm:px-2 sm:text-[10px]">
                  {VEHICLE_LABELS[activeVehicleKind]}
                </span>
                <strong>
                  {activeNavHop.from_code} → {activeNavHop.to_code}
                </strong>{" "}
                · {activeNavHop.instructions?.[0] ?? shortStopName(activeNavHop.to_name)} (
                {Math.round(navProgress * 100)}%
                {gpsTracking
                  ? gpsTracking.isOffRoute
                    ? ` · GPS ${gpsTracking.offRouteMeters}m off route`
                    : ` · ${gpsTracking.distToHopEndKm} km left`
                  : ""}
                )
              </span>
            ) : activeRoute ? (
              <span className="truncate">
                {activeRoute.stops.map((_, i) => stopLetter(i)).join(" → ")}
                {focusedHopStep
                  ? ` · Hop ${stopLetter(focusedHopStep - 1)}→${stopLetter(focusedHopStep)}`
                  : ""}
              </span>
            ) : (
              <span className="text-slate-600">{t.selectOrPin}</span>
            )}
          </div>

          <div className="pointer-events-auto flex items-center gap-1 sm:gap-1.5">
            {onSetPinMode && (
              <>
                <button
                  type="button"
                  aria-pressed={pinMode === "from"}
                  onClick={() => onSetPinMode(pinMode === "from" ? null : "from")}
                  className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-1 text-[10px] font-medium shadow-sm transition sm:px-2.5 sm:py-1.5 sm:text-[11px] ${
                    pinMode === "from"
                      ? "border-green-600 bg-green-600 text-white"
                      : "border-slate-200 bg-white/95 text-slate-700 hover:bg-slate-50 sm:bg-white"
                  }`}
                >
                  <MapPin className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> {t.pinFrom}
                </button>
                <button
                  type="button"
                  aria-pressed={pinMode === "to"}
                  onClick={() => onSetPinMode(pinMode === "to" ? null : "to")}
                  className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-1 text-[10px] font-medium shadow-sm transition sm:px-2.5 sm:py-1.5 sm:text-[11px] ${
                    pinMode === "to"
                      ? "border-red-600 bg-red-600 text-white"
                      : "border-slate-200 bg-white/95 text-slate-700 hover:bg-slate-50 sm:bg-white"
                  }`}
                >
                  <MapPin className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> {t.pinTo}
                </button>
              </>
            )}
            {focusedHopStep !== null && (
              <button
                type="button"
                onClick={() => onSelectHop(null)}
                className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-slate-200 bg-white/95 px-2 py-1 text-[10px] font-medium text-slate-700 shadow-sm hover:bg-slate-50 sm:bg-white sm:px-3 sm:py-1.5 sm:text-xs"
              >
                <RotateCcw className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> {t.resetView}
              </button>
            )}
            {navigating && !followCamera && (
              <button
                type="button"
                onClick={() => {
                  followCameraRef.current = true;
                  followCenterRef.current = null;
                  setFollowCamera(true);
                }}
                className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-green-600 bg-white/95 px-2 py-1 text-[10px] font-semibold text-green-700 shadow-sm hover:bg-green-50 sm:bg-white sm:px-2.5 sm:py-1.5 sm:text-xs"
              >
                <LocateFixed className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> {t.reCenter}
              </button>
            )}
            {activeRoute && (
              <button
                type="button"
                onClick={onToggleNavigate}
                className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[10px] font-semibold text-white shadow-sm transition sm:gap-1.5 sm:px-3.5 sm:py-1.5 sm:text-xs ${
                  navigating ? "bg-slate-900 hover:bg-slate-800" : "bg-green-600 hover:bg-green-700"
                }`}
              >
                {navigating ? (
                  <>
                    <Pause className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> {t.pause}
                  </>
                ) : (
                  <>
                    <Play className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> {t.navigate}
                  </>
                )}
              </button>
            )}
          </div>
        </div>
      )}

      {/* Minimal Bottom-Left Traffic Key */}
      <div className="pointer-events-none absolute bottom-4 left-2 flex items-center gap-2 rounded-full border border-slate-200 bg-white/95 px-2 py-0.5 text-[10px] font-medium text-slate-600 shadow-sm sm:bottom-3 sm:left-3 sm:gap-3 sm:px-3 sm:py-1 sm:text-[11px]">
        <span className="flex items-center gap-1">
          <span className="h-1.5 w-1.5 rounded-full bg-green-600 sm:h-2 sm:w-2" /> {t.clear}
        </span>
        <span className="flex items-center gap-1">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-500 sm:h-2 sm:w-2" /> {t.mod}
        </span>
        <span className="flex items-center gap-1">
          <span className="h-1.5 w-1.5 rounded-full bg-red-600 sm:h-2 sm:w-2" /> {t.jam}
        </span>
      </div>
    </div>
  );
}
