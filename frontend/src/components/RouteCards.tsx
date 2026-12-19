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
  TrainFront,
  TramFront,
} from "lucide-react";
import { formatCostRange, formatDurationRange } from "../lib/api";
import type { RouteOption } from "../types/api";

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

export function RouteCards({
  routes,
  selectedRouteId,
  onInspectRoute,
}: RouteCardsProps) {
  const [modeFilter, setModeFilter] = useState<ModeFilter>("all");

  useEffect(() => {
    setModeFilter("all");
  }, [routes]);

  const { ordered: allOrdered, quickestRoute, cheapestRoute } = orderRoutesTopTwo(routes);
  const filteredRoutes = allOrdered.filter((r) => matchesModeFilter(r, modeFilter));
  const {
    ordered: visibleRoutes,
    quickestRoute: visibleQuickest,
    cheapestRoute: visibleCheapest,
  } = orderRoutesTopTwo(filteredRoutes);

  const counts = new Map<ModeFilter, number>();
  counts.set("all", routes.length);
  for (const r of routes) {
    const f = getFirstVehicleFilter(r);
    counts.set(f, (counts.get(f) ?? 0) + 1);
  }

  const activeFilterLabel =
    VEHICLE_FILTERS.find((c) => c.id === modeFilter)?.label ?? "All";

  return (
    <div>
      {quickestRoute && cheapestRoute && routes.length > 1 && (
        <div className="flex items-center justify-between gap-2 border-b border-slate-100 bg-green-50/70 px-3.5 py-2 text-[11px]">
          <button
            type="button"
            onClick={() => onInspectRoute(quickestRoute.id)}
            className="truncate text-left font-medium text-green-800 hover:underline"
          >
            <span className="font-bold">Fastest:</span>{" "}
            {formatDurationRange(quickestRoute.duration_range_min)}
          </button>
          <button
            type="button"
            onClick={() => onInspectRoute(cheapestRoute.id)}
            className="shrink-0 font-medium text-slate-800 hover:underline"
          >
            <span className="font-bold">Cheapest:</span>{" "}
            {formatCostRange(cheapestRoute.cost.cost_range_inr)}
          </button>
        </div>
      )}
      {routes.length > 0 && (
        <div className="border-b border-slate-100 px-3 py-1.5">
          <div className="mb-1 text-[10px] font-medium text-slate-400">
            First vehicle from your location
          </div>
          <div
            role="group"
            aria-label="Filter routes by first vehicle"
            className="flex items-center gap-1.5 overflow-x-auto pb-0.5"
          >
            {VEHICLE_FILTERS.map((chip) => {
              const active = modeFilter === chip.id;
              const count = counts.get(chip.id) ?? 0;
              return (
                <button
                  key={chip.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setModeFilter(chip.id)}
                  className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${
                    active
                      ? "bg-green-600 text-white"
                      : count > 0
                        ? "bg-slate-100 text-slate-700 hover:bg-slate-200/70"
                        : "bg-slate-50 text-slate-400 hover:bg-slate-100"
                  }`}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <div className="divide-y divide-slate-100 px-3 py-2">
        {visibleRoutes.length === 0 && modeFilter !== "all" && (
          <div className="rounded-xl border border-slate-100 bg-slate-50 px-3.5 py-4 text-center text-xs text-slate-500">
            No routes start with <span className="font-semibold text-slate-700">{activeFilterLabel}</span>{" "}
            from this location.
          </div>
        )}
        {visibleRoutes.map((route) => {
          const isSelected = route.id === selectedRouteId;
          const finalArriveWindow = route.hops[route.hops.length - 1]?.arrive_window;
          const maxHopDelay = Math.max(0, ...route.hops.map((h) => h.traffic_delay_min));
          const { base: titleBase, badgeNum } = splitServiceNumber(route.name);
          const isTopQuickest =
            modeFilter === "all"
              ? route.id === quickestRoute?.id
              : route.id === visibleQuickest?.id;
          const isTopCheapest =
            modeFilter === "all"
              ? route.id === cheapestRoute?.id
              : route.id === visibleCheapest?.id;

          return (
            <button
              key={route.id}
              type="button"
              aria-pressed={isSelected}
              onClick={() => onInspectRoute(route.id)}
              className={`my-1.5 flex w-full items-center justify-between gap-3 rounded-2xl px-3.5 py-3 text-left transition ${
                isSelected
                  ? "border-[1.5px] border-green-600 bg-white shadow-xs"
                  : "border border-transparent bg-white hover:bg-slate-50/70"
              }`}
            >
              <div className="flex min-w-0 items-center gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100">
                  <VehicleIcon route={route} />
                </div>

                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="truncate text-sm font-semibold text-slate-900">
                      {titleBase}
                    </span>
                    {badgeNum && (
                      <span className="shrink-0 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-bold text-blue-800">
                        {badgeNum}
                      </span>
                    )}
                    {isTopQuickest && (
                      <span className="rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-semibold text-green-800">
                        Quickest
                      </span>
                    )}
                    {isTopCheapest && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                        Cheapest
                      </span>
                    )}
                  </div>

                <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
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
                  <div className="mt-0.5 truncate text-[11px] text-slate-400">
                    Drop {finalArriveWindow} ·{" "}
                    {route.stops
                      .map((sid, idx) => `${String.fromCharCode(65 + idx)}:${sid}`)
                      .join(" → ")}
                  </div>
                )}
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <div className="text-right">
                <div className="text-sm font-bold text-slate-900 sm:text-base">
                  {formatCostRange(route.cost.cost_range_inr)}
                </div>
                <div className="text-[11px] text-slate-400">{route.cost.formula}</div>
              </div>
              <ChevronRight className="h-4 w-4 text-slate-400" />
            </div>
          </button>
        );
      })}
      </div>
    </div>
  );
}
