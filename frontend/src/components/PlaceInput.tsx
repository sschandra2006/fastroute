import { useEffect, useRef, useState } from "react";
import { searchPlaces } from "../lib/api";
import type { PlacePoint } from "../types/api";

interface PlaceInputProps {
  id: string;
  label: string;
  placeholder: string;
  value: PlacePoint;
  biasLocation?: { lat: number; lon: number } | null;
  onSelect: (place: PlacePoint) => void;
}

export function PlaceInput({
  id,
  label,
  placeholder,
  value,
  biasLocation,
  onSelect,
}: PlaceInputProps) {
  const [text, setText] = useState(value.name);
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState<PlacePoint[]>([]);
  const [loading, setLoading] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setText(value.name);
  }, [value.name]);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  useEffect(() => {
    if (!open) return;
    const trimmed = text.trim();
    const query = trimmed === value.name && value.id !== "CUSTOM" ? "" : trimmed;
    const timer = window.setTimeout(() => {
      setLoading(true);
      searchPlaces(query, biasLocation ?? undefined)
        .then((res) => setResults(res.results))
        .catch(() => setResults([]))
        .finally(() => setLoading(false));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [text, open, value.name, value.id, biasLocation]);

  return (
    <div ref={wrapRef} className="relative flex items-center px-3 py-1.5">
      <label htmlFor={id} className="w-11 shrink-0 text-[11px] font-medium text-slate-400">
        {label}
      </label>
      <input
        id={id}
        type="text"
        value={text}
        placeholder={placeholder}
        autoComplete="off"
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && results.length > 0) {
            e.preventDefault();
            const picked = results[0];
            onSelect(picked);
            setText(picked.name);
            setOpen(false);
          }
        }}
        className="w-full bg-transparent text-xs font-semibold text-slate-900 placeholder:font-normal placeholder:text-slate-400 focus:outline-none sm:text-sm"
      />

      {open && (
        <div className="absolute top-full left-0 right-0 z-40 mt-1 max-h-56 overflow-y-auto rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
          {loading && (
            <div className="px-3 py-2 text-[11px] text-slate-400">Searching places…</div>
          )}
          {!loading && results.length === 0 && (
            <div className="px-3 py-2 text-[11px] text-slate-400">
              Type any city, junction, metro, or landmark…
            </div>
          )}
          {results.map((place, idx) => (
            <button
              key={`${place.id}-${place.lat}-${place.lon}-${idx}`}
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                onSelect(place);
                setText(place.name);
                setOpen(false);
              }}
              className="flex w-full flex-col px-3 py-2 text-left hover:bg-green-50"
            >
              <div className="flex items-center gap-1.5">
                <span className="text-xs font-semibold text-slate-900">{place.name}</span>
                {text.trim().length >= 2 &&
                  place.name.toLowerCase() === text.trim().toLowerCase() && (
                    <span className="rounded bg-green-100 px-1 py-0.5 text-[9px] font-semibold text-green-800">
                      Exact
                    </span>
                  )}
              </div>
              {place.address && (
                <span className="truncate text-[10px] text-slate-500">{place.address}</span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
