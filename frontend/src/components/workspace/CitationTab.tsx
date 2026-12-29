import React from "react";
import { ChevronRight } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { clauseMeaning, serverText } from "../../i18n/serverText";
import { closeCut, compactCitation, formatInr, markCuts } from "../../lib/format";
import { AuditedLineItem, CitationItem } from "../../types";

interface Props {
  lineItem: AuditedLineItem | null;
  citations: CitationItem[];
  activeTag: string | null;
  onSelect: (tag: string) => void;
}

export const CitationTab: React.FC<Props> = ({ lineItem, citations, activeTag, onSelect }) => {
  const { lang, t } = useLanguage();
  const active = citations.find((c) => c.tag === activeTag) ?? null;
  const meaning = active && clauseMeaning(active.doc_id, active.section, lang);
  const description = lineItem && closeCut(serverText(lineItem.description, lang));

  // Translations are for reading; the bill and policy wording is the evidence, so keep it reachable.
  const originals = [
    ...(lineItem && lang !== "en" && description !== lineItem.description
      ? [{ label: t.inspector.originalBill, text: lineItem.description }]
      : []),
    ...(active?.excerpt && meaning
      ? [{ label: t.inspector.originalPolicy, text: markCuts(active.excerpt) }]
      : []),
  ];

  return (
    <div className="space-y-5">
      {lineItem && (
        <div>
          <p className="text-base font-semibold leading-snug tracking-tight text-ink">
            {description}
          </p>
          <p className="mt-1.5 text-xs leading-relaxed text-muted">
            {serverText(lineItem.reason, lang)}
          </p>
          <dl className="mt-4 rounded-xl border border-line text-xs tabular-nums">
            <div className="flex justify-between px-3.5 py-2">
              <dt className="text-muted">{t.table.billed}</dt>
              <dd className="font-medium text-ink">{formatInr(lineItem.billed_inr)}</dd>
            </div>
            <div className="flex justify-between px-3.5 pb-2">
              <dt className="text-muted">{t.queue.atRisk}</dt>
              <dd
                className={
                  lineItem.disallowed_inr > 0
                    ? "font-medium text-rose-700 dark:text-rose-400"
                    : "text-muted"
                }
              >
                −{formatInr(lineItem.disallowed_inr)}
              </dd>
            </div>
            <div className="flex items-baseline justify-between border-t border-line px-3.5 py-2.5 font-semibold text-ink">
              <dt>{t.table.covered}</dt>
              <dd className="text-base tracking-tight">{formatInr(lineItem.payable_inr)}</dd>
            </div>
          </dl>
          {lineItem.tool_used && (
            <p className="mt-2 text-2xs text-muted">
              {t.inspector.checkedBy}{" "}
              <code className="font-medium text-ink">{lineItem.tool_used}</code>
            </p>
          )}
        </div>
      )}

      {active ? (
        <figure className="overflow-hidden rounded-xl border border-line bg-canvas">
          <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5 text-xs">
            <span className="font-semibold tabular-nums text-accent-strong">
              {compactCitation(active.tag)}
            </span>
            <span className="tabular-nums text-muted">
              {t.inspector.match(Math.round(active.score * 100))}
            </span>
          </figcaption>
          <blockquote className="px-4 py-4 text-sm leading-relaxed text-ink">
            {meaning ?? (active.excerpt ? markCuts(active.excerpt) : t.inspector.noExcerpt)}
          </blockquote>
          <p className="break-all px-4 pb-3 text-2xs text-muted">
            {t.inspector.source} {active.doc_id}
          </p>
        </figure>
      ) : (
        <p className="text-xs text-muted">{t.inspector.selectItem}</p>
      )}

      {originals.length > 0 && (
        <details className="group text-xs text-muted">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium hover:text-ink [&::-webkit-details-marker]:hidden">
            <ChevronRight className="h-3.5 w-3.5 transition-transform duration-200 group-open:rotate-90" />
            {t.inspector.showOriginal}
          </summary>
          <dl className="mt-2 space-y-2 leading-relaxed">
            {originals.map(({ label, text }) => (
              <div key={label}>
                <dt className="font-semibold">{label}</dt>
                <dd lang="en" className="text-ink">
                  {text}
                </dd>
              </div>
            ))}
          </dl>
        </details>
      )}

      {citations.length > 1 && (
        <div>
          <p className="mb-2 text-xs font-semibold text-muted">{t.inspector.allClauses}</p>
          <div className="flex flex-wrap gap-1.5">
            {citations.map((citation) => (
              <button
                key={citation.tag}
                type="button"
                aria-pressed={citation.tag === activeTag}
                onClick={() => onSelect(citation.tag)}
                className={`badge tabular-nums transition-colors ${
                  citation.tag === activeTag
                    ? "tone-accent"
                    : "border-line text-muted hover:border-accent hover:text-ink"
                }`}
              >
                {compactCitation(citation.tag)}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
