import { useEffect, useState } from "react";
import {
  Bike,
  Bus,
  BusFront,
  Car,
  ChevronRight,
  Footprints,
  GitBranch,
  Plane,
  Ship,
  Sparkles,
  ThermometerSnowflake,
  TrainFront,
  TramFront,
} from "lucide-react";
import { formatCostRange, formatDurationRange } from "../lib/api";
import { useI18n } from "../lib/i18n";
import type { RouteOption, SwitchDecision, WeatherSnapshot } from "../types/api";

export type ModeFilter =
  | "all"
  | "bus"
  | "train"
  | "metro"
  | "mmts"
  | "airplane"
  | "ship"
  | "bike"
  | "auto"
  | "car"
  | "walk";

export const VEHICLE_FILTERS: { id: ModeFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "bus", label: "Bus" },
  { id: "train", label: "Train" },
  { id: "metro", label: "Metro" },
  { id: "mmts", label: "MMTS" },
  { id: "airplane", label: "Flight" },
  { id: "ship", label: "Ship" },
  { id: "bike", label: "Bike" },
  { id: "auto", label: "Auto" },
  { id: "car", label: "Cab / Car" },
  { id: "walk", label: "Walk" },
];

interface RouteCardsProps {
  routes: RouteOption[];
  selectedRouteId: string;
  weather?: WeatherSnapshot | null;
  switchDecision?: SwitchDecision | null;
  dataSources?: string[];
  onInspectRoute: (routeId: string) => void;
}

function VehicleIcon({ route }: { route: RouteOption }) {
  if (route.primary_mode === "airplane") return <Plane className="h-5 w-5 text-sky-700" />;
  if (route.primary_mode === "train") return <TrainFront className="h-5 w-5 text-blue-700" />;
  if (route.primary_mode === "metro") return <TramFront className="h-5 w-5 text-teal-700" />;
  if (route.primary_mode === "mmts") return <TrainFront className="h-5 w-5 text-emerald-700" />;
  if (route.primary_mode === "ship") return <Ship className="h-5 w-5 text-cyan-700" />;
  if (route.primary_mode === "car") return <Car className="h-5 w-5 text-slate-700" />;
  if (route.primary_mode === "ridecheap") return <Bike className="h-5 w-5 text-green-700" />;
  if (route.hops.every((h) => h.mode === "walk"))
    return <Footprints className="h-5 w-5 text-slate-700" />;
  if (route.strategy === "split_lateral") return <GitBranch className="h-5 w-5 text-slate-700" />;
  if (route.strategy === "usual_trunk") return <BusFront className="h-5 w-5 text-slate-700" />;
  return <Bus className="h-5 w-5 text-green-700" />;
}

