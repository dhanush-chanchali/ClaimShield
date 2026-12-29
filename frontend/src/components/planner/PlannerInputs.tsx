import React, { useId, useRef } from "react";
import { FileText, Sparkles } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { PROCEDURE_CHIPS, ProcedureChip, procedureName } from "../../i18n/planText";
import { formatInr } from "../../lib/format";
import { AdmissionBudget, PreAdmissionPlan } from "../../types";
import { PdfLinks } from "../ui/PdfLinks";
import { PdfSource, UploadCard } from "../workspace/UploadCard";
import { RangeField } from "./RangeField";

export interface PlannerForm {
  procedure: string;
  days: number;
  roomRate: number;
  /** Empty fields are null. */
  totalBill: number | null;
  sumInsured: number | null;
  copayPercent: number | null;
}

interface Props {
  form: PlannerForm;
  onChange: (change: Partial<PlannerForm>) => void;
  policy: PdfSource | null;
  samples: string[];
  onPolicyChange: (policy: PdfSource | null) => void;
  onUseSample: () => void;
  /** Read the policy again, with any change that has not been rendered yet. */
  onCheck: (change?: Partial<PlannerForm>) => void;
  loading: boolean;
  plan: PreAdmissionPlan | null;
  /** Null until there is a budget worth showing. */
  budget: AdmissionBudget | null;
}

const MAX_SUM = 100_000_000;

export const PlannerInputs: React.FC<Props> = ({
  form,
  onChange,
  policy,
  samples,
  onPolicyChange,
  onUseSample,
  onCheck,
  loading,
  plan,
  budget,
}) => {
  const { t } = useLanguage();
  const treatmentId = useId();
  const cap = plan?.max_room_rent_per_day ?? null;

  // These two change what is read from the policy, so apply them on leaving the field.
  const valueAtFocus = useRef<string | number | null>(null);
  const applyOnBlur = (field: "procedure" | "sumInsured") => ({
    onFocus: () => {
      valueAtFocus.current = form[field];
    },
    onBlur: () => {
      if (plan && form[field] !== valueAtFocus.current) onCheck();
    },
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onCheck();
      }}
      className="surface overflow-hidden"
    >
      <UploadCard
        compact
        title={t.planner.policyTitle}
        description={t.planner.policyDescription}
        hint={t.workspace.policyHint}
        icon={FileText}
        source={policy}
        samples={samples}
        onChange={onPolicyChange}
        underHeader={policy?.kind === "sample" && <PdfLinks source={policy} role="policy" />}
      />
      <div className="px-5 pb-5 sm:px-6">
        <button
          type="button"
          onClick={onUseSample}
          disabled={loading}
          className="btn-secondary w-full px-4 py-2.5 text-sm"
        >
          <Sparkles className="h-4 w-4 text-accent" />
          {t.planner.useSample}
        </button>
      </div>

      <div className="space-y-5 border-t border-line p-5 sm:p-6">
        <div>
          <label htmlFor={treatmentId} className="text-xs font-medium text-muted">
            {t.planner.treatment}
          </label>
          <input
            id={treatmentId}
            type="text"
            maxLength={80}
            value={procedureName(form.procedure, t)}
            placeholder={t.planner.treatmentPlaceholder}
            onChange={(e) => onChange({ procedure: e.target.value })}
            {...applyOnBlur("procedure")}
            className="field mt-1.5 w-full px-3.5 py-2.5 text-sm"
          />
          <div className="mt-2 flex flex-wrap gap-1.5">
            {(Object.keys(PROCEDURE_CHIPS) as ProcedureChip[]).map((key) => {
              const selected = form.procedure === PROCEDURE_CHIPS[key];
              return (
                <button
                  key={key}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => {
                    const procedure = selected ? "" : PROCEDURE_CHIPS[key];
                    onChange({ procedure });
                    if (plan) onCheck({ procedure });
                  }}
                  className={`badge py-1 transition-colors ${
                    selected
                      ? "tone-accent"
                      : "border-line text-muted hover:border-accent hover:text-ink"
                  }`}
                >
                  {t.planner.chips[key]}
                </button>
              );
            })}
          </div>
        </div>

        <RangeField
          label={t.planner.stay}
          value={form.days}
          display={t.planner.days(form.days)}
          min={1}
          max={14}
          step={1}
          onChange={(days) => onChange({ days })}
        />
        <RangeField
          label={t.planner.roomRate}
          value={form.roomRate}
          display={t.planner.perDay(formatInr(form.roomRate))}
          min={2000}
          max={Math.max(20000, Math.ceil(((cap ?? 0) * 1.5) / 500) * 500)}
          step={500}
          onChange={(roomRate) => onChange({ roomRate })}
          over={cap !== null && form.roomRate > cap}
          mark={cap !== null ? { value: cap, label: t.planner.capMark(formatInr(cap)) } : undefined}
        />
        {/* On small screens the results sit below, out of sight while dragging. */}
        {budget && (
          <dl className="grid grid-cols-2 gap-3 rounded-xl border border-line bg-canvas/60 px-3.5 py-2.5 tabular-nums lg:hidden">
            <div>
              <dt className="text-2xs text-muted">{t.planner.insurerPays}</dt>
              <dd className="text-base font-semibold text-emerald-700 dark:text-emerald-400">
                {formatInr(budget.estimated_insurer_payout)}
              </dd>
            </div>
            <div>
              <dt className="text-2xs text-muted">{t.planner.youPay}</dt>
              <dd
                className={`text-base font-semibold ${
                  budget.estimated_out_of_pocket > 0
                    ? "text-rose-600 dark:text-rose-400"
                    : "text-ink"
                }`}
              >
                {formatInr(budget.estimated_out_of_pocket)}
              </dd>
            </div>
          </dl>
        )}

        <NumberField
          label={t.planner.bill}
          hint={t.planner.billHint}
          prefix="₹"
          value={form.totalBill}
          max={MAX_SUM}
          onChange={(totalBill) => onChange({ totalBill })}
        />
        <div className="grid grid-cols-[1.5fr_1fr] gap-3">
          <NumberField
            label={t.planner.sumInsured}
            hint={t.planner.sumInsuredHint}
            prefix="₹"
            value={form.sumInsured}
            placeholder={plan?.sum_insured_limit ?? undefined}
            max={MAX_SUM}
            onChange={(sumInsured) => onChange({ sumInsured })}
            {...applyOnBlur("sumInsured")}
          />
          <NumberField
            label={t.planner.copay}
            hint={
              plan?.policy_copay_min_age && plan.policy_copay_percent
                ? t.planner.copayAgeHint(plan.policy_copay_percent, plan.policy_copay_min_age)
                : t.planner.copayHint
            }
            suffix="%"
            value={form.copayPercent}
            max={100}
            onChange={(copayPercent) => onChange({ copayPercent })}
          />
        </div>

        <div>
          <button
            type="submit"
            disabled={!policy || loading}
            className="btn-primary w-full px-6 py-3 text-sm"
          >
            {loading ? t.planner.checking : t.planner.check}
          </button>
          {!policy && (
            <p className="mt-2 text-center text-xs text-muted">{t.planner.needPolicy}</p>
          )}
        </div>
      </div>
    </form>
  );
};

