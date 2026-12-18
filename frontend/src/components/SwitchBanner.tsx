import { AlertTriangle, CloudFog, Navigation, TrafficCone } from "lucide-react";
import type { SegmentState, SwitchDecision, WeatherSnapshot } from "../types/api";

interface SwitchBannerProps {
  decision: SwitchDecision;
  weather: WeatherSnapshot;
  segments: SegmentState[];
  fogLevel: "none" | "moderate" | "dense";
  trafficDelayMin: number;
  onFogChange: (level: "none" | "moderate" | "dense") => void;
  onDelayChange: (delay: number) => void;
  onOpenRideCheap: () => void;
}

export function SwitchBanner({
  decision,
  weather,
  segments,
  fogLevel,
  trafficDelayMin,
  onFogChange,
  onDelayChange,
  onOpenRideCheap,
}: SwitchBannerProps) {
  const secDelay = segments
    .filter((s) => s.to_id === "SEC" || s.from_id === "SEC")
    .reduce((sum, s) => sum + s.traffic_delay_min, 0);

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <div
        className={`rounded-2xl border p-5 lg:col-span-2 ${
          decision.should_switch
            ? "border-emerald-500/60 bg-gradient-to-br from-emerald-950/70 to-slate-900"
            : "border-slate-800 bg-slate-900/80"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
              decision.should_switch
                ? "bg-emerald-500/20 text-emerald-300"
                : "bg-slate-800 text-slate-300"
            }`}
          >
            {decision.should_switch ? (
              <>
                <Navigation className="h-3.5 w-3.5" /> Mid-Journey Switch Active
              </>
            ) : (
              <>
                <AlertTriangle className="h-3.5 w-3.5" /> Hysteresis Guard Active
              </>
            )}
          </span>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950/80 px-2.5 py-1 text-slate-300">
              <TrafficCone className="h-3.5 w-3.5 text-amber-400" />
              Secunderabad Delay: +{Math.round(secDelay)} min
            </span>
            <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950/80 px-2.5 py-1 text-slate-300">
              <CloudFog className="h-3.5 w-3.5 text-sky-400" />
              Visibility: {Math.round(weather.visibility_m)}m ({weather.fog_risk.replace("_", " ")})
            </span>
          </div>
        </div>

        <h2 className="mt-3 text-xl font-bold text-white sm:text-2xl">{decision.headline}</h2>
        <p className="mt-1.5 text-sm text-slate-300">{decision.reason}</p>

        {decision.fallback_ridecheap && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-700/70 bg-slate-950/60 px-4 py-3 text-xs">
            <div>
              <span className="text-slate-400">Guaranteed RideCheap Backup: </span>
              <strong className="text-white">
                {decision.fallback_ridecheap.provider} (₹
                {Math.round(decision.fallback_ridecheap.estimated_fare_inr)})
              </strong>
            </div>
            <button
              type="button"
              onClick={onOpenRideCheap}
              className="rounded-lg bg-emerald-500 px-3 py-1.5 font-semibold text-slate-950 hover:bg-emerald-400"
            >
              Open RideCheap Drawer
            </button>
          </div>
        )}
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Disruption Simulator
        </div>
        <p className="mt-1 text-xs text-slate-400">
          Test winter fog &amp; Secunderabad bottlenecks in real time via{" "}
          <code className="text-slate-200">POST /journey/evaluate</code>.
        </p>

        <div className="mt-4">
          <div className="mb-1.5 flex justify-between text-xs">
            <span className="text-slate-300">Secunderabad Jam Delay</span>
            <span className="font-mono font-semibold text-amber-300">+{trafficDelayMin} min</span>
          </div>
          <input
            type="range"
            min={0}
            max={90}
            step={5}
            value={trafficDelayMin}
            onChange={(e) => onDelayChange(Number(e.target.value))}
            className="w-full accent-emerald-400"
          />
        </div>

        <div className="mt-4">
          <div className="mb-1.5 text-xs text-slate-300">Winter Fog Visibility</div>
          <div className="grid grid-cols-3 gap-2">
            {(["none", "moderate", "dense"] as const).map((level) => (
              <button
                key={level}
                type="button"
                onClick={() => onFogChange(level)}
                className={`rounded-lg border px-2 py-1.5 text-xs font-medium capitalize transition ${
                  fogLevel === level
                    ? "border-sky-400 bg-sky-500/20 text-sky-200"
                    : "border-slate-700 bg-slate-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {level}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
