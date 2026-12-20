import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { useI18n } from "../lib/i18n";

export type Meridiem = "AM" | "PM";

export function formatLocalDateStr(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function formatLocalIso(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${formatLocalDateStr(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatAutoColonTime(raw: string, prevValue: string): string {
  if (/^\d:\d{0,2}$/.test(raw)) {
    return raw;
  }
  const digits = raw.replace(/\D/g, "").slice(0, 4);
  if (digits.length === 0) return "";
  if (digits.length <= 2) {
    const deletingColon = prevValue.length === 3 && raw.length === 2;
    return digits.length === 2 && !deletingColon ? `${digits}:` : digits;
  }
  return `${digits.slice(0, 2)}:${digits.slice(2)}`;
}

export function parseTime12To24(raw: string, meridiem: Meridiem): string | null {
  const cleaned = raw.trim();
  const match = /^(\d{1,2})(?::(\d{1,2}))?$/.exec(cleaned);
  if (!match) return null;
  const h12 = Number(match[1]);
  const mins = match[2] !== undefined ? Number(match[2]) : 0;
  if (!Number.isInteger(h12) || !Number.isInteger(mins) || h12 < 1 || h12 > 12 || mins < 0 || mins > 59) {
    return null;
  }
  let h24 = h12 % 12;
  if (meridiem === "PM") h24 += 12;
  return `${String(h24).padStart(2, "0")}:${String(mins).padStart(2, "0")}`;
}

export function isoToDraftParts(
  iso: string,
  now: Date = new Date(),
): { date: string; timeText: string; meridiem: Meridiem } {
  const base = iso ? new Date(iso) : new Date(now.getTime() + 30 * 60000);
  const valid = Number.isNaN(base.getTime())
    ? new Date(now.getTime() + 30 * 60000)
    : base;
  const hours24 = valid.getHours();
  const mins = valid.getMinutes();
  const meridiem: Meridiem = hours24 >= 12 ? "PM" : "AM";
  const hours12 = hours24 % 12 === 0 ? 12 : hours24 % 12;
  return {
    date: formatLocalDateStr(valid),
    timeText: `${String(hours12).padStart(2, "0")}:${String(mins).padStart(2, "0")}`,
    meridiem,
  };
}

interface DepartModalProps {
  open: boolean;
  value: string;
  onApply: (isoOrEmpty: string) => void;
  onClose: () => void;
}

export function DepartModal({ open, value, onApply, onClose }: DepartModalProps) {
  const { t } = useI18n();
  const [todayStr, setTodayStr] = useState(() => formatLocalDateStr(new Date()));
  const [draftDate, setDraftDate] = useState("");
  const [draftTime, setDraftTime] = useState("");
  const [meridiem, setMeridiem] = useState<Meridiem>("AM");
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const now = new Date();
    setTodayStr(formatLocalDateStr(now));
    const parts = isoToDraftParts(value, now);
    setDraftDate(parts.date);
    setDraftTime(parts.timeText);
    setMeridiem(parts.meridiem);
    setValidationError(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, value, onClose]);

  if (!open) return null;

  const handleApply = () => {
    const t24 = parseTime12To24(draftTime, meridiem);
    if (!t24) {
      setValidationError("Enter a valid time in hh:mm format (e.g. 08:30).");
      return;
    }
    if (!draftDate || draftDate < todayStr) {
      setValidationError("Select today or a future date.");
      return;
    }
    const candidateIso = `${draftDate}T${t24}`;
    const candidateMs = new Date(candidateIso).getTime();
    if (Number.isNaN(candidateMs) || candidateMs < Date.now() - 60_000) {
      setValidationError("Selected time is in the past. Pick a future time or Leave Now.");
      return;
    }
    setValidationError(null);
    onApply(candidateIso);
    onClose();
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Departure time"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
    >
      <div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900">{t.planDeparture}</h2>
            <p className="text-[11px] text-slate-600">{t.departSubtitle}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close departure picker"
            className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <div>
            <label
              htmlFor="depart-date-input"
              className="mb-1 block text-[11px] font-semibold text-slate-600"
            >
              {t.dateLabel}
            </label>
            <input
              id="depart-date-input"
              type="date"
              min={todayStr}
              value={draftDate}
              onChange={(e) => {
                setDraftDate(e.target.value);
                setValidationError(null);
              }}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-900 focus:border-green-600 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="depart-time-input"
              className="mb-1 block text-[11px] font-semibold text-slate-600"
            >
              {t.timeLabel} (hh:mm)
            </label>
            <div className="flex items-center gap-1.5">
              <input
                id="depart-time-input"
                type="text"
                inputMode="numeric"
                maxLength={5}
                placeholder="08:30"
                value={draftTime}
                onChange={(e) => {
                  setDraftTime(formatAutoColonTime(e.target.value, draftTime));
                  setValidationError(null);
                }}
                className="w-full min-w-0 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs font-semibold text-slate-900 focus:border-green-600 focus:outline-none"
              />
              <div
                role="group"
                aria-label="AM or PM"
                className="flex shrink-0 overflow-hidden rounded-xl border border-slate-200 bg-slate-100 p-0.5 text-[11px] font-bold"
              >
                {(["AM", "PM"] as const).map((period) => {
                  const active = meridiem === period;
                  return (
                    <button
                      key={period}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        setMeridiem(period);
                        setValidationError(null);
                      }}
                      className={`rounded-lg px-2 py-1.5 transition ${
                        active
                          ? "bg-green-600 text-white shadow-xs"
                          : "text-slate-600 hover:text-slate-900"
                      }`}
                    >
                      {period}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>

        {validationError && (
          <div
            role="alert"
            className="mt-2 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-[11px] font-medium text-red-700"
          >
            {validationError}
          </div>
        )}

        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={() => {
              onApply("");
              onClose();
            }}
            className="flex-1 rounded-xl border border-slate-200 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {t.resetToNow}
          </button>
          <button
            type="button"
            onClick={handleApply}
            className="flex-1 rounded-xl bg-green-600 py-2 text-xs font-semibold text-white hover:bg-green-700"
          >
            {t.apply}
          </button>
        </div>
      </div>
    </div>
  );
}
