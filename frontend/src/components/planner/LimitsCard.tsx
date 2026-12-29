import React, { useState } from "react";
import { FileCheck2 } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { formatInr } from "../../lib/format";
import { PlanCitation, PreAdmissionPlan } from "../../types";
import { CitationChip, PolicyWording } from "./Citation";

interface Row {
  id: string;
  label: string;
  /** Null when the PDF does not state it. */
  value: string | null;
  formula?: string;
  source: PlanCitation | null;
}

/** Each limit with the lines it was read from, so it can be checked against the PDF. */
export const LimitsCard: React.FC<{ plan: PreAdmissionPlan }> = ({ plan }) => {
  const { t } = useLanguage();
  const [open, setOpen] = useState<string | null>(null);
  const sum = plan.sum_insured_limit;

  /** "1% × ₹5,00,000 = ₹5,000" */
  const formula = (percent: number | null, atMost: number | null, result: number | null) => {
    if (percent === null) return undefined;
    const share = sum === null ? t.planner.ofSum(percent) : `${percent}% × ${formatInr(sum)}`;
    const rule = atMost === null ? share : t.planner.lowerOf(share, formatInr(atMost));
    return result === null ? rule : `${rule} = ${formatInr(result)}`;
  };

  const room = plan.max_room_rent_per_day;
  const category = plan.room_category ? t.plan.room_category[plan.room_category] : null;
  const roomRule =
    plan.room_cap_percent === null
      ? null
      : [
          t.planner.ofSum(plan.room_cap_percent),
          plan.room_cap_at_most === null ? "" : t.planner.atMost(formatInr(plan.room_cap_at_most)),
        ]
          .filter(Boolean)
          .join(", ");

  const rows: Row[] = [
    {
      id: "sum",
      label: t.planner.limitSum,
      value: sum === null ? null : formatInr(sum),
      formula: sum !== null && !plan.sum_insured_source ? t.planner.enteredByYou : undefined,
      source: plan.sum_insured_source,
    },
    {
      id: "room",
      label: t.planner.limitRoom,
      value:
        [room !== null ? formatInr(room) : roomRule, category].filter(Boolean).join(" · ") || null,
      formula: room === null ? undefined : formula(plan.room_cap_percent, plan.room_cap_at_most, room),
      source: plan.room_rent_source,
    },
    {
      id: "icu",
      label: t.planner.limitIcu,
      value:
        plan.icu_cap_per_day !== null
          ? formatInr(plan.icu_cap_per_day)
          : plan.icu_cap_percent !== null
          ? t.planner.ofSum(plan.icu_cap_percent)
          : plan.icu_source
          ? t.planner.noLimit
          : null,
      formula:
        plan.icu_cap_per_day === null
          ? undefined
          : formula(plan.icu_cap_percent, plan.icu_cap_at_most, plan.icu_cap_per_day),
      source: plan.icu_source,
    },
    {
      id: "copay",
      label: t.planner.limitCopay,
      value: plan.policy_copay_percent === null ? null : `${plan.policy_copay_percent}%`,
      source: plan.copay_source,
    },
    {
      id: "proportionate",
      label: t.planner.limitProportionate,
      value: plan.has_proportionate_clause ? t.planner.applies : null,
      source: plan.proportionate_source,
    },
  ];

  return (
    <section className="surface overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3.5">
        <h3 className="text-sm font-semibold text-ink">{t.planner.limitsTitle}</h3>
        <span className="badge tone-accent max-w-full">
          <FileCheck2 className="h-3 w-3 shrink-0" />
          <span className="truncate">{t.planner.extractedFrom(plan.filename)}</span>
        </span>
      </div>
      <dl className="divide-y divide-line px-5">
        {rows.map((row) => (
          <div key={row.id} className="py-3" data-limit={row.id}>
            <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
              <dt className="text-xs font-medium text-muted">{row.label}</dt>
              <dd className="ml-auto flex flex-wrap items-center justify-end gap-2 text-right">
                <span
                  className={
                    row.value === null
                      ? "text-xs text-muted"
                      : "text-sm font-semibold tabular-nums text-ink"
                  }
                >
                  {row.value ?? t.planner.notInPdf}
                </span>
                {row.source && (
                  <CitationChip
                    citation={row.source}
                    item={row.label}
                    open={open === row.id}
                    onToggle={() => setOpen(open === row.id ? null : row.id)}
                  />
                )}
              </dd>
            </div>
            {row.formula && <p className="mt-0.5 text-xs tabular-nums text-muted">{row.formula}</p>}
            {row.source && open === row.id && <PolicyWording citation={row.source} />}
          </div>
        ))}
      </dl>
      {category && room === null && plan.room_category !== "any_room" && (
        <p className="tone-warn border-t px-5 py-3 text-xs font-medium">
          {t.planner.categoryNote(category)}
        </p>
      )}
    </section>
  );
};
