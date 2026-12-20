import { useEffect, useRef, useState } from "react";
import { searchPlaces } from "../lib/api";
import type { PlacePoint } from "../types/api";

interface PlaceInputProps {
  id: string;
  label: string;
  placeholder: string;
  value: PlacePoint | null;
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
  const [text, setText] = useState(value?.name ?? "");
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState<PlacePoint[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchError, setSearchError] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const listboxId = `${id}-listbox`;

  useEffect(() => {
    setText(value?.name ?? "");
  }, [value?.name]);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
        setText(value?.name ?? "");
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [value?.name]);

  useEffect(() => {
    if (!open) return;
    const trimmed = text.trim();
    const isPinnedLabel = value?.id === "CUSTOM" && trimmed.startsWith("Pinned (");
    const query =
      (value && trimmed === value.name && value.id !== "CUSTOM") || isPinnedLabel ? "" : trimmed;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      setSearchError(false);
      searchPlaces(query, biasLocation ?? undefined, controller.signal)
        .then((res) => {
          setResults(res.results);
          setActiveIndex(-1);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setResults([]);
          setSearchError(true);
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setLoading(false);
          }
        });
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [text, open, value?.name, value?.id, biasLocation]);

  const selectPlace = (place: PlacePoint) => {
    onSelect(place);
    setText(place.name);
    setOpen(false);
    setActiveIndex(-1);
  };

  return (
    <div
      ref={wrapRef}
      className="relative flex items-center px-2.5 py-1.5 sm:px-3"
      onBlur={(e) => {
        if (!wrapRef.current?.contains(e.relatedTarget as Node | null)) {
          setOpen(false);
          setText(value?.name ?? "");
        }
      }}
    >
      <label htmlFor={id} className="w-9 shrink-0 text-[10px] font-medium text-slate-600 sm:w-11 sm:text-[11px]">
        {label}
      </label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-autocomplete="list"
        aria-activedescendant={activeIndex >= 0 ? `${id}-opt-${activeIndex}` : undefined}
        value={text}
        placeholder={placeholder}
        autoComplete="off"
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            setOpen(false);
            setText(value?.name ?? "");
          } else if (e.key === "ArrowDown" && results.length > 0) {
            e.preventDefault();
            setOpen(true);
            setActiveIndex((prev) => (prev + 1) % results.length);
          } else if (e.key === "ArrowUp" && results.length > 0) {
            e.preventDefault();
            setActiveIndex((prev) => (prev <= 0 ? results.length - 1 : prev - 1));
          } else if (e.key === "Enter" && !loading && results.length > 0) {
            e.preventDefault();
            selectPlace(results[activeIndex >= 0 ? activeIndex : 0]);
          }
        }}
        className="min-w-0 w-full bg-transparent text-xs font-semibold text-slate-900 placeholder:font-normal placeholder:text-slate-500 focus:outline-none sm:text-sm"
      />

      {open && (
        <div
          id={listboxId}
          role="listbox"
          className="absolute top-full left-0 right-0 z-40 mt-1 max-h-56 overflow-y-auto rounded-xl border border-slate-200 bg-white py-1 shadow-lg"
        >
          {loading && (
            <div className="px-3 py-2 text-[11px] text-slate-600">Searching places…</div>
          )}
          {!loading && searchError && (
            <div role="alert" className="px-3 py-2 text-[11px] text-red-700">
              Could not search places right now. Try again.
            </div>
          )}
          {!loading && !searchError && results.length === 0 && (
            <div className="px-3 py-2 text-[11px] text-slate-600">
              Type any city, junction, metro, or landmark…
            </div>
          )}
          {results.map((place, idx) => (
            <button
              key={`${place.id}-${place.lat}-${place.lon}-${idx}`}
              id={`${id}-opt-${idx}`}
              type="button"
              role="option"
              aria-selected={idx === activeIndex}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => selectPlace(place)}
              className={`flex w-full flex-col px-3 py-2 text-left hover:bg-green-50 ${
                idx === activeIndex ? "bg-green-50" : ""
              }`}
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
