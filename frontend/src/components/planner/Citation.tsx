import React from "react";
import { useLanguage } from "../../i18n/LanguageContext";
import { PlanCitation } from "../../types";

/** `p.6, L.18-19` */
export const lineTag = (c: { page: number; line_start: number; line_end: number }): string =>
  `p.${c.page}, L.${c.line_start}${c.line_end > c.line_start ? `–${c.line_end}` : ""}`;

/** A page-and-line chip that opens the policy's own words below it. */
export const CitationChip: React.FC<{
  citation: PlanCitation;
  item: string;
  open: boolean;
  onToggle: () => void;
}> = ({ citation, item, open, onToggle }) => {
  const { t } = useLanguage();
  const tag = lineTag(citation);
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={t.planner.showWording(tag, item)}
      onClick={onToggle}
      className={`badge shrink-0 tabular-nums transition-colors ${
        open ? "tone-accent" : "border-line bg-card text-accent-strong hover:border-accent"
      }`}
    >
      {tag}
    </button>
  );
};

/** Policy wording is evidence, so it is always shown in the policy's own language. */
export const PolicyWording: React.FC<{ citation: PlanCitation }> = ({ citation }) => {
  const { t } = useLanguage();
  return (
    <figure className="mt-2 rounded-lg border border-line bg-canvas px-3 py-2.5 text-xs">
      <figcaption className="font-semibold text-muted">{t.planner.wording}</figcaption>
      <blockquote lang="en" className="mt-1 whitespace-pre-line break-words leading-relaxed text-ink">
        {citation.quote}
      </blockquote>
    </figure>
  );
};
