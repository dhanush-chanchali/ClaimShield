import React, { useEffect, useState } from "react";
import { Check, ClipboardCheck } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { fillPlanText } from "../../i18n/planText";
import { PlanItem } from "../../types";
import { CitationChip, PolicyWording } from "./Citation";

const STORAGE_KEY = "claimshield-admission-checklist";

function readTicks(): string[] {
  try {
    const saved: unknown = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "[]");
    return Array.isArray(saved) ? saved.filter((code) => typeof code === "string") : [];
  } catch {
    return [];
  }
}

/** Ticks are kept in this browser, so the list survives a reload on the way to the hospital. */
export const AdmissionChecklist: React.FC<{ items: PlanItem[] }> = ({ items }) => {
  const { t } = useLanguage();
  const [ticked, setTicked] = useState<string[]>(readTicks);
  const [open, setOpen] = useState<string | null>(null);
  const templates = t.plan.checklist as Record<string, string>;
  const done = items.filter(({ code }) => ticked.includes(code)).length;

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(ticked));
    } catch {
      // Storage can be blocked; the ticks still work for this visit.
    }
  }, [ticked]);

  return (
    <section className="surface overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-5 py-3.5">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
          <ClipboardCheck className="h-4 w-4 text-accent" />
          {t.planner.checklistTitle}
        </h3>
        <span role="status" className="ml-auto text-xs font-medium tabular-nums text-muted">
          {t.planner.checklistDone(done, items.length)}
        </span>
        {done > 0 && (
          <button
            type="button"
            onClick={() => setTicked([])}
            className="text-xs font-medium text-accent-strong hover:underline"
          >
            {t.planner.resetChecklist}
          </button>
        )}
      </div>
      <ul className="divide-y divide-line px-5">
        {items.map(({ code, params, citation }) => {
          const text = fillPlanText(templates[code], params, t);
          const checked = ticked.includes(code);
          return (
            <li key={code} className="py-3">
              <div className="flex items-start gap-3">
                <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
                  <span className="relative mt-0.5 h-5 w-5 shrink-0">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        setTicked((codes) =>
                          checked ? codes.filter((c) => c !== code) : [...codes, code]
                        )
                      }
                      className="peer block h-5 w-5 cursor-pointer appearance-none rounded-md border-2 border-muted/60 bg-card transition-colors checked:border-accent-strong checked:bg-accent-strong hover:border-accent-strong"
                    />
                    <Check
                      strokeWidth={3.5}
                      className="pointer-events-none absolute left-[3px] top-[3px] h-3.5 w-3.5 text-on-accent opacity-0 transition-opacity peer-checked:opacity-100"
                    />
                  </span>
                  <span
                    className={`text-sm leading-relaxed transition-colors ${
                      checked ? "text-muted line-through decoration-muted/60" : "text-ink"
                    }`}
                  >
                    {text}
                  </span>
                </label>
                {citation && (
                  <CitationChip
                    citation={citation}
                    item={text}
                    open={open === code}
                    onToggle={() => setOpen(open === code ? null : code)}
                  />
                )}
              </div>
              {citation && open === code && <PolicyWording citation={citation} />}
            </li>
          );
        })}
      </ul>
    </section>
  );
};
