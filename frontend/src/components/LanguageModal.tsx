import { useEffect } from "react";
import { Check, X } from "lucide-react";
import { LANGUAGES, useI18n, type LangCode } from "../lib/i18n";

interface LanguageModalProps {
  open: boolean;
  onClose: () => void;
}

export function LanguageModal({ open, onClose }: LanguageModalProps) {
  const { lang, setLang, t } = useI18n();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSelect = (code: LangCode) => {
    setLang(code);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 p-3 sm:items-center"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t.chooseLanguage}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-4 shadow-xl"
      >
        <div className="mb-3 flex items-start justify-between gap-2 border-b border-slate-100 pb-2.5">
          <div>
            <h2 className="text-sm font-bold text-slate-900">{t.chooseLanguage}</h2>
            <p className="mt-0.5 text-[11px] text-slate-500">{t.languageSubtitle}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close language picker"
            className="flex h-7 w-7 items-center justify-center rounded-full text-slate-500 hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2">
          {LANGUAGES.map((opt) => {
            const active = lang === opt.code;
            return (
              <button
                key={opt.code}
                type="button"
                aria-pressed={active}
                onClick={() => handleSelect(opt.code)}
                className={`flex items-center justify-between rounded-xl border px-3 py-2.5 text-left transition ${
                  active
                    ? "border-green-600 bg-green-50 text-green-800"
                    : "border-slate-200 bg-white text-slate-800 hover:bg-slate-50"
                }`}
              >
                <div className="min-w-0">
                  <div className="truncate text-xs font-bold">{opt.nativeName}</div>
                  <div className="text-[10px] text-slate-500">{opt.englishName}</div>
                </div>
                {active && <Check className="h-4 w-4 shrink-0 text-green-600" />}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
