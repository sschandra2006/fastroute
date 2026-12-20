import { useEffect, useState } from "react";
import { ExternalLink, Navigation, X } from "lucide-react";
import { formatCostRange, formatDurationRange, sanitizeDeepLink } from "../lib/api";
import { getHopBookingLinks } from "../lib/bookingLinks";
import { useI18n } from "../lib/i18n";
import type { RouteOption } from "../types/api";

interface RouteDetailModalProps {
  route: RouteOption | null;
  focusedHopStep: number | null;
  onClose: () => void;
  onSelectHop: (step: number | null) => void;
  onStartNavigation: (routeId: string) => void;
  onOpenRideCategories: (routeId: string) => void;
}

function splitServiceNumber(name: string): { base: string; badgeNum: string | null } {
  const match = name.match(/^(.*?)\s*·\s*(#\S+)$/);
  if (!match) return { base: name, badgeNum: null };
  return { base: match[1], badgeNum: match[2] };
}

export function RouteDetailModal({
  route,
  focusedHopStep,
  onClose,
  onSelectHop,
  onStartNavigation,
  onOpenRideCategories,
}: RouteDetailModalProps) {
  const { t } = useI18n();
  const [copiedHint, setCopiedHint] = useState<string | null>(null);

  useEffect(() => {
    if (!route) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [route, onClose]);

  useEffect(() => {
    if (!copiedHint) return;
    const t = window.setTimeout(() => setCopiedHint(null), 2600);
    return () => window.clearTimeout(t);
  }, [copiedHint]);

  if (!route) return null;

  const cheapestGroup = route.drop_ridecheap_groups?.[0];
  const cheapestSafeHref = cheapestGroup?.provider_links[0]
    ? sanitizeDeepLink(cheapestGroup.provider_links[0].deep_link_uri)
    : null;
  const finalArriveWindow = route.hops[route.hops.length - 1]?.arrive_window;
  const { base: titleBase, badgeNum } = splitServiceNumber(route.name);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={route.name}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/45 p-0 sm:items-center sm:p-4"
    >
      <div className="flex max-h-[88vh] w-full flex-col overflow-hidden rounded-t-3xl bg-white shadow-2xl sm:max-w-lg sm:rounded-2xl">
        {/* Pop-out Header */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate text-base font-bold text-slate-900">{titleBase}</h2>
              {badgeNum && (
                <span className="shrink-0 rounded bg-blue-50 px-1.5 py-0.5 text-[11px] font-bold text-blue-800">
                  {badgeNum}
                </span>
              )}
              {route.badge && (
                <span className="rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-semibold text-green-800">
                  {route.badge === "Fastest" ? "Quickest" : route.badge}
                </span>
              )}
              {route.data_authenticity && (
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                  {route.data_authenticity}
                </span>
              )}
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span className="font-semibold text-slate-900">
                {formatCostRange(route.cost.cost_range_inr)}
              </span>
              <span>·</span>
              <span>{formatDurationRange(route.duration_range_min)}</span>
              {finalArriveWindow && (
                <>
                  <span>·</span>
                  <span>Reaching {finalArriveWindow}</span>
                </>
              )}
            </div>
            {(route.primary_mode === "train" || route.primary_mode === "mmts") && route.notes && (
              <div className="mt-1 text-[11px] text-slate-500">{route.notes}</div>
            )}
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close route details"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Scrollable Hop-by-Hop Details */}
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            <span>{t.routeHopsTitle}</span>
            <span>
              {Math.round(route.catch_probability * 100)}% {t.reliable}
            </span>
          </div>

          <div className="space-y-2.5">
            {route.hops.map((hop) => {
              const isFocused = focusedHopStep === hop.step_number;
              const hopLinks = getHopBookingLinks(hop);
              return (
                <div
                  key={hop.step_number}
                  role="button"
                  tabIndex={0}
                  aria-expanded={isFocused}
                  onClick={() => {
                    onSelectHop(isFocused ? null : hop.step_number);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelectHop(isFocused ? null : hop.step_number);
                    }
                  }}
                  className={`w-full cursor-pointer rounded-xl border p-3 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-green-600 ${
                    isFocused
                      ? "border-green-600 bg-green-50/40"
                      : "border-slate-200 bg-slate-50/50 hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                        <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-green-600 text-[10px] font-bold text-white">
                          {hop.from_code}
                        </span>
                        <span className="truncate">
                          {hop.from_name.split(" (")[0]} →{" "}
                          <span className="font-bold">{hop.to_code}</span>{" "}
                          {hop.to_name.split(" (")[0]}
                        </span>
                      </div>
                      <div className="mt-1 text-xs text-slate-600">{hop.bus_or_service}</div>
                    </div>

                    <div className="shrink-0 text-right">
                      <div className="text-xs font-bold text-slate-900">
                        {hop.duration_range_min[0]}–{hop.duration_range_min[1]} min
                      </div>
                      <div className="text-[11px] text-slate-500">{hop.distance_km} km</div>
                    </div>
                  </div>

                  <div className="mt-2 flex items-end justify-between gap-2 text-[11px]">
                    <div className="space-y-0.5 text-slate-600">
                      <div>
                        <span className="font-medium text-slate-500">{t.arrives}</span>{" "}
                        <span className="font-semibold text-slate-800">
                          {hop.depart_window || hop.depart_time}
                        </span>
                      </div>
                      <div>
                        <span className="font-medium text-slate-500">{t.reaches}</span>{" "}
                        <span className="font-semibold text-slate-800">
                          {hop.arrive_window || hop.arrive_time}
                        </span>
                      </div>
                    </div>
                    <span className="shrink-0 font-semibold text-slate-800">
                      {hop.mahalakshmi_waived
                        ? "₹0 (Mahalakshmi)"
                        : hop.fare_inr > 0
                          ? `₹${Math.round(hop.fare_inr)}`
                          : hop.mode === "walk"
                            ? "Free"
                            : "Included"}
                    </span>
                  </div>

                  {isFocused && hop.instructions && hop.instructions.length > 0 && (
                    <ul className="mt-2 space-y-1 border-t border-green-200/80 pt-2 text-[11px] text-slate-700">
                      {hop.instructions.slice(0, 4).map((step, idx) => (
                        <li key={idx} className="flex items-start gap-1.5">
                          <span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-green-600" />
                          <span>{step}</span>
                        </li>
                      ))}
                    </ul>
                  )}

                  {hopLinks.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-slate-200/70 pt-2">
                      {hopLinks.map((lnk) => {
                        const safe = sanitizeDeepLink(lnk.href);
                        if (!safe) return null;
                        const isPrimary =
                          lnk.provider === "irctc" ||
                          lnk.provider === "redbus" ||
                          lnk.provider === "blablacar" ||
                          lnk.provider === "flights";
                        return (
                          <a
                            key={lnk.label}
                            href={safe}
                            target="_blank"
                            rel="noopener noreferrer"
                            title={
                              lnk.autoFills
                                ? `Opens ${lnk.label} with From → To pre-filled`
                                : lnk.copyHint
                                  ? `Copies "${lnk.copyHint}" so you can paste it in the app`
                                  : undefined
                            }
                            onClick={(e) => {
                              e.stopPropagation();
                              if (lnk.copyHint && navigator.clipboard) {
                                void navigator.clipboard.writeText(lnk.copyHint).catch(() => {});
                                setCopiedHint(
                                  lnk.copyMessage ??
                                    `Copied "${lnk.copyHint}" — paste into booking search`,
                                );
                              }
                            }}
                            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                              isPrimary
                                ? "bg-green-600 text-white hover:bg-green-700"
                                : "border border-slate-200 bg-white text-slate-800 hover:border-green-600 hover:bg-green-50 hover:text-green-800"
                            }`}
                          >
                            {lnk.label}
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {copiedHint && (
            <div
              role="status"
              aria-live="polite"
              className="rounded-lg border border-green-200 bg-green-50 px-3 py-1.5 text-[11px] font-medium text-green-800"
            >
              {copiedHint}
            </div>
          )}

          {cheapestGroup && route.drop_stop_name && (
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-wide text-green-700">
                    {route.primary_mode === "ridecheap"
                      ? `Compare ride apps (${route.drop_stop_name.split(" (")[0]} → ${route.hops[route.hops.length - 1]?.to_name.split(" (")[0] ?? "Dest"})`
                      : route.drop_stop_id === route.hops[0]?.from_id
                        ? route.hops.length > 1
                          ? `First-mile ride: ${route.drop_stop_name.split(" (")[0]} → ${route.hops[0]?.to_name.split(" (")[0] ?? "Hub"}`
                          : `Direct ride from ${route.drop_stop_name.split(" (")[0]}`
                        : `Last-mile ride from ${route.drop_stop_name.split(" (")[0]} → ${route.hops[route.hops.length - 1]?.to_name.split(" (")[0] ?? "Dest"}`}
                  </div>
                  <div className="text-xs font-semibold text-slate-900">
                    {cheapestGroup.category_name} ·{" "}
                    {formatCostRange(cheapestGroup.fare_range_inr)} ·{" "}
                    {cheapestGroup.duration_range_min[0]}–{cheapestGroup.duration_range_min[1]} min
                  </div>
                  <div className="text-[11px] text-slate-500">
                    {cheapestGroup.providers.join(" · ")}
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  {cheapestGroup.provider_links[0] && cheapestSafeHref && (
                    <a
                      href={cheapestSafeHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg bg-green-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-green-700"
                    >
                      Book {cheapestGroup.provider_links[0].provider.split(" ")[0]}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={() => onOpenRideCategories(route.id)}
                    className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    {t.all3Modes}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Pop-out Footer */}
        <div className="flex items-center gap-2.5 border-t border-slate-100 bg-white px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="flex-1 rounded-xl border border-slate-200 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {t.backToList}
          </button>
          <button
            type="button"
            onClick={() => {
              onStartNavigation(route.id);
              onClose();
            }}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-green-600 py-2.5 text-xs font-bold text-white hover:bg-green-700"
          >
            <Navigation className="h-3.5 w-3.5" /> {t.startNavigation}
          </button>
        </div>
      </div>
    </div>
  );
}
