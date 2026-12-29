import React from "react";
import { useCountUp } from "../../hooks/useCountUp";
import { useLanguage } from "../../i18n/LanguageContext";
import { labelFor } from "../../i18n/translations";
import { formatInr, humanize } from "../../lib/format";
import { FullBillAuditResponse } from "../../types";
import { ReadinessGauge } from "../ReadinessGauge";
import { SplitBar } from "../ui/SplitBar";

const CountUpInr: React.FC<{ value: number }> = ({ value }) => <>{formatInr(useCountUp(value))}</>;

interface Props {
  result: FullBillAuditResponse;
  atRiskCount: number;
}

export const KpiCards: React.FC<Props> = ({ result, atRiskCount }) => {
  const { t } = useLanguage();
  const {
    total_billed_inr: billed,
    net_payable_inr: covered,
    total_disallowed_inr: atRisk,
  } = result;
  const coveredPct = billed > 0 ? Math.round((covered / billed) * 100) : 0;

  const amounts = [
    {
      id: "billed",
      label: t.kpi.billed,
      value: billed,
      note: t.kpi.billedNote(result.line_items.length),
      tone: "text-ink",
    },
    {
      id: "covered",
      label: t.kpi.covered,
      value: covered,
      note: t.kpi.coveredNote(coveredPct),
      tone: "text-emerald-700 dark:text-emerald-400",
      dot: "bg-emerald-500",
    },
    {
      id: "at-risk",
      label: t.kpi.atRisk,
      value: atRisk,
      note: t.kpi.atRiskNote(atRiskCount),
      tone: "text-rose-600 dark:text-rose-400",
      dot: "bg-rose-500",
    },
  ];

  return (
    <div className="surface overflow-hidden">
      <div className="grid grid-cols-2 gap-px bg-line lg:grid-cols-[1.25fr_1fr_1fr_1.1fr]">
        <div className="col-span-2 flex items-center gap-5 bg-card p-4 sm:col-span-1 sm:p-6">
          <ReadinessGauge score={result.claim_readiness_score} size={88} />
          <div>
            <p className="text-xs font-medium text-muted">{t.kpi.readiness}</p>
            <p className="mt-1.5 text-base font-semibold leading-snug tracking-tight text-ink">
              {labelFor(t.kpi.decisions, result.overall_decision) ??
                humanize(result.overall_decision)}
            </p>
          </div>
        </div>
        {amounts.map(({ id, label, value, note, tone, dot }) => (
          <div
            key={id}
            className={`flex flex-col justify-center bg-card p-4 sm:col-span-1 sm:p-6 ${
              id === "billed" ? "col-span-2" : ""
            }`}
          >
            <p className="flex items-center gap-2 text-xs font-medium text-muted">
              {dot && <span aria-hidden="true" className={`h-2 w-2 rounded-full ${dot}`} />}
              {label}
            </p>
            <p
              data-kpi={id}
              className={`mt-2 text-2xl font-semibold tabular-nums tracking-tight sm:text-3xl ${tone}`}
            >
              <CountUpInr value={value} />
            </p>
            <p className="mt-1 text-xs tabular-nums text-muted">{note}</p>
          </div>
        ))}
      </div>
      <SplitBar covered={covered} total={billed} className="h-1.5 rounded-none" />
    </div>
  );
};
