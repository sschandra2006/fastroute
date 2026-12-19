import { Bike, Car, ExternalLink, X } from "lucide-react";
import { formatCostRange } from "../lib/api";
import type { RideCategoryGroup } from "../types/api";

interface RideCheapModalProps {
  open: boolean;
  pickupName: string;
  destinationName: string;
  isDirect?: boolean;
  groups: RideCategoryGroup[];
  onClose: () => void;
}

function CategoryIcon({ type }: { type: RideCategoryGroup["vehicle_type"] }) {
  if (type === "bike_taxi") return <Bike className="h-5 w-5 text-green-700" />;
  return <Car className="h-5 w-5 text-slate-700" />;
}

export function RideCheapModal({
  open,
  pickupName,
  destinationName,
  isDirect = false,
  groups,
  onClose,
}: RideCheapModalProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 sm:items-center sm:justify-end">
      <div className="flex max-h-[85vh] w-full flex-col rounded-t-3xl bg-white p-5 shadow-xl sm:h-full sm:max-h-none sm:max-w-md sm:rounded-none sm:border-l sm:border-slate-200">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <h2 className="text-base font-bold text-slate-900">Ride Categories</h2>
            <p className="text-xs text-slate-500">
              {isDirect ? "Door-to-door" : "Last-mile transfer"}:{" "}
              {pickupName.split(" (")[0]} → {destinationName.split(" (")[0]}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close RideCheap drawer"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-3 flex-1 space-y-3 overflow-y-auto">
          {groups.length === 0 && (
            <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
              No local Bike, Auto, or Cab transfer needed for this direct corridor.
            </div>
          )}
          {groups.map((group) => (
            <div
              key={group.vehicle_type}
              className={`rounded-2xl border p-4 ${
                group.is_cheapest ? "border-green-600 bg-white" : "border-slate-200 bg-white"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100">
                    <CategoryIcon type={group.vehicle_type} />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-slate-900">
                        {group.category_name}
                      </span>
                      {group.is_cheapest && (
                        <span className="rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-semibold text-green-800">
                          Cheapest
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-xs text-slate-500">
                      {group.duration_range_min[0]}–{group.duration_range_min[1]} min ·{" "}
                      {group.distance_km} km
                    </div>
                  </div>
                </div>

                <div className="text-right">
                  <div className="text-base font-bold text-slate-900">
                    {formatCostRange(group.fare_range_inr)}
                  </div>
                  <div className="text-[10px] text-slate-400">Across apps</div>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap gap-1.5">
                {group.provider_links.map((link) => (
                  <a
                    key={link.provider}
                    href={link.deep_link_uri}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] font-semibold text-slate-800 hover:border-green-600 hover:bg-green-50 hover:text-green-800"
                  >
                    {link.provider} · ₹{Math.round(link.estimated_fare_inr)}
                    <ExternalLink className="h-3 w-3" />
                  </a>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
