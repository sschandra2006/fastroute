import { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import type { RouteOption, StopNode } from "../types/api";

interface MapCanvasProps {
  stops: StopNode[];
  routes: RouteOption[];
  selectedRouteId: string;
  trafficDelayMin: number;
  fogLevel: "none" | "moderate" | "dense";
}

const ROUTE_COLORS: Record<RouteOption["strategy"], string> = {
  usual_trunk: "#f59e0b",
  direct_lateral: "#10b981",
  split_lateral: "#38bdf8",
  ridecheap_switch: "#a855f7",
};

export function MapCanvas({
  stops,
  routes,
  selectedRouteId,
  trafficDelayMin,
  fogLevel,
}: MapCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors",
          },
        },
        layers: [
          {
            id: "osm-tiles",
            type: "raster",
            source: "osm",
          },
        ],
      },
      center: [78.48, 17.51],
      zoom: 10.6,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || stops.length === 0) return;

    const drawOverlay = () => {
      const features = routes.map((route) => {
        const isDisruptedUsual =
          route.strategy === "usual_trunk" && (trafficDelayMin >= 20 || fogLevel === "dense");
        const color = isDisruptedUsual ? "#ef4444" : ROUTE_COLORS[route.strategy];
        const isSelected = route.id === selectedRouteId;
        return {
          type: "Feature" as const,
          properties: {
            id: route.id,
            color,
            width: isSelected ? 6 : 3,
            opacity: isSelected ? 0.95 : 0.45,
          },
          geometry: {
            type: "LineString" as const,
            coordinates: route.polyline.map(([lat, lon]) => [lon, lat]),
          },
        };
      });

      const sourceData = {
        type: "FeatureCollection" as const,
        features,
      };

      const existingSource = map.getSource("fastroute-lines") as
        | maplibregl.GeoJSONSource
        | undefined;
      if (existingSource) {
        existingSource.setData(sourceData);
      } else {
        map.addSource("fastroute-lines", { type: "geojson", data: sourceData });
        map.addLayer({
          id: "fastroute-lines-layer",
          type: "line",
          source: "fastroute-lines",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": ["get", "color"],
            "line-width": ["get", "width"],
            "line-opacity": ["get", "opacity"],
          },
        });
      }

      markersRef.current.forEach((m) => m.remove());
      markersRef.current = stops.map((stop) => {
        const color =
          stop.id === "ALWL"
            ? "#10b981"
            : stop.id === "SEC"
              ? "#ef4444"
              : stop.id === "GDM"
                ? "#38bdf8"
                : "#cbd5e1";

        const marker = new maplibregl.Marker({ color })
          .setLngLat([stop.lon, stop.lat])
          .setPopup(
            new maplibregl.Popup({ offset: 18 }).setHTML(
              `<div style="color:#0f172a;font-size:12px;">
                <strong>${stop.name} (${stop.id})</strong><br/>
                <span>${stop.modes.join(" · ")}</span>
              </div>`,
            ),
          )
          .addTo(map);
        return marker;
      });
    };

    if (map.isStyleLoaded()) {
      drawOverlay();
    } else {
      map.once("load", drawOverlay);
    }
  }, [stops, routes, selectedRouteId, trafficDelayMin, fogLevel]);

  return (
    <div className="relative h-[360px] w-full overflow-hidden rounded-2xl border border-slate-800 bg-slate-900 shadow-lg">
      <div ref={containerRef} className="h-full w-full" />
      <div className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap gap-2 rounded-xl border border-slate-700/80 bg-slate-950/85 px-3 py-2 text-xs text-slate-200 backdrop-blur">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Alwal Direct (24S/273)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-sky-400" /> Suchitra Split
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-purple-500" /> RideCheap Lateral
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-red-500" /> Secunderabad Bottleneck
        </span>
      </div>
    </div>
  );
}
