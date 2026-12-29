import React, { useState } from "react";
import { CircleHelp, Clock } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { fillPlanText } from "../../i18n/planText";
import { compactCitation } from "../../lib/format";
import { PreAdmissionPlan } from "../../types";
import { PolicyWording } from "./Citation";

/** Waiting periods and sub-limits as pills, then whatever the policy leaves unsaid. */
export const WarningStrip: React.FC<{ plan: PreAdmissionPlan }> = ({ plan }) => {
  const { t } = useLanguage();
  const [open, setOpen] = useState<number | null>(null);
  const warnings = plan.sub_limits_and_waiting;
  const templates = t.plan.warnings as Record<string, string>;
  const unsaid = t.plan.not_stated as Record<string, string>;

  if (warnings.length === 0 && plan.not_stated.length === 0) return null;
  const shown = open === null ? undefined : warnings[open];

  return (
    <section className="surface space-y-4 px-5 py-4">
      {warnings.length > 0 && (
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
            <Clock className="h-4 w-4 text-amber-600 dark:text-amber-400" />
            {t.planner.warningsTitle}
          </h3>
          <ul className="mt-3 flex flex-wrap gap-2">
            {warnings.map((warning, index) => {
              const text = fillPlanText(templates[warning.code], warning.params, t);
              const tag = compactCitation(warning.citation.tag);
              return (
                <li key={`${warning.code}-${index}`}>
                  <button
                    type="button"
                    aria-expanded={open === index}
                    title={tag}
                    onClick={() => setOpen(open === index ? null : index)}
                    className={`rounded-full border px-3 py-1 text-left text-xs font-medium tabular-nums transition-shadow hover:shadow-control ${
                      warning.applies_to_procedure ? "tone-bad" : "tone-warn"
                    }`}
                  >
                    {text}
                    {warning.applies_to_procedure && (
                      <span className="font-semibold"> · {t.planner.affectsYou}</span>
                    )}
                    <span className="opacity-75"> · {tag}</span>
                  </button>
                </li>
              );
            })}
          </ul>
          {shown && <PolicyWording citation={shown.citation} />}
        </div>
      )}
      {plan.not_stated.length > 0 && (
        <div className="flex gap-2 text-xs leading-relaxed">
          <CircleHelp className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
          <p className="text-muted">
            <span className="font-semibold text-ink">{t.planner.notStatedTitle}</span>{" "}
            {plan.not_stated.map(({ code }) => unsaid[code]).join(" · ")}
          </p>
        </div>
      )}
    </section>
  );
};
