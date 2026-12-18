import { CheckCircle2, Clock, IndianRupee, ShieldCheck, Sparkles } from "lucide-react";
import type { RouteOption } from "../types/api";
import { formatMinutes } from "../lib/api";

interface RouteCardsProps {
  routes: RouteOption[];
  selectedRouteId: string;
  onSelectRoute: (routeId: string) => void;
  onOpenRideCheap: () => void;
}

const BADGE_STYLES: Record<string, string> = {
  Cheapest: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  "Smart Value": "bg-sky-500/15 text-sky-300 border-sky-500/40",
  Fastest: "bg-purple-500/15 text-purple-300 border-purple-500/40",
  Baseline: "bg-slate-700/40 text-slate-300 border-slate-600/50",
};

export function RouteCards({
  routes,
  selectedRouteId,
  onSelectRoute,
  onOpenRideCheap,
}: RouteCardsProps) {
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
      {routes.map((route) => {
        const selected = route.id === selectedRouteId;
        const badgeStyle = route.badge ? BADGE_STYLES[route.badge] : BADGE_STYLES.Baseline;
        return (
          <div
            key={route.id}
            role="button"
            tabIndex={0}
            onClick={() => onSelectRoute(route.id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") onSelectRoute(route.id);
            }}
            className={`flex cursor-pointer flex-col justify-between rounded-2xl border p-4 transition ${
              selected
                ? "border-emerald-400 bg-slate-900/95 ring-2 ring-emerald-500/30"
                : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
            }`}
          >
            <div>
              <div className="mb-3 flex items-center justify-between gap-2">
                {route.badge && (
                  <span
                    className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeStyle}`}
                  >
                    {route.badge === "Smart Value" && <Sparkles className="h-3 w-3" />}
                    {route.badge}
                  </span>
                )}
                <span className="text-xs font-medium text-slate-400">
                  P(catch) {Math.round(route.catch_probability * 100)}%
                </span>
              </div>

              <h3 className="text-base font-semibold text-white">{route.name}</h3>
              <p className="mt-1 text-xs text-slate-400">{route.stops.join(" → ")}</p>

              <div className="mt-4 flex items-baseline gap-2">
                <span className="flex items-center text-2xl font-bold text-white">
                  <IndianRupee className="h-5 w-5 text-emerald-400" />
                  {Math.round(route.cost.total_cost_inr)}
                </span>
                <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                  {route.cost.formula}
                </span>
              </div>

              <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-lg bg-slate-950/70 px-2.5 py-2">
                  <div className="flex items-center gap-1 text-slate-400">
                    <Clock className="h-3.5 w-3.5" /> MEAT ETA
                  </div>
                  <div className="mt-0.5 font-semibold text-slate-100">
                    {formatMinutes(route.meat_min)}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 px-2.5 py-2">
                  <div className="flex items-center gap-1 text-slate-400">
                    <ShieldCheck className="h-3.5 w-3.5" /> Saved
                  </div>
                  <div
                    className={`mt-0.5 font-semibold ${
                      route.minutes_saved_vs_baseline >= 15
                        ? "text-emerald-400"
                        : "text-slate-300"
                    }`}
                  >
                    {route.minutes_saved_vs_baseline > 0
                      ? `+${Math.round(route.minutes_saved_vs_baseline)} min`
                      : "Baseline"}
                  </div>
                </div>
              </div>

              {route.cost.cost_per_minute_saved !== null && (
                <div className="mt-2 text-xs text-slate-400">
                  Marginal cost:{" "}
                  <span className="font-semibold text-slate-200">
                    ₹{route.cost.cost_per_minute_saved.toFixed(2)}/min saved
                  </span>
                </div>
              )}
            </div>

            <div className="mt-4 border-t border-slate-800 pt-3">
              <p className="text-xs leading-relaxed text-slate-400">{route.notes}</p>
              {route.cost.items.some((item) => item.mahalakshmi_waived) && (
                <div className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Mahalakshmi ₹0 bus fare applied
                </div>
              )}
              {route.strategy === "ridecheap_switch" && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onOpenRideCheap();
                  }}
                  className="mt-3 w-full rounded-xl bg-purple-600 px-3 py-2 text-xs font-semibold text-white hover:bg-purple-500"
                >
                  Compare All RideCheap Options
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
