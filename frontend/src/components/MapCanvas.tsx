import { LocateFixed, MapPin, Navigation, Pause, Play, RotateCcw } from "lucide-react";
import maplibregl from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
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

export function MapCanvas({
  stops,
  routes,
  selectedRouteId,
  focusedHopStep,
  navigating,
  pinMode = null,
  onSetPinMode,
  onMapPickPin,
  onToggleNavigate,
  onSelectHop,
}: MapCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const vehicleMarkerRef = useRef<maplibregl.Marker | null>(null);
  const [navProgress, setNavProgress] = useState(0);
  const [liveGps, setLiveGps] = useState<{ lat: number; lon: number } | null>(null);
  const [followCamera, setFollowCamera] = useState(true);

  const activeRoute = useMemo(
    () => routes.find((r) => r.id === selectedRouteId) ?? routes[0],
    [routes, selectedRouteId],
  );

  useEffect(() => {
    setNavProgress(0);
  }, [selectedRouteId]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const stopFollow = () => setFollowCamera(false);
    map.on("dragstart", stopFollow);
    return () => {
      map.off("dragstart", stopFollow);
    };
  }, []);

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
    if (!navigating || !activeRoute || activeRoute.polyline.length < 2) {
      setLiveGps(null);
      return;
    }
    setFollowCamera(true);
    let watchId: number | null = null;
    if (navigator.geolocation) {
      watchId = navigator.geolocation.watchPosition(
        (pos) => {
          setLiveGps({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        },
        () => {
          // Keep route simulation preview fallback only when device GPS is unavailable.
        },
        { enableHighAccuracy: true, maximumAge: 3000 },
      );
    }
    return () => {
      if (watchId !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchId);
      }
    };
  }, [navigating, activeRoute]);

  useEffect(() => {
    if (!navigating || liveGps || !activeRoute || activeRoute.polyline.length < 2) {
      return;
    }
    const timer = window.setInterval(() => {
      setNavProgress((prev) => (prev >= 1 ? 0 : Math.min(1, prev + 0.012)));
    }, 180);
    return () => {
      window.clearInterval(timer);
    };
  }, [navigating, liveGps, activeRoute]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: "raster",
            tiles: [
              import.meta.env.VITE_MAP_TILE_URL?.trim() ||
                "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            ],
            tileSize: 256,
            attribution: "© OpenStreetMap",
          },
        },
        layers: [{ id: "osm-tiles", type: "raster", source: "osm" }],
      },
      center: [78.52, 17.65],
      zoom: 10.2,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    mapRef.current = map;

    const resizeObserver = new ResizeObserver(() => map.resize());
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      vehicleMarkerRef.current?.remove();
      vehicleMarkerRef.current = null;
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

      const hopFeatures = activeRoute.hops.map((hop) => {
        const pts =
          hop.geometry.length >= 2
            ? hop.geometry
            : ([
                [
                  stops.find((s) => s.id === hop.from_id)?.lat ?? 17.5,
                  stops.find((s) => s.id === hop.from_id)?.lon ?? 78.5,
                ],
                [
                  stops.find((s) => s.id === hop.to_id)?.lat ?? 17.54,
                  stops.find((s) => s.id === hop.to_id)?.lon ?? 78.4,
                ],
              ] as [number, number][]);

        const isDimmed = focusedHopStep !== null && focusedHopStep !== hop.step_number;
        return {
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
        };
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
    let hop = activeRoute.hops[activeRoute.hops.length - 1] ?? null;
    let distToHopEndKm = 0;
    for (const h of activeRoute.hops) {
      accKm += h.distance_km;
      if (doneHopKm <= accKm || h === activeRoute.hops[activeRoute.hops.length - 1]) {
        hop = h;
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
      activeHop: hop,
      distToHopEndKm: Math.round(distToHopEndKm * 10) / 10,
    };
  }, [activeRoute, liveGps, stops]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !activeRoute || activeRoute.polyline.length < 2) {
      vehicleMarkerRef.current?.remove();
      vehicleMarkerRef.current = null;
      return;
    }

    if (!navigating) {
      vehicleMarkerRef.current?.remove();
      vehicleMarkerRef.current = null;
      return;
    }

    const pts = activeRoute.polyline;
    const rawIdx = Math.min(pts.length - 1, Math.floor(navProgress * (pts.length - 1)));
    const [simLat, simLon] = pts[rawIdx];
    const lat = liveGps ? liveGps.lat : simLat;
    const lon = liveGps ? liveGps.lon : simLon;

    if (!vehicleMarkerRef.current) {
      vehicleMarkerRef.current = new maplibregl.Marker({
        element: createVehicleMarkerElement(),
      })
        .setLngLat([lon, lat])
        .addTo(map);
    } else {
      vehicleMarkerRef.current.setLngLat([lon, lat]);
    }
    if (liveGps && followCamera) {
      map.easeTo({
        center: [liveGps.lon, liveGps.lat],
        zoom: Math.max(map.getZoom(), 14),
        duration: 400,
      });
    }
  }, [navigating, navProgress, liveGps, followCamera, activeRoute]);

  const activeNavHop = useMemo(() => {
    if (gpsTracking?.activeHop) return gpsTracking.activeHop;
    if (!activeRoute || activeRoute.hops.length === 0) return null;
    const total = activeRoute.hops[activeRoute.hops.length - 1].arrive_offset_min || 1;
    const currentOffset = navProgress * total;
    return (
      activeRoute.hops.find((h) => currentOffset <= h.arrive_offset_min) ??
      activeRoute.hops[activeRoute.hops.length - 1]
    );
  }, [activeRoute, navProgress, gpsTracking]);

  return (
    <div className="relative h-full w-full overflow-hidden bg-slate-100">
      <div
        ref={containerRef}
        role="region"
        aria-label="Route map"
        className="h-full w-full"
      />

      {/* Minimal Floating Top-Left Hop / Live Nav Pill */}
      {activeRoute && (
        <div className="absolute top-2 left-2 right-2 z-10 flex flex-wrap items-center justify-between gap-1.5 pointer-events-none sm:top-3 sm:left-3 sm:right-3 sm:gap-2">
          <div className="pointer-events-auto flex max-w-full items-center gap-1.5 rounded-full border border-slate-200 bg-white/95 px-2.5 py-1 text-[10px] font-medium text-slate-800 shadow-sm sm:gap-2 sm:bg-white sm:px-3 sm:py-1.5 sm:text-xs">
            <Navigation className="h-3 w-3 shrink-0 text-green-600 sm:h-3.5 sm:w-3.5" />
            {navigating && activeNavHop ? (
              <span className="truncate">
                <strong>
                  {activeNavHop.from_code} → {activeNavHop.to_code}
                </strong>{" "}
                · {activeNavHop.instructions?.[0] ?? shortStopName(activeNavHop.to_name)} (
                {gpsTracking
                  ? gpsTracking.isOffRoute
                    ? `Off route · ${gpsTracking.offRouteMeters}m`
                    : `${gpsTracking.distToHopEndKm} km left · Live GPS`
                  : `Preview ${Math.round(navProgress * 100)}%`})
              </span>
            ) : pinMode ? (
              <span className="text-green-700 font-semibold">
                Tap map to drop {pinMode === "from" ? "From" : "To"} pin
              </span>
            ) : (
              <span className="truncate">
                {activeRoute.stops.map((_, i) => stopLetter(i)).join(" → ")}
                {focusedHopStep
                  ? ` · Hop ${stopLetter(focusedHopStep - 1)}→${stopLetter(focusedHopStep)}`
                  : ""}
              </span>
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
                  <MapPin className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> Pin From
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
                  <MapPin className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> Pin To
                </button>
              </>
            )}
            {focusedHopStep !== null && (
              <button
                type="button"
                onClick={() => onSelectHop(null)}
                className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-slate-200 bg-white/95 px-2 py-1 text-[10px] font-medium text-slate-700 shadow-sm hover:bg-slate-50 sm:bg-white sm:px-3 sm:py-1.5 sm:text-xs"
              >
                <RotateCcw className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> Reset View
              </button>
            )}
            {navigating && liveGps && !followCamera && (
              <button
                type="button"
                onClick={() => setFollowCamera(true)}
                className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-green-600 bg-white/95 px-2 py-1 text-[10px] font-medium text-green-700 shadow-sm hover:bg-green-50 sm:bg-white sm:px-2.5 sm:py-1.5 sm:text-xs"
              >
                <LocateFixed className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> Re-center
              </button>
            )}
            <button
              type="button"
              onClick={onToggleNavigate}
              className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[10px] font-semibold text-white shadow-sm transition sm:gap-1.5 sm:px-3.5 sm:py-1.5 sm:text-xs ${
                navigating ? "bg-slate-900 hover:bg-slate-800" : "bg-green-600 hover:bg-green-700"
              }`}
            >
              {navigating ? (
                <>
                  <Pause className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> Pause
                </>
              ) : (
                <>
                  <Play className="h-2.5 w-2.5 sm:h-3 sm:w-3" /> Navigate
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Minimal Bottom-Left Traffic Key */}
      <div className="pointer-events-none absolute bottom-4 left-2 flex items-center gap-2 rounded-full border border-slate-200 bg-white/95 px-2 py-0.5 text-[10px] font-medium text-slate-600 shadow-sm sm:bottom-3 sm:left-3 sm:gap-3 sm:px-3 sm:py-1 sm:text-[11px]">
        <span className="flex items-center gap-1">
          <span className="h-1.5 w-1.5 rounded-full bg-green-600 sm:h-2 sm:w-2" /> Clear
        </span>
        <span className="flex items-center gap-1">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-500 sm:h-2 sm:w-2" /> Mod
        </span>
        <span className="flex items-center gap-1">
          <span className="h-1.5 w-1.5 rounded-full bg-red-600 sm:h-2 sm:w-2" /> Jam
        </span>
      </div>
    </div>
  );
}
