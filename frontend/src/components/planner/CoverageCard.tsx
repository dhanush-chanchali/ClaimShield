import React, { useState } from "react";
import { Check, X } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { PlanCitation } from "../../types";
import { CitationChip, PolicyWording } from "./Citation";

export interface CoverageRow {
  code: string;
  title: string;
  detail: string;
  /** The limit that applies, on the covered side. */
  note?: string;
  citation: PlanCitation;
}

interface Props {
  tone: "covered" | "excluded";
  title: string;
  rows: CoverageRow[];
}

const STYLES = {
  covered: { tone: "tone-ok", icon: Check, solid: "bg-emerald-600" },
  excluded: { tone: "tone-bad", icon: X, solid: "bg-rose-600" },
};

export const CoverageCard: React.FC<Props> = ({ tone, title, rows }) => {
  const { t } = useLanguage();
  const [open, setOpen] = useState<string | null>(null);
  const { tone: toneClass, icon: Icon, solid } = STYLES[tone];

  return (
    <section className="surface overflow-hidden">
      <div className={`flex items-center gap-2.5 border-b px-5 py-3.5 ${toneClass}`}>
        <span
          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-white ${solid}`}
        >
          <Icon className="h-3.5 w-3.5" strokeWidth={3} />
        </span>
        <h3 className="text-sm font-semibold">{title}</h3>
        <span className="ml-auto text-xs font-semibold tabular-nums">{rows.length}</span>
      </div>
      {rows.length === 0 && (
        <p className="px-5 py-4 text-xs text-muted">{t.planner.nothingFound}</p>
      )}
      <ul className="divide-y divide-line px-5">
        {rows.map(({ code, title: name, detail, note, citation }) => (
          <li key={code} className="py-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="break-words text-sm font-medium text-ink">{name}</p>
                <p className="mt-0.5 text-xs text-muted">{detail}</p>
                {note && <p className="mt-1 text-xs font-medium tabular-nums text-ink">{note}</p>}
              </div>
              <CitationChip
                citation={citation}
                item={name}
                open={open === code}
                onToggle={() => setOpen(open === code ? null : code)}
              />
            </div>
            {open === code && <PolicyWording citation={citation} />}
          </li>
        ))}
      </ul>
    </section>
  );
};
