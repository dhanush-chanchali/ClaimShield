import React, { useState } from "react";
import { ChevronRight, ScrollText } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { PreAdmissionPlan } from "../../types";

/** What the schedule says about this policy, then every clause, word for word. */
export const PolicyDocumentCard: React.FC<{ plan: PreAdmissionPlan }> = ({ plan }) => {
  const { t } = useLanguage();
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(false);
  const labels = t.plan.details as Record<string, string>;
  const needle = query.trim().toLowerCase();
  const clauses = needle
    ? plan.policy_clauses.filter((c) => c.text.toLowerCase().includes(needle))
    : plan.policy_clauses;

  return (
    <section className="surface overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3.5">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
          <ScrollText className="h-4 w-4 text-accent" />
          {t.planner.detailsTitle}
        </h3>
        <span className="text-xs tabular-nums text-muted">
          {t.planner.pagesRead(plan.page_count)}
        </span>
      </div>

      {plan.policy_details.length > 0 ? (
        <dl className="grid gap-x-6 gap-y-3 px-5 py-4 sm:grid-cols-2">
          {plan.policy_details.map((detail, index) => (
            <div key={`${detail.code}-${index}`} className="min-w-0">
              <dt className="text-2xs font-medium text-muted">
                {labels[detail.code] ?? detail.code} · p.{detail.page}
              </dt>
              <dd className="break-words text-sm font-medium text-ink">{detail.value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="px-5 py-4 text-xs text-muted">{t.planner.noDetails}</p>
      )}

      <details
        className="group border-t border-line"
        onToggle={(e) => setShown((e.target as HTMLDetailsElement).open)}
      >
        <summary className="flex cursor-pointer list-none items-center gap-1.5 px-5 py-3.5 text-xs font-semibold text-muted hover:text-ink [&::-webkit-details-marker]:hidden">
          <ChevronRight className="h-3.5 w-3.5 transition-transform duration-200 group-open:rotate-90" />
          {t.planner.fullText(plan.policy_clauses.length)}
        </summary>
        {/* Long policies have hundreds of clauses, so they are only drawn when asked for. */}
        {shown && (
          <div className="px-5 pb-4">
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t.planner.searchClauses}
              aria-label={t.planner.searchClauses}
              className="field w-full px-3.5 py-2 text-sm"
            />
            {clauses.length === 0 && (
              <p className="mt-3 text-xs text-muted">{t.planner.noMatch}</p>
            )}
            <ul lang="en" className="mt-3 max-h-[28rem] space-y-4 overflow-y-auto pr-1">
              {clauses.map((clause, index) => (
                <li key={`${clause.page}-${clause.ref}-${index}`}>
                  <p className="flex justify-between gap-3 text-xs font-semibold text-ink">
                    <span className="min-w-0 break-words">
                      {clause.ref ? `${clause.ref} · ` : ""}
                      {clause.title}
                    </span>
                    <span className="shrink-0 tabular-nums text-muted">
                      {t.planner.pageRange(clause.page, clause.end_page)}
                    </span>
                  </p>
                  <p className="mt-1 whitespace-pre-line break-words text-xs leading-relaxed text-muted">
                    {clause.text}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </details>
    </section>
  );
};
