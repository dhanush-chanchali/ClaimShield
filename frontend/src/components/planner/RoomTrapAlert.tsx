import React from "react";
import { useLanguage } from "../../i18n/LanguageContext";
import { formatInr } from "../../lib/format";
import { AdmissionBudget } from "../../types";
import { AlertBanner } from "../ui/AlertBanner";

interface Props {
  budget: AdmissionBudget;
  days: number;
  roomRate: number;
  cap: number;
}

/** What the chosen room costs beyond its price, with the sum behind each figure. */
export const RoomTrapAlert: React.FC<Props> = ({ budget, days, roomRate, cap }) => {
  const { t } = useLanguage();
  const rate = formatInr(roomRate);
  const limit = formatInr(cap);
  const excess = formatInr(budget.excess_room_per_day);
  const penalty = budget.proportionate_deduction_applies;

  const rows = [
    {
      label: t.planner.trapRoom,
      sum: `(${rate} − ${limit}) × ${days}`,
      result: formatInr(budget.room_excess_total),
    },
    ...(penalty
      ? [
          {
            label: t.planner.trapRate,
            sum: `${excess} ÷ ${rate}`,
            result: `${budget.deduction_percent}%`,
          },
          {
            label: t.planner.trapFees,
            sum: `${formatInr(budget.associated_fees)} × ${excess} ÷ ${rate}`,
            result: formatInr(budget.associated_fee_deduction),
          },
        ]
      : []),
  ];

  return (
    <AlertBanner alignTop title={t.planner.trapTitle}>
      <p className="text-sm leading-relaxed">
        {penalty
          ? t.planner.trapBody(rate, limit, String(Math.round(budget.deduction_percent)))
          : t.planner.trapBodyRoomOnly(rate, limit)}
      </p>
      <dl className="mt-3 tabular-nums">
        {rows.map(({ label, sum, result }) => (
          <div key={label} className="flex flex-wrap justify-between gap-x-4 py-1">
            <dt>{label}</dt>
            <dd className="ml-auto text-right">
              <span className="opacity-80">{sum} = </span>
              <span className="font-semibold">{result}</span>
            </dd>
          </div>
        ))}
        <div className="mt-1 flex justify-between gap-4 border-t border-rose-500/30 pt-2 text-sm font-semibold">
          <dt>{t.planner.trapTotal}</dt>
          <dd data-planner="penalty">
            {formatInr(budget.room_excess_total + budget.associated_fee_deduction)}
          </dd>
        </div>
      </dl>
      <p className="mt-2 text-2xs opacity-80">
        {t.planner.checkedBy} <code>calc_proportionate_deduction</code>
      </p>
    </AlertBanner>
  );
};
