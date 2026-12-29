import React from "react";
import { AnimatePresence, motion } from "framer-motion";
import { CircleHelp } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { fillPlanText } from "../../i18n/planText";
import { formatInr } from "../../lib/format";
import { AdmissionBudget, PreAdmissionPlan } from "../../types";
import { AdmissionChecklist } from "./AdmissionChecklist";
import { BudgetCard } from "./BudgetCard";
import { CoverageCard } from "./CoverageCard";
import { LimitsCard } from "./LimitsCard";
import { PolicyDocumentCard } from "./PolicyDocumentCard";
import { PlannerForm } from "./PlannerInputs";
import { RoomTrapAlert } from "./RoomTrapAlert";
import { WarningStrip } from "./WarningStrip";

interface Props {
  plan: PreAdmissionPlan;
  budget: AdmissionBudget;
  /** Current slider and field values, which may be newer than the plan. */
  form: PlannerForm;
  onPickSum: (sumInsured: number) => void;
}

const Reveal: React.FC<{ order: number; children: React.ReactNode }> = ({ order, children }) => (
  <motion.div
    initial={{ opacity: 0, y: 14 }}
    animate={{ opacity: 1, y: 0 }}
    transition={{ duration: 0.35, delay: order * 0.06, ease: [0.22, 1, 0.36, 1] }}
  >
    {children}
  </motion.div>
);

export const PlanResults: React.FC<Props> = ({ plan, budget, form, onPickSum }) => {
  const { t } = useLanguage();
  const cap = plan.max_room_rent_per_day;

  const coveredText = t.plan.covered as Record<string, { title: string; detail: string }>;
  const noteText = t.plan.notes as Record<string, string>;
  const excludedText = t.plan.not_covered as Record<string, { title: string; reason: string }>;

  return (
    <div className="space-y-5">
      <Reveal order={0}>
        {plan.needs_sum_insured ? (
          <section className="surface p-5 sm:p-6">
            <h3 className="text-base font-semibold tracking-tight text-ink">{t.planner.pickSum}</h3>
            <p className="mt-1.5 text-sm text-muted">
              {plan.sum_insured_options.length > 0
                ? t.planner.pickSumBody
                : t.planner.sumInsuredHint}
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              {plan.sum_insured_options.map((amount) => (
                <button
                  key={amount}
                  type="button"
                  onClick={() => onPickSum(amount)}
                  className="btn-secondary px-4 py-2.5 text-sm tabular-nums"
                >
                  {formatInr(amount)}
                </button>
              ))}
            </div>
          </section>
        ) : (
          <BudgetCard
            plan={plan}
            budget={budget}
            days={form.days}
            roomRate={form.roomRate}
            totalBill={form.totalBill}
          />
        )}
      </Reveal>

      {(plan.security_flag || plan.unreadable_pages.length > 0) && (
        <div className="tone-warn space-y-1 rounded-2xl border px-4 py-3 text-xs font-medium">
          {plan.security_flag && <p>{t.planner.injectionNote}</p>}
          {plan.unreadable_pages.length > 0 && (
            <p>{t.planner.unreadableNote(plan.unreadable_pages.join(", "))}</p>
          )}
        </div>
      )}

      <Reveal order={1}>
        <LimitsCard plan={plan} />
      </Reveal>

      <AnimatePresence initial={false}>
        {cap !== null && budget.excess_room_per_day > 0 && (
          <motion.div
            key="trap"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <RoomTrapAlert budget={budget} days={form.days} roomRate={form.roomRate} cap={cap} />
          </motion.div>
        )}
      </AnimatePresence>

      {plan.refusal_note && plan.planned_procedure && (
        <Reveal order={1}>
          <p
            role="status"
            className="tone-warn flex gap-3 rounded-2xl border px-4 py-3.5 text-sm leading-relaxed"
          >
            <CircleHelp className="mt-0.5 h-5 w-5 shrink-0" />
            <span className="min-w-0 break-words">
              {fillPlanText(
                plan.procedure_excluded ? t.plan.excluded : t.plan.refusal,
                { procedure: plan.planned_procedure },
                t
              )}
            </span>
          </p>
        </Reveal>
      )}

      <Reveal order={2}>
        <div className="grid items-start gap-5 md:grid-cols-2">
          <CoverageCard
            tone="covered"
            title={t.planner.coveredTitle}
            rows={plan.covered_items.map(({ code, note_code, params, citation }) => ({
              code,
              title: coveredText[code].title,
              detail: coveredText[code].detail,
              note: fillPlanText(noteText[note_code], params, t),
              citation,
            }))}
          />
          <CoverageCard
            tone="excluded"
            title={t.planner.notCoveredTitle}
            rows={plan.not_covered_items.map(({ code, params, citation }) => ({
              code,
              title: fillPlanText(excludedText[code].title, params, t),
              detail: fillPlanText(excludedText[code].reason, params, t),
              citation,
            }))}
          />
        </div>
      </Reveal>

      <Reveal order={3}>
        <WarningStrip plan={plan} />
      </Reveal>
      <Reveal order={4}>
        <AdmissionChecklist items={plan.pre_admission_checklist} />
      </Reveal>
      <Reveal order={5}>
        <PolicyDocumentCard plan={plan} />
      </Reveal>
    </div>
  );
};
