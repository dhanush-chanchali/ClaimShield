import React from "react";
import { motion } from "framer-motion";
import { ChevronRight, TriangleAlert } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { formatInr } from "../../lib/format";
import { AdmissionBudget, PreAdmissionPlan } from "../../types";

interface Props {
  plan: PreAdmissionPlan;
  budget: AdmissionBudget;
  days: number;
  roomRate: number;
  totalBill: number | null;
}

const STATUS_TONES = {
  WITHIN_LIMIT: "tone-ok",
  NEAR_LIMIT: "tone-warn",
  OVER_LIMIT: "tone-bad",
};

export const BudgetCard: React.FC<Props> = ({ plan, budget, days, roomRate, totalBill }) => {
  const { t } = useLanguage();
  const cap = plan.max_room_rent_per_day;
  const {
    total_bill: total,
    estimated_insurer_payout: insurerPays,
    estimated_out_of_pocket: youPay,
    margin_status: status,
  } = budget;

  const figures = [
    {
      id: "safe-room",
      label: t.planner.safeRoom,
      value:
        cap !== null
          ? t.planner.perDay(formatInr(cap))
          : plan.room_category
          ? t.plan.room_category[plan.room_category]
          : t.planner.notInPdf,
      note:
        budget.safe_room_total === null
          ? plan.room_category
            ? ""
            : t.planner.noRoomLimit
          : t.planner.safeRoomTotal(formatInr(budget.safe_room_total), t.planner.days(days)),
      tone: "text-ink",
    },
    {
      id: "insurer-pays",
      label: t.planner.insurerPays,
      value: formatInr(insurerPays),
      note: t.planner.ofBill(formatInr(total)),
      tone: "text-emerald-700 dark:text-emerald-400",
    },
    {
      id: "you-pay",
      label: t.planner.youPay,
      value: formatInr(youPay),
      note: t.planner.youPayShare(total > 0 ? Math.round((youPay / total) * 100) : 0),
      tone: youPay > 0 ? "text-rose-600 dark:text-rose-400" : "text-ink",
    },
  ];

  const steps = [
    { label: t.planner.calc.roomExcess, amount: budget.room_excess_total },
    { label: t.planner.calc.feeCut, amount: budget.associated_fee_deduction },
    { label: t.planner.calc.copay, amount: budget.copay_amount },
    { label: t.planner.calc.overLimit, amount: budget.over_payout_limit },
  ].filter((step) => step.amount > 0);

  const treatmentHasWait = plan.sub_limits_and_waiting.some(
    (w) => w.applies_to_procedure && w.code.endsWith("_wait")
  );

  return (
    <section aria-label={t.planner.budgetTitle} className="surface overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-4 sm:px-6">
        <h3 className="text-base font-semibold tracking-tight text-ink">{t.planner.budgetTitle}</h3>
        {status && (
          <span role="status" data-status={status} className={`badge ${STATUS_TONES[status]}`}>
            {status === "OVER_LIMIT" && <TriangleAlert className="h-3 w-3" />}
            {budget.proportionate_deduction_applies
              ? t.planner.penaltyActive
              : t.planner.status[status]}
          </span>
        )}
      </div>

      <dl className="grid gap-px border-y border-line bg-line sm:grid-cols-3">
        {figures.map(({ id, label, value, note, tone }) => (
          <div key={id} className="bg-card px-5 py-4 sm:px-6 sm:py-5">
            <dt className="text-xs font-medium text-muted">{label}</dt>
            <dd
              data-planner={id}
              className={`mt-1.5 text-2xl font-semibold tabular-nums tracking-tight transition-colors ${tone}`}
            >
              {value}
            </dd>
            <dd className="mt-1 text-xs tabular-nums text-muted">{note}</dd>
          </div>
        ))}
      </dl>

      <div className="space-y-4 px-5 py-5 sm:px-6">
        {budget.usage_percent !== null && (
          <MarginBar
            percent={budget.usage_percent}
            caption={
              budget.margin_driver === "ROOM"
                ? t.planner.roomUsage(budget.usage_percent)
                : t.planner.billUsage(budget.usage_percent)
            }
          />
        )}

        {treatmentHasWait && (
          <p className="tone-warn rounded-xl border px-3.5 py-2.5 text-xs font-medium">
            {t.planner.waitingCaveat}
          </p>
        )}
        {totalBill !== null && totalBill < roomRate * days && (
          <p className="text-xs font-medium text-amber-700 dark:text-amber-400">
            {t.planner.billBelowRoom}
          </p>
        )}

        <div className="space-y-1 text-xs tabular-nums leading-relaxed text-muted">
          {budget.policy_year_margin !== null && (
            <p className="text-ink">{t.planner.coverLeft(formatInr(budget.policy_year_margin))}</p>
          )}
          {plan.icu_cap_per_day !== null && (
            <p className="text-ink">{t.planner.icuLimit(formatInr(plan.icu_cap_per_day))}</p>
          )}
          <p>{t.planner.assumption(plan.associated_fee_percent)}</p>
        </div>

        <details className="group text-xs">
          <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 font-medium text-muted hover:text-ink [&::-webkit-details-marker]:hidden">
            <ChevronRight className="h-3.5 w-3.5 transition-transform duration-200 group-open:rotate-90" />
            {t.planner.calculation}
          </summary>
          <dl className="mt-3 max-w-md rounded-xl border border-line tabular-nums">
            <CalcRow label={t.planner.calc.total} value={formatInr(total)} />
            {steps.map(({ label, amount }) => (
              <CalcRow key={label} label={label} value={`−${formatInr(amount)}`} />
            ))}
            <div className="flex justify-between gap-4 border-t border-line px-3.5 py-2.5 font-semibold text-ink">
              <dt>{t.planner.calc.insurer}</dt>
              <dd>{formatInr(insurerPays)}</dd>
            </div>
          </dl>
        </details>
      </div>
    </section>
  );
};

const CalcRow: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="flex justify-between gap-4 px-3.5 py-2">
    <dt className="text-muted">{label}</dt>
    <dd className="whitespace-nowrap font-medium text-ink">{value}</dd>
  </div>
);

/** The bar runs from 0 to 200% of the limit, so the limit sits in the middle. */
const MarginBar: React.FC<{ percent: number; caption: string }> = ({ percent, caption }) => {
  const { t } = useLanguage();
  return (
    <div>
      <p className="text-xs font-medium tabular-nums text-ink">{caption}</p>
      <div aria-hidden="true" className="relative mt-2.5 pb-5">
        <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full">
          <span className="w-[45%] bg-emerald-500" />
          <span className="w-[5%] bg-amber-500" />
          <span className="flex-1 bg-rose-500" />
        </div>
        <motion.span
          initial={false}
          animate={{ left: `${Math.min(200, percent) / 2}%` }}
          transition={{ type: "spring", stiffness: 420, damping: 38 }}
          className="absolute -top-1 -ml-[9px] h-[18px] w-[18px] rounded-full border-[3px] border-ink bg-card shadow-raised"
        />
        <span className="absolute bottom-0 left-0 text-2xs text-muted">
          {t.planner.status.WITHIN_LIMIT}
        </span>
        <span className="absolute bottom-0 left-1/2 -translate-x-1/2 text-2xs font-semibold text-ink">
          {t.planner.limitMark}
        </span>
        <span className="absolute bottom-0 right-0 text-2xs text-muted">
          {t.planner.status.OVER_LIMIT}
        </span>
      </div>
    </div>
  );
};
