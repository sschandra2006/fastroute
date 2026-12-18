import { ExternalLink, Sparkles, X } from "lucide-react";
import type { RideCheapQuote } from "../types/api";

interface RideCheapModalProps {
  open: boolean;
  quotes: RideCheapQuote[];
  onClose: () => void;
}

export function RideCheapModal({ open, quotes, onClose }: RideCheapModalProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-end bg-slate-950/75 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-md flex-col border-l border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <div>
            <h2 className="text-lg font-bold text-white">RideCheap Comparator</h2>
            <p className="text-xs text-slate-400">
              Alwal → Gandimaisamma · Sorted cheapest-first
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close RideCheap drawer"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 flex-1 space-y-3 overflow-y-auto pr-1">
          {quotes.map((q) => (
            <div
              key={q.provider}
              className={`rounded-2xl border p-4 ${
                q.is_cheapest
                  ? "border-emerald-500/70 bg-emerald-950/25"
                  : "border-slate-800 bg-slate-950/60"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-white">{q.provider}</span>
                    {q.is_cheapest && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                        <Sparkles className="h-3 w-3" /> Cheapest Pick
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-slate-400">
                    <span className="rounded bg-slate-800 px-1.5 py-0.5">{q.pricing_label}</span>
                    <span>
                      {q.distance_km} km · ~{Math.round(q.estimated_duration_min)} min
                    </span>
                  </div>
                </div>

                <div className="text-right">
                  <div className="text-xl font-bold text-white">
                    ₹{Math.round(q.estimated_fare_inr)}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    ₹{Math.round(q.fare_band_inr[0])}–₹{Math.round(q.fare_band_inr[1])}
                  </div>
                </div>
              </div>

              <a
                href={q.deep_link_uri}
                className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-slate-800 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-500 hover:text-slate-950"
              >
                Open App to Book <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
