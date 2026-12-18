import { useEffect, useState } from "react";
import { BusFront, Luggage, Moon, Shield, Ticket } from "lucide-react";
import { MapCanvas } from "./components/MapCanvas";
import { RideCheapModal } from "./components/RideCheapModal";
import { RouteCards } from "./components/RouteCards";
import { SwitchBanner } from "./components/SwitchBanner";
import { evaluateJourney } from "./lib/api";
import type { OptimizeRequest, OptimizeResponse } from "./types/api";

const INITIAL_REQUEST: OptimizeRequest = {
  origin_id: "GDK",
  destination_id: "GDM",
  trunk_ticket_paid: 430,
  mahalakshmi_eligible: false,
  max_extra_budget: 250,
  luggage_mode: false,
  night_safety: false,
  simulated_fog_level: "none",
  simulated_traffic_delay_min: 0,
};

export function App() {
  const [req, setReq] = useState<OptimizeRequest>(INITIAL_REQUEST);
  const [data, setData] = useState<OptimizeResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string>("direct_lateral");
  const [rideCheapOpen, setRideCheapOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const isSimulated =
      req.simulated_fog_level !== "none" || req.simulated_traffic_delay_min > 0;
    evaluateJourney(req, isSimulated)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setError(null);
        if (res.switch_decision.recommended_option_id) {
          setSelectedRouteId(res.switch_decision.recommended_option_id);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to reach Fast Route API.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [req]);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500 text-slate-950">
              <BusFront className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-white">
                Fast Route <span className="text-emerald-400">+ RideCheap</span>
              </h1>
              <p className="text-xs text-slate-400">
                North Hyderabad Regional–Urban Mid-Journey Switch Optimizer
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() =>
              setReq((prev) => ({
                ...prev,
                simulated_fog_level: "dense",
                simulated_traffic_delay_min: 45,
              }))
            }
            className="rounded-xl bg-amber-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400"
          >
            Simulate Winter Fog + Secunderabad Jam
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        <section className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <label className="text-xs text-slate-400">Corridor Origin</label>
            <select
              value={req.origin_id}
              onChange={(e) => setReq((p) => ({ ...p, origin_id: e.target.value }))}
              className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            >
              <option value="GDK">Godavarikhani (GDK)</option>
              <option value="SHMP">Shamirpet (SHMP)</option>
              <option value="ALWL">Alwal Junction (ALWL)</option>
            </select>
          </div>

          <div>
            <label className="flex items-center gap-1 text-xs text-slate-400">
              <Ticket className="h-3.5 w-3.5" /> Trunk Ticket Paid (₹)
            </label>
            <input
              type="number"
              min={0}
              max={2000}
              value={req.trunk_ticket_paid}
              onChange={(e) =>
                setReq((p) => ({ ...p, trunk_ticket_paid: Number(e.target.value) || 0 }))
              }
              className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>

          <div>
            <label className="text-xs text-slate-400">Max Extra Budget (₹)</label>
            <input
              type="number"
              min={0}
              max={2000}
              value={req.max_extra_budget}
              onChange={(e) =>
                setReq((p) => ({ ...p, max_extra_budget: Number(e.target.value) || 0 }))
              }
              className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>

          <div className="flex flex-col justify-end gap-2 lg:col-span-2">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() =>
                  setReq((p) => ({ ...p, mahalakshmi_eligible: !p.mahalakshmi_eligible }))
                }
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium ${
                  req.mahalakshmi_eligible
                    ? "border-emerald-400 bg-emerald-500/20 text-emerald-200"
                    : "border-slate-700 bg-slate-950 text-slate-300"
                }`}
              >
                <Shield className="h-3.5 w-3.5" /> Mahalakshmi Free Bus
              </button>

              <button
                type="button"
                onClick={() => setReq((p) => ({ ...p, luggage_mode: !p.luggage_mode }))}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium ${
                  req.luggage_mode
                    ? "border-sky-400 bg-sky-500/20 text-sky-200"
                    : "border-slate-700 bg-slate-950 text-slate-300"
                }`}
              >
                <Luggage className="h-3.5 w-3.5" /> Luggage
              </button>

              <button
                type="button"
                onClick={() => setReq((p) => ({ ...p, night_safety: !p.night_safety }))}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium ${
                  req.night_safety
                    ? "border-purple-400 bg-purple-500/20 text-purple-200"
                    : "border-slate-700 bg-slate-950 text-slate-300"
                }`}
              >
                <Moon className="h-3.5 w-3.5" /> Night Safety
              </button>
            </div>
          </div>
        </section>

        {error && (
          <div className="rounded-xl border border-red-500/40 bg-red-950/40 px-4 py-3 text-sm text-red-200">
            {error}
          </div>
        )}

        {loading && !data && (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
            Evaluating North Hyderabad corridor &amp; live traffic…
          </div>
        )}

        {data && (
          <>
            <SwitchBanner
              decision={data.switch_decision}
              weather={data.weather}
              segments={data.segments}
              fogLevel={req.simulated_fog_level}
              trafficDelayMin={req.simulated_traffic_delay_min}
              onFogChange={(level) =>
                setReq((p) => ({ ...p, simulated_fog_level: level }))
              }
              onDelayChange={(delay) =>
                setReq((p) => ({ ...p, simulated_traffic_delay_min: delay }))
              }
              onOpenRideCheap={() => setRideCheapOpen(true)}
            />

            <MapCanvas
              stops={data.stops}
              routes={data.routes}
              selectedRouteId={selectedRouteId}
              trafficDelayMin={req.simulated_traffic_delay_min}
              fogLevel={req.simulated_fog_level}
            />

            <RouteCards
              routes={data.routes}
              selectedRouteId={selectedRouteId}
              onSelectRoute={setSelectedRouteId}
              onOpenRideCheap={() => setRideCheapOpen(true)}
            />

            <RideCheapModal
              open={rideCheapOpen}
              quotes={data.ridecheap_options}
              onClose={() => setRideCheapOpen(false)}
            />
          </>
        )}
      </main>
    </div>
  );
}

export default App;