/** Whole numbers with Indian digit grouping as you type. */
const NumberField: React.FC<{
  label: string;
  hint: string;
  prefix?: string;
  suffix?: string;
  value: number | null;
  placeholder?: number;
  max: number;
  onChange: (value: number | null) => void;
  onFocus?: () => void;
  onBlur?: () => void;
}> = ({ label, hint, prefix, suffix, value, placeholder, max, onChange, onFocus, onBlur }) => {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="text-xs font-medium text-muted">
        {label}
      </label>
      <div className="relative mt-1.5">
        {prefix && (
          <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-sm text-muted">
            {prefix}
          </span>
        )}
        <input
          id={id}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          aria-describedby={`${id}-hint`}
          value={value === null ? "" : value.toLocaleString("en-IN")}
          placeholder={placeholder?.toLocaleString("en-IN")}
          onFocus={onFocus}
          onBlur={onBlur}
          onChange={(e) => {
            const digits = e.target.value.replace(/\D/g, "");
            onChange(digits ? Math.min(max, Number(digits)) : null);
          }}
          className={`field w-full py-2.5 text-sm tabular-nums ${prefix ? "pl-7" : "pl-3.5"} ${
            suffix ? "pr-8" : "pr-3"
          }`}
        />
        {suffix && (
          <span className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-sm text-muted">
            {suffix}
          </span>
        )}
      </div>
      <p id={`${id}-hint`} className="mt-1 text-2xs text-muted">
        {hint}
      </p>
    </div>
  );
};
