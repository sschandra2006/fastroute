import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { ArrowUpDown, Clock, LocateFixed } from "lucide-react";
import { DepartModal } from "./components/DepartModal";
import { PlaceInput } from "./components/PlaceInput";
import { RideCheapModal } from "./components/RideCheapModal";
import { RouteCards } from "./components/RouteCards";
import { RouteDetailModal } from "./components/RouteDetailModal";
import { evaluateJourney, fetchNearestStop, formatCostRange } from "./lib/api";
import type { OptimizeRequest, OptimizeResponse, PlacePoint } from "./types/api";

const MapCanvas = lazy(() =>
  import("./components/MapCanvas").then((m) => ({ default: m.MapCanvas })),
);

const DEFAULT_ORIGIN: PlacePoint = {
  id: "GDK",
  name: "Godavarikhani Bus Stand",
  lat: 18.7485,
  lon: 79.5125,
  address: "TGSRTC Regional Bus",
};

const DEFAULT_DEST: PlacePoint = {
  id: "GDM",
  name: "Gandimaisamma X Roads",
  lat: 17.5476,
  lon: 78.4041,
  address: "TGSRTC 24S/273 · City · RideCheap",
};

export function App() {
  const [originPlace, setOriginPlace] = useState<PlacePoint>(DEFAULT_ORIGIN);
  const [destPlace, setDestPlace] = useState<PlacePoint>(DEFAULT_DEST);

  const [data, setData] = useState<OptimizeResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string>("ridecheap_switch");
  const [detailRouteId, setDetailRouteId] = useState<string | null>(null);
  const [focusedHopStep, setFocusedHopStep] = useState<number | null>(null);
  const [navigating, setNavigating] = useState(false);
  const [drawerRouteId, setDrawerRouteId] = useState<string | null>(null);
  const [rideCheapOpen, setRideCheapOpen] = useState(false);
  const [locating, setLocating] = useState(false);
  const [userLocation, setUserLocation] = useState<{ lat: number; lon: number } | null>(null);
  const [pinMode, setPinMode] = useState<"from" | "to" | null>(null);
  const [departureTime, setDepartureTime] = useState<string>("");
  const [showDepartPicker, setShowDepartPicker] = useState(false);
  const [gpsStatus, setGpsStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const sameStop = originPlace.id !== "CUSTOM" && originPlace.id === destPlace.id;
    const sameCoords =
      Math.abs(originPlace.lat - destPlace.lat) < 0.001 &&
      Math.abs(originPlace.lon - destPlace.lon) < 0.001;

    if (sameStop || sameCoords) {
      setError("From and To places must be different.");
      return;
    }

    const req: OptimizeRequest = {
      origin_id: originPlace.id,
      destination_id: destPlace.id,
      origin_place: originPlace,
      destination_place: destPlace,
      trunk_ticket_paid: 0,
      mahalakshmi_eligible: false,
      max_extra_budget: 500,
      luggage_mode: false,
      night_safety: false,
      departure_time: departureTime || null,
    };

    const controller = new AbortController();
    setLoading(true);
    evaluateJourney(req, false, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setData(res);
        setError(null);
        if (res.routes.length > 0) {
          setSelectedRouteId(res.routes[0].id);
          setFocusedHopStep(null);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to reach Fast Route API.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => {
      controller.abort();
    };
  }, [originPlace, destPlace, departureTime]);

  const swapStops = () => {
    const prevOrigin = originPlace;
    setOriginPlace(destPlace);
    setDestPlace(prevOrigin);
  };

  const handleUseMyLocation = () => {
    if (!navigator.geolocation) {
      setGpsStatus("Geolocation unavailable in this browser.");
      return;
    }
    setLocating(true);
    setGpsStatus("Finding nearest stop…");
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        setUserLocation({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        try {
          const nearest = await fetchNearestStop(pos.coords.latitude, pos.coords.longitude);
          const stop = nearest.nearest_stop.stop;
          const [lowEta, highEta] = nearest.nearest_stop.eta_range_min;
          setGpsStatus(
            `Nearest: ${stop.name.split(" (")[0]} (${nearest.nearest_stop.road_km} km · ${lowEta}–${highEta} min)`,
          );
          setOriginPlace({
            id: stop.id,
            name: stop.name,
            lat: stop.lat,
            lon: stop.lon,
            address: stop.modes.join(" · "),
          });
          if (destPlace.id === stop.id) {
            setDestPlace(
              stop.id === "GDM"
                ? {
                    id: "ALWL",
                    name: "Alwal (Rythu Bazar / Junction)",
                    lat: 17.5015,
                    lon: 78.5048,
                    address: "Transfer hub",
                  }
                : DEFAULT_DEST,
            );
          }
        } catch {
          setGpsStatus("Could not resolve nearest stop.");
        } finally {
          setLocating(false);
        }
      },
      (err) => {
        setGpsStatus(
          err.code === err.PERMISSION_DENIED
            ? "Location permission denied."
            : err.code === err.TIMEOUT
              ? "Location request timed out."
              : "Location unavailable.",
        );
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 6000 },
    );
  };

  const selectedRoute =
    data?.routes.find((r) => r.id === selectedRouteId) ?? data?.routes[0] ?? null;

  const detailRoute =
    detailRouteId !== null
      ? (data?.routes.find((r) => r.id === detailRouteId) ?? null)
      : null;

  const fallbackHubRoute =
    data?.routes.find((r) => (r.drop_ridecheap_groups?.length ?? 0) > 0) ?? null;

  const activeDropGroup =
    selectedRoute?.drop_ridecheap_groups?.[0] ?? data?.ridecheap_groups?.[0] ?? null;

  const activeDropHubLabel =
    selectedRoute?.drop_ridecheap_groups?.length && selectedRoute.drop_stop_name
      ? selectedRoute.drop_stop_name.split(" (")[0]
      : fallbackHubRoute?.drop_stop_name
        ? fallbackHubRoute.drop_stop_name.split(" (")[0]
        : null;

  const formatChipTime = (iso: string) => {
    if (!iso) return "Now";
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return iso.slice(11, 16);
    return dt.toLocaleString("en-IN", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    });
  };

  const handleMapPickPin = useCallback(
    (lat: number, lon: number) => {
      const pinned: PlacePoint = {
        id: "CUSTOM",
        name: `Pinned (${lat.toFixed(4)}, ${lon.toFixed(4)})`,
        lat,
        lon,
        address: "Map pin",
      };
      if (pinMode === "from") {
        setOriginPlace(pinned);
      } else if (pinMode === "to") {
        setDestPlace(pinned);
      }
      setPinMode(null);
    },
    [pinMode],
  );

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-white text-slate-900 lg:flex-row">
      {/* Map Region */}
      <div className="relative h-[40vh] w-full shrink-0 lg:order-2 lg:h-full lg:flex-1">
        {data ? (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center bg-slate-100 text-xs text-slate-500">
                Loading map…
              </div>
            }
          >
            <MapCanvas
              stops={data.stops}
              routes={data.routes}
              selectedRouteId={selectedRouteId}
              focusedHopStep={focusedHopStep}
              navigating={navigating}
              pinMode={pinMode}
              onSetPinMode={setPinMode}
              onMapPickPin={handleMapPickPin}
              onToggleNavigate={() => setNavigating((v) => !v)}
              onSelectHop={setFocusedHopStep}
            />
          </Suspense>
        ) : error ? (
          <div className="flex h-full items-center justify-center bg-slate-100 px-4 text-center text-xs text-slate-600">
            Map unavailable until routes load.
          </div>
        ) : (
          <div className="flex h-full items-center justify-center bg-slate-100 text-xs text-slate-500">
            Loading map…
          </div>
        )}
      </div>

      {/* Main Sheet */}
      <aside className="relative z-10 -mt-4 flex flex-1 flex-col overflow-hidden rounded-t-3xl border-t border-slate-200 bg-white shadow-lg lg:order-1 lg:mt-0 lg:w-[440px] lg:flex-none lg:rounded-none lg:border-t-0 lg:border-r lg:shadow-none">
        <div className="flex justify-center pt-2 lg:hidden">
          <span className="h-1 w-10 rounded-full bg-slate-300" />
        </div>

        {/* Compact Single-Line Typographic Header (No icon/logo) */}
        <header className="flex items-center justify-between border-b border-slate-100 px-4 py-2">
          <h1 className="flex items-baseline gap-1 text-lg font-extrabold tracking-tight leading-none">
            <span className="text-green-600">Fast</span>
            <span className="text-slate-950">Route</span>
          </h1>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowDepartPicker((v) => !v)}
              aria-label="Choose departure time"
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold transition ${
                departureTime
                  ? "border-green-600 bg-green-50 text-green-800"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Clock className="h-3.5 w-3.5 text-green-600" />
              {formatChipTime(departureTime)}
            </button>

            <button
              type="button"
              onClick={handleUseMyLocation}
              disabled={locating}
              className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <LocateFixed className="h-3.5 w-3.5 text-green-600" />
              {locating ? "Locating…" : "Near Me"}
            </button>
          </div>
        </header>

        {/* Free-Text Place Search From & To */}
        <section className="border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex flex-col items-center">
              <span className="h-2.5 w-2.5 rounded-full bg-green-600" />
              <span className="my-1 h-6 w-px bg-slate-300" />
              <span className="h-2.5 w-2.5 rounded-full bg-red-600" />
            </div>

            <div className="flex-1 divide-y divide-slate-100 rounded-xl border border-slate-200 bg-slate-50/50">
              <PlaceInput
                id="from-input"
                label="From"
                placeholder="Enter pickup place or stop…"
                value={originPlace}
                biasLocation={userLocation}
                onSelect={setOriginPlace}
              />
              <PlaceInput
                id="to-input"
                label="To"
                placeholder="Where do you want to go?"
                value={destPlace}
                biasLocation={userLocation}
                onSelect={setDestPlace}
              />
            </div>

            <button
              type="button"
              onClick={swapStops}
              aria-label="Swap From and To"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
            >
              <ArrowUpDown className="h-4 w-4" />
            </button>
          </div>

          {gpsStatus && (
            <div
              role="status"
              aria-live="polite"
              className="mt-1.5 text-[11px] font-medium text-green-700"
            >
              {gpsStatus}
            </div>
          )}
        </section>

        {/* Scrollable Clean Ride List */}
        <div className="flex-1 overflow-y-auto">
          {error && (
            <div
              role="alert"
              className="m-3 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
            >
              {error}
            </div>
          )}

          {loading && !data && (
            <div className="p-6 text-center text-xs text-slate-500">
              Calculating live routes &amp; traffic…
            </div>
          )}

          {loading && data && (
            <div
              role="status"
              aria-live="polite"
              className="border-b border-slate-100 bg-slate-50 px-3.5 py-1.5 text-[11px] font-medium text-slate-600"
            >
              Updating routes…
            </div>
          )}

          {data && (
            <RouteCards
              routes={data.routes}
              selectedRouteId={selectedRouteId}
              onInspectRoute={(id) => {
                setSelectedRouteId(id);
                setFocusedHopStep(null);
                setDetailRouteId(id);
              }}
            />
          )}
        </div>

        {/* Sticky Bottom Bar */}
        {selectedRoute && data && (
          <footer className="border-t border-slate-200 bg-white px-4 py-3">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  setDrawerRouteId(selectedRoute.id);
                  setRideCheapOpen(true);
                }}
                className="relative flex-1 rounded-xl border border-green-600 bg-white py-2.5 text-xs font-bold text-green-700 hover:bg-green-50"
              >
                {activeDropGroup && (
                  <span className="absolute -top-2.5 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-green-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                    {activeDropHubLabel && activeDropHubLabel !== data.origin.name.split(" (")[0]
                      ? `Drop (${activeDropHubLabel}) ${formatCostRange(activeDropGroup.fare_range_inr)}`
                      : `Drop ${formatCostRange(activeDropGroup.fare_range_inr)}`}
                  </span>
                )}
                Ride Apps
              </button>

              <button
                type="button"
                onClick={() => setNavigating((v) => !v)}
                className={`flex-1 rounded-xl py-2.5 text-xs font-bold text-white transition ${
                  navigating
                    ? "bg-slate-900 hover:bg-slate-800"
                    : "bg-green-600 hover:bg-green-700"
                }`}
              >
                {navigating ? "Pause Navigation" : "Start Navigation"}
              </button>
            </div>
          </footer>
        )}
      </aside>

      {/* Pop-Out Route & Hop Details Modal */}
      <RouteDetailModal
        route={detailRoute}
        focusedHopStep={focusedHopStep}
        onClose={() => setDetailRouteId(null)}
        onSelectHop={setFocusedHopStep}
        onStartNavigation={(id) => {
          setSelectedRouteId(id);
          setFocusedHopStep(null);
          setNavigating(true);
        }}
        onOpenRideCategories={(id) => {
          setDetailRouteId(null);
          setDrawerRouteId(id);
          setRideCheapOpen(true);
        }}
      />

      {/* Pop-Out 3-Category Ride Apps Modal */}
      {data &&
        (() => {
          const drawerRoute = data.routes.find((r) => r.id === drawerRouteId) ?? selectedRoute;
          const routeHasDrop = (drawerRoute?.drop_ridecheap_groups?.length ?? 0) > 0;
          const liveGroups = routeHasDrop
            ? (drawerRoute?.drop_ridecheap_groups ?? [])
            : data.ridecheap_groups;
          const livePickup = routeHasDrop
            ? (drawerRoute?.drop_stop_name ?? data.origin.name)
            : (fallbackHubRoute?.drop_stop_name ?? data.origin.name);
          const isDirectDoorToDoor =
            livePickup === data.origin.name || drawerRoute?.primary_mode === "ridecheap";
          return (
            <RideCheapModal
              open={rideCheapOpen}
              pickupName={livePickup}
              destinationName={data.destination.name}
              isDirect={isDirectDoorToDoor}
              groups={liveGroups}
              onClose={() => setRideCheapOpen(false)}
            />
          );
        })()}

      <DepartModal
        open={showDepartPicker}
        value={departureTime}
        onApply={setDepartureTime}
        onClose={() => setShowDepartPicker(false)}
      />
    </div>
  );
}

export default App;
