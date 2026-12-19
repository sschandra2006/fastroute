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

type ModeFilter = "all" | "train" | "bus" | "airplane" | "metro" | "car";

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

function matchesModeFilter(route: RouteOption, filter: ModeFilter): boolean {
  if (filter === "all") return true;
  if (filter === "train") return route.primary_mode === "train" || route.primary_mode === "mmts";
  if (filter === "car") return route.primary_mode === "car" || route.primary_mode === "ridecheap";
  return route.primary_mode === filter;
}

export function RouteCards({
  routes,
  selectedRouteId,
  onInspectRoute,
}: RouteCardsProps) {
  const [modeFilter, setModeFilter] = useState<ModeFilter>("all");

  useEffect(() => {
    if (modeFilter !== "all" && !routes.some((r) => matchesModeFilter(r, modeFilter))) {
      setModeFilter("all");
    }
  }, [routes, modeFilter]);

  const quickestRoute =
    routes.length > 0
      ? routes.reduce((best, r) =>
          r.expected_duration_min < best.expected_duration_min ? r : best,
        )
      : undefined;
  const cheapestRoute =
    routes.length > 0
      ? routes.reduce((best, r) =>
          r.cost.total_cost_inr < best.cost.total_cost_inr ? r : best,
        )
      : undefined;

  const filterChips: { id: ModeFilter; label: string }[] = [{ id: "all", label: "All" }];
  if (routes.some((r) => matchesModeFilter(r, "train")))
    filterChips.push({ id: "train", label: "Train" });
  if (routes.some((r) => matchesModeFilter(r, "bus")))
    filterChips.push({ id: "bus", label: "Bus" });
  if (routes.some((r) => matchesModeFilter(r, "airplane")))
    filterChips.push({ id: "airplane", label: "Flight" });
  if (routes.some((r) => matchesModeFilter(r, "metro")))
    filterChips.push({ id: "metro", label: "Metro" });
  if (routes.some((r) => matchesModeFilter(r, "car")))
    filterChips.push({ id: "car", label: "Drive / Ride" });

  const visibleRoutes = routes.filter((r) => matchesModeFilter(r, modeFilter));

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
      {filterChips.length > 2 && (
        <div
          role="group"
          aria-label="Filter routes by mode"
          className="flex items-center gap-1.5 overflow-x-auto border-b border-slate-100 px-3 py-1.5"
        >
          {filterChips.map((chip) => {
            const active = modeFilter === chip.id;
            return (
              <button
                key={chip.id}
                type="button"
                aria-pressed={active}
                onClick={() => setModeFilter(chip.id)}
                className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${
                  active
                    ? "bg-green-600 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200/70"
                }`}
              >
                {chip.label}
              </button>
            );
          })}
        </div>
      )}
      <div className="divide-y divide-slate-100 px-3 py-2">
      {visibleRoutes.map((route) => {
        const isSelected = route.id === selectedRouteId;
        const finalArriveWindow = route.hops[route.hops.length - 1]?.arrive_window;
        const maxHopDelay = Math.max(0, ...route.hops.map((h) => h.traffic_delay_min));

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
                    {route.name}
                  </span>
                  {(route.badge === "Fastest" || route.id === quickestRoute?.id) && (
                    <span className="rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-semibold text-green-800">
                      Quickest
                    </span>
                  )}
                  {(route.badge === "Cheapest" || route.id === cheapestRoute?.id) && (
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
