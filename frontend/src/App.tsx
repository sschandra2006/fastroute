import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { ArrowUpDown, Clock, Globe, LocateFixed } from "lucide-react";
import { DepartModal } from "./components/DepartModal";
import { LanguageModal } from "./components/LanguageModal";
import { PlaceInput } from "./components/PlaceInput";
import { RideCheapModal } from "./components/RideCheapModal";
import { RouteCards } from "./components/RouteCards";
import { RouteDetailModal } from "./components/RouteDetailModal";
import { evaluateJourney, formatCostRange, reverseGeocode } from "./lib/api";
import { LANGUAGES, useI18n } from "./lib/i18n";
import type { OptimizeRequest, OptimizeResponse, PlacePoint } from "./types/api";

const MapCanvas = lazy(() =>
  import("./components/MapCanvas").then((m) => ({ default: m.MapCanvas })),
);

export function App() {
  const { lang, t } = useI18n();
  const activeLangMeta = LANGUAGES.find((l) => l.code === lang) ?? LANGUAGES[0];
  const [originPlace, setOriginPlace] = useState<PlacePoint | null>(null);
  const [destPlace, setDestPlace] = useState<PlacePoint | null>(null);

  const [data, setData] = useState<OptimizeResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string>("");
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
  const [showLanguagePicker, setShowLanguagePicker] = useState(false);
  const [gpsStatus, setGpsStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!originPlace || !destPlace) {
      setData(null);
      setError(null);
      setLoading(false);
      return;
    }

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
    setGpsStatus("Finding your live location…");
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        setUserLocation({ lat, lon });
        const fallbackPlace: PlacePoint = {
          id: "CUSTOM",
          name: `Current Location (${lat.toFixed(4)}, ${lon.toFixed(4)})`,
          lat: Number(lat.toFixed(5)),
          lon: Number(lon.toFixed(5)),
          address: `${lat.toFixed(5)}, ${lon.toFixed(5)}`,
        };
        try {
          const rev = await reverseGeocode(lat, lon);
          setOriginPlace(rev.place);
          setGpsStatus(`${t.liveLocation} ${rev.place.name}`);
        } catch {
          setOriginPlace(fallbackPlace);
          setGpsStatus(`${t.liveLocation} ${lat.toFixed(4)}, ${lon.toFixed(4)}`);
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
    if (!iso) return t.now;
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
      <div className="relative h-[36vh] min-h-[210px] max-h-[320px] w-full shrink-0 lg:order-2 lg:h-full lg:max-h-none lg:flex-1">
        <Suspense
          fallback={
            <div className="flex h-full items-center justify-center bg-slate-100 text-xs text-slate-500">
              Loading map…
            </div>
          }
        >
          <MapCanvas
            stops={data?.stops ?? []}
            routes={data?.routes ?? []}
            selectedRouteId={selectedRouteId}
            focusedHopStep={focusedHopStep}
            navigating={navigating}
            userLocation={userLocation}
            pinMode={pinMode}
            onSetPinMode={setPinMode}
            onMapPickPin={handleMapPickPin}
            onToggleNavigate={() => setNavigating((v) => !v)}
            onSelectHop={setFocusedHopStep}
          />
        </Suspense>
      </div>

      {/* Main Sheet */}
      <aside className="relative z-10 -mt-3 flex flex-1 flex-col overflow-hidden rounded-t-3xl border-t border-slate-200 bg-white shadow-lg lg:order-1 lg:mt-0 lg:w-[440px] lg:flex-none lg:rounded-none lg:border-t-0 lg:border-r lg:shadow-none">
        <div className="flex justify-center pt-1.5 lg:hidden">
          <span className="h-1 w-9 rounded-full bg-slate-300" />
        </div>

        {/* Compact Single-Line Header with Logo */}
        <header className="flex items-center justify-between border-b border-slate-100 px-3 py-1.5 sm:px-4 sm:py-2">
          <h1 className="flex items-center gap-1.5 text-base font-extrabold tracking-tight leading-none sm:text-lg">
            <img
              src="/logo.svg"
              alt="FastRoute logo"
              className="h-6 w-6 shrink-0 sm:h-7 sm:w-7"
            />
            <span className="flex items-baseline gap-1">
              <span className="text-green-600">Fast</span>
              <span className="text-slate-950">Route</span>
            </span>
          </h1>

          <div className="flex items-center gap-1 sm:gap-1.5">
            <button
              type="button"
              onClick={() => setShowLanguagePicker(true)}
              aria-label="Choose language"
              className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 sm:px-2.5 sm:text-xs"
            >
              <Globe className="h-3 w-3 text-green-600 sm:h-3.5 sm:w-3.5" />
              <span className="sm:hidden">{activeLangMeta.shortLabel}</span>
              <span className="hidden sm:inline">{activeLangMeta.nativeName}</span>
            </button>

            <button
              type="button"
              onClick={() => setShowDepartPicker((v) => !v)}
              aria-label="Choose departure time"
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] font-semibold transition sm:px-2.5 sm:text-xs ${
                departureTime
                  ? "border-green-600 bg-green-50 text-green-800"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Clock className="h-3 w-3 text-green-600 sm:h-3.5 sm:w-3.5" />
              {formatChipTime(departureTime)}
            </button>

            <button
              type="button"
              onClick={handleUseMyLocation}
              disabled={locating}
              className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60 sm:px-2.5 sm:text-xs"
            >
              <LocateFixed className="h-3 w-3 text-green-600 sm:h-3.5 sm:w-3.5" />
              {locating ? t.locating : t.nearMe}
            </button>
          </div>
        </header>

        {/* Free-Text Place Search From & To */}
        <section className="border-b border-slate-100 px-3 py-2 sm:px-4 sm:py-3">
          <div className="flex items-center gap-2 sm:gap-2.5">
            <div className="flex flex-col items-center">
              <span className="h-2 w-2 rounded-full bg-green-600 sm:h-2.5 sm:w-2.5" />
              <span className="my-0.5 h-5 w-px bg-slate-300 sm:my-1 sm:h-6" />
              <span className="h-2 w-2 rounded-full bg-red-600 sm:h-2.5 sm:w-2.5" />
            </div>

            <div className="min-w-0 flex-1 divide-y divide-slate-100 rounded-xl border border-slate-200 bg-slate-50/50">
              <PlaceInput
                id="from-input"
                label={t.from}
                placeholder={t.fromPlaceholder}
                value={originPlace}
                biasLocation={userLocation}
                onSelect={setOriginPlace}
              />
              <PlaceInput
                id="to-input"
                label={t.to}
                placeholder={t.toPlaceholder}
                value={destPlace}
                biasLocation={userLocation}
                onSelect={setDestPlace}
              />
            </div>

            <button
              type="button"
              onClick={swapStops}
              aria-label="Swap From and To"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 sm:h-9 sm:w-9"
            >
              <ArrowUpDown className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
            </button>
          </div>

          {gpsStatus && (
            <div
              role="status"
              aria-live="polite"
              className="mt-1 truncate text-[10px] font-medium text-green-700 sm:mt-1.5 sm:text-[11px]"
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

          {!originPlace || !destPlace ? (
            <div className="m-3 rounded-2xl border border-slate-100 bg-slate-50 px-4 py-6 text-center">
              <p className="text-xs font-semibold text-slate-800">{t.emptyHeading}</p>
              <p className="mt-1 text-[11px] text-slate-500">{t.emptyBody}</p>
            </div>
          ) : null}

          {loading && !data && originPlace && destPlace && (
            <div className="p-6 text-center text-xs text-slate-500">{t.calculating}</div>
          )}

          {loading && data && (
            <div
              role="status"
              aria-live="polite"
              className="border-b border-slate-100 bg-slate-50 px-3.5 py-1.5 text-[11px] font-medium text-slate-600"
            >
              {t.updating}
            </div>
          )}

          {data && (
            <RouteCards
              routes={data.routes}
              selectedRouteId={selectedRouteId}
              weather={data.weather}
              switchDecision={data.switch_decision}
              dataSources={data.data_sources}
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
          <footer className="border-t border-slate-200 bg-white px-3 pt-3.5 pb-[max(0.625rem,env(safe-area-inset-bottom))] sm:px-4 sm:py-3">
            <div className="flex items-center gap-2 sm:gap-2.5">
              <button
                type="button"
                onClick={() => {
                  setDrawerRouteId(selectedRoute.id);
                  setRideCheapOpen(true);
                }}
                className="relative flex-1 rounded-xl border border-green-600 bg-white py-2 text-xs font-bold text-green-700 hover:bg-green-50 sm:py-2.5"
              >
                {activeDropGroup && (
                  <span className="absolute -top-2.5 left-0 max-w-[calc(100vw-1.5rem)] truncate rounded-full bg-green-600 px-2 py-0.5 text-[9.5px] font-semibold text-white sm:text-[10px] lg:max-w-[400px]">
                    {activeDropHubLabel && activeDropHubLabel !== data.origin.name.split(" (")[0]
                      ? `${t.dropPrefix} (${activeDropHubLabel}) ${formatCostRange(activeDropGroup.fare_range_inr)}`
                      : `${t.dropPrefix} ${formatCostRange(activeDropGroup.fare_range_inr)}`}
                  </span>
                )}
                {t.rideApps}
              </button>

              <button
                type="button"
                onClick={() => setNavigating((v) => !v)}
                className={`flex-1 rounded-xl py-2 text-xs font-bold text-white transition sm:py-2.5 ${
                  navigating
                    ? "bg-slate-900 hover:bg-slate-800"
                    : "bg-green-600 hover:bg-green-700"
                }`}
              >
                {navigating ? t.pauseNavigation : t.startNavigation}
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

      <LanguageModal open={showLanguagePicker} onClose={() => setShowLanguagePicker(false)} />
    </div>
  );
}

export default App;