function splitServiceNumber(name: string): { base: string; badgeNum: string | null } {
  const match = name.match(/^(.*?)\s*·\s*(#\S+)$/);
  if (!match) return { base: name, badgeNum: null };
  return { base: match[1], badgeNum: match[2] };
}

function mapModeToFilter(mode: string): Exclude<ModeFilter, "all"> {
  if (mode === "train") return "train";
  if (mode === "mmts") return "mmts";
  if (mode === "metro") return "metro";
  if (mode === "airplane") return "airplane";
  if (mode === "ship") return "ship";
  if (mode === "bike_taxi" || mode === "ridecheap") return "bike";
  if (mode === "auto") return "auto";
  if (mode === "cab" || mode === "car" || mode === "carpool") return "car";
  if (mode === "walk") return "walk";
  return "bus";
}

/** Determine the first vehicle a commuter actually enters from their origin (skipping initial walk). */
export function getFirstVehicleFilter(route: RouteOption): Exclude<ModeFilter, "all"> {
  const firstVehicleHop = route.hops.find((h) => h.mode !== "walk");
  if (firstVehicleHop) return mapModeToFilter(firstVehicleHop.mode);
  if (route.hops.length > 0 && route.hops.every((h) => h.mode === "walk")) return "walk";
  return mapModeToFilter(route.primary_mode);
}

/** Place the fastest route #1, cheapest route #2 (if distinct), then all remaining routes. */
export function orderRoutesTopTwo(routes: RouteOption[]): {
  ordered: RouteOption[];
  quickestRoute?: RouteOption;
  cheapestRoute?: RouteOption;
} {
  if (routes.length === 0) return { ordered: [] };
  const quickestRoute = routes.reduce((best, r) => {
    if (r.expected_duration_min !== best.expected_duration_min) {
      return r.expected_duration_min < best.expected_duration_min ? r : best;
    }
    return r.cost.total_cost_inr < best.cost.total_cost_inr ? r : best;
  });
  const cheapestRoute = routes.reduce((best, r) => {
    if (r.cost.total_cost_inr !== best.cost.total_cost_inr) {
      return r.cost.total_cost_inr < best.cost.total_cost_inr ? r : best;
    }
    return r.expected_duration_min < best.expected_duration_min ? r : best;
  });
  const topIds = new Set<string>([quickestRoute.id, cheapestRoute.id]);
  const top: RouteOption[] =
    cheapestRoute.id === quickestRoute.id ? [quickestRoute] : [quickestRoute, cheapestRoute];
  const rest = routes.filter((r) => !topIds.has(r.id));
  return { ordered: [...top, ...rest], quickestRoute, cheapestRoute };
}

function matchesModeFilter(route: RouteOption, filter: ModeFilter): boolean {
  if (filter === "all") return true;
  return getFirstVehicleFilter(route) === filter;
}

/** Return only filter chips that have matching routes (always starting with "all"). */
export function getAvailableVehicleFilters(
  routes: RouteOption[],
): { id: ModeFilter; label: string; count: number }[] {
  const counts = new Map<ModeFilter, number>();
  for (const r of routes) {
    const f = getFirstVehicleFilter(r);
    counts.set(f, (counts.get(f) ?? 0) + 1);
  }
  const available: { id: ModeFilter; label: string; count: number }[] = [
    { id: "all", label: "All", count: routes.length },
  ];
  for (const chip of VEHICLE_FILTERS) {
    if (chip.id === "all") continue;
    const count = counts.get(chip.id) ?? 0;
    if (count > 0) {
      available.push({ id: chip.id, label: chip.label, count });
    }
  }
  return available;
}

function shortHopLabel(rawName: string): string {
  const codeMatch = /\(([A-Z0-9-]{2,6})\)/.exec(rawName);
  if (codeMatch) return codeMatch[1];
  const clean = rawName
    .split(" (")[0]
    .split(",")[0]
    .replace(/\b(Bus Stand|Railway Station|Junction|X Roads|Airport)\b/gi, "")
    .trim();
  if (!clean) return rawName.slice(0, 12);
  return clean.length > 14 ? `${clean.slice(0, 12).trim()}…` : clean;
}

/** Build a clean human-readable stop chain without exposing internal IDs like CUSTOM_ORIGIN. */
export function formatStopChain(route: RouteOption): string {
  if (route.hops.length === 0) return "";
  const labels = [shortHopLabel(route.hops[0].from_name)];
  for (const hop of route.hops) {
    const next = shortHopLabel(hop.to_name);
    if (next && next !== labels[labels.length - 1]) labels.push(next);
  }
  return labels.join(" → ");
}

/** Extract concise generative tip appended by Amazon Bedrock inside switch_decision.reason. */
export function extractBedrockTip(reason?: string | null): string | null {
  if (!reason) return null;
  const match = /AI Tip:\s*(.+)$/i.exec(reason);
  if (!match) return null;
  const tip = match[1].trim();
  return tip.length > 0 ? tip : null;
}

export function RouteCards({
  routes,
  selectedRouteId,
  weather = null,
  switchDecision = null,
  dataSources = [],
  onInspectRoute,
}: RouteCardsProps) {
  const { t } = useI18n();
  const [modeFilter, setModeFilter] = useState<ModeFilter>("all");
  const bedrockTip = extractBedrockTip(switchDecision?.reason);
  const isWinterAlert =
    weather !== null && (weather.fog_risk !== "clear" || weather.temperature_c <= 15);
  const visKm = weather ? (weather.visibility_m / 1000).toFixed(1) : null;

  useEffect(() => {
    setModeFilter("all");
  }, [routes]);

  const availableChips = getAvailableVehicleFilters(routes);
  const activeFilter: ModeFilter =
    modeFilter === "all" || availableChips.some((c) => c.id === modeFilter)
      ? modeFilter
      : "all";

  const { ordered: allOrdered, quickestRoute, cheapestRoute } = orderRoutesTopTwo(routes);
  const filteredRoutes = allOrdered.filter((r) => matchesModeFilter(r, activeFilter));
  const {
    ordered: visibleRoutes,
    quickestRoute: visibleQuickest,
    cheapestRoute: visibleCheapest,
  } = orderRoutesTopTwo(filteredRoutes);

  return (
    <div>
      {weather && (
        <div
          className={`border-b px-3 py-1.5 text-[11px] sm:px-3.5 ${
            weather.fog_risk === "dense_fog"
              ? "border-red-100 bg-red-50/70 text-red-900"
              : isWinterAlert
                ? "border-amber-100 bg-amber-50/70 text-amber-900"
                : "border-slate-100 bg-slate-50/70 text-slate-600"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5">
            <span className="inline-flex items-center gap-1 font-medium">
              <ThermometerSnowflake
                className={`h-3 w-3 shrink-0 ${
                  weather.fog_risk === "dense_fog"
                    ? "text-red-600"
                    : isWinterAlert
                      ? "text-amber-600"
                      : "text-green-600"
                }`}
              />
              <span className="font-semibold text-slate-900">
                {Math.round(weather.temperature_c)}°C
              </span>
              <span>·</span>
              <span>{t.fogLabels[weather.fog_risk]}</span>
              {visKm && (
                <>
                  <span>·</span>
                  <span>
                    {visKm} km {t.visibility}
                  </span>
                </>
              )}
            </span>
            {weather.aqi != null && weather.aqi > 0 && (
              <span className="shrink-0 rounded bg-white/80 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                AQI {Math.round(weather.aqi)}
              </span>
            )}
          </div>
          {isWinterAlert && (
            <div className="mt-0.5 text-[10px] opacity-90">{t.winterFogNote}</div>
          )}
        </div>
      )}
      {bedrockTip && (
        <div className="flex items-start gap-1.5 border-b border-slate-100 bg-emerald-50/40 px-3 py-1.5 text-[11px] text-slate-700 sm:px-3.5">
          <Sparkles className="mt-0.5 h-3 w-3 shrink-0 text-green-600" />
          <div className="min-w-0 leading-snug">
            <span className="mr-1.5 rounded bg-green-100 px-1 py-0.5 text-[9px] font-bold uppercase tracking-wide text-green-800">
              {t.bedrockTip}
            </span>
            <span>{bedrockTip}</span>
          </div>
        </div>
      )}
      {quickestRoute && cheapestRoute && routes.length > 1 && (
        <div className="flex items-center justify-between gap-2 border-b border-slate-100 bg-green-50/70 px-3 py-1.5 text-[11px] sm:px-3.5 sm:py-2">
          <button
            type="button"
            onClick={() => onInspectRoute(quickestRoute.id)}
            className="min-w-0 truncate text-left font-medium text-green-800 hover:underline"
          >
            <span className="font-bold">{t.fastest}</span>{" "}
            {formatDurationRange(quickestRoute.duration_range_min)}
          </button>
          <button
            type="button"
            onClick={() => onInspectRoute(cheapestRoute.id)}
            className="shrink-0 font-medium text-slate-800 hover:underline"
          >
            <span className="font-bold">{t.cheapest}</span>{" "}
            {formatCostRange(cheapestRoute.cost.cost_range_inr)}
          </button>
        </div>
      )}
      {routes.length > 0 && availableChips.length > 1 && (
        <div className="border-b border-slate-100 px-3 py-1.5 sm:px-3.5">
          <div className="mb-1 text-[10px] font-medium text-slate-400">
            {t.firstVehicleCaption}
          </div>
          <div
            role="group"
            aria-label="Filter routes by first vehicle"
            className="no-scrollbar flex items-center gap-1.5 overflow-x-auto pb-0.5"
          >
            {availableChips.map((chip) => {
              const active = activeFilter === chip.id;
              return (
                <button
                  key={chip.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setModeFilter(chip.id)}
                  className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${
                    active
                      ? "bg-green-600 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200/70"
                  }`}
                >
                  {t.modes[chip.id]}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <div className="divide-y divide-slate-100 px-2.5 py-1 sm:px-3 sm:py-2">
        {visibleRoutes.map((route) => {
          const isSelected = route.id === selectedRouteId;
          const finalArriveWindow = route.hops[route.hops.length - 1]?.arrive_window;
          const maxHopDelay = Math.max(0, ...route.hops.map((h) => h.traffic_delay_min));
          const { base: titleBase, badgeNum } = splitServiceNumber(route.name);
          const isTopQuickest =
            activeFilter === "all"
              ? route.id === quickestRoute?.id
              : route.id === visibleQuickest?.id;
          const isTopCheapest =
            activeFilter === "all"
              ? route.id === cheapestRoute?.id
              : route.id === visibleCheapest?.id;

          return (
            <button
              key={route.id}
              type="button"
              aria-pressed={isSelected}
              onClick={() => onInspectRoute(route.id)}
              className={`my-1 flex w-full items-center justify-between gap-2.5 rounded-xl px-2.5 py-2.5 text-left transition sm:my-1.5 sm:gap-3 sm:rounded-2xl sm:px-3.5 sm:py-3 ${
                isSelected
                  ? "border-[1.5px] border-green-600 bg-white shadow-xs"
                  : "border border-transparent bg-white hover:bg-slate-50/70"
              }`}
            >
              <div className="flex min-w-0 flex-1 items-center gap-2.5 sm:gap-3">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-100 sm:h-10 sm:w-10">
                  <VehicleIcon route={route} />
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1 sm:gap-1.5">
                    <span className="truncate text-[13px] font-semibold text-slate-900 sm:text-sm">
                      {titleBase}
                    </span>
                    {badgeNum && (
                      <span className="shrink-0 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-bold text-blue-800">
                        {badgeNum}
                      </span>
                    )}
                    {isTopQuickest && (
                      <span className="rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-semibold text-green-800">
                        {t.quickest}
                      </span>
                    )}
                    {isTopCheapest && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                        {t.cheapest.replace(":", "")}
                      </span>
                    )}
                  </div>

                  <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] text-slate-500 sm:gap-1.5 sm:text-xs">
                    <span>{formatDurationRange(route.duration_range_min)}</span>
                    {maxHopDelay >= 5 && (
                      <>
                        <span>·</span>
                        <span
                          className={
                            maxHopDelay >= 15
                              ? "font-medium text-red-600"
                              : "font-medium text-amber-600"
                          }
                        >
                          +{Math.round(maxHopDelay)}m traffic
                        </span>
                      </>
                    )}
                  </div>

                  {finalArriveWindow && (
                    <div className="mt-0.5 truncate text-[10px] text-slate-400 sm:text-[11px]">
                      {t.dropPrefix} {finalArriveWindow}
                      {formatStopChain(route) ? ` · ${formatStopChain(route)}` : ""}
                    </div>
                  )}
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-1 sm:gap-2">
                <div className="text-right">
                  <div className="text-[13px] font-bold text-slate-900 sm:text-base">
                    {formatCostRange(route.cost.cost_range_inr)}
                  </div>
                  <div
                    title={`Per-leg fares (INR): ${route.cost.formula}`}
                    className="max-w-[92px] truncate text-[10px] text-slate-400 sm:max-w-[120px] sm:text-[11px]"
                  >
                    {route.cost.formula.includes("+")
                      ? `Legs: ${route.cost.formula}`
                      : `₹${route.cost.formula}`}
                  </div>
                </div>
                <ChevronRight className="h-3.5 w-3.5 text-slate-400 sm:h-4 sm:w-4" />
              </div>
            </button>
          );
        })}
      </div>
      {dataSources.length > 0 && (
        <div className="border-t border-slate-100 px-3 py-2 text-[10px] text-slate-400 sm:px-3.5">
          {dataSources.join(" · ")}
        </div>
      )}
    </div>
  );
}
