import React, { useEffect, useRef, useState } from "react";
import { BedDouble, Sparkles } from "lucide-react";
import { fetchPreAdmissionPlan, fetchSamples } from "../api";
import { SAMPLE_POLICY, usePolicy } from "../hooks/usePolicy";
import { useLanguage } from "../i18n/LanguageContext";
import { serverText } from "../i18n/serverText";
import { calculateBudget, defaultCopay } from "../lib/plannerMath";
import { PreAdmissionPlan } from "../types";
import { PlannerForm, PlannerInputs } from "./planner/PlannerInputs";
import { PlanResults } from "./planner/PlanResults";
import { AlertBanner } from "./ui/AlertBanner";
import { SectionHeader } from "./ui/SectionHeader";

const INITIAL_FORM: PlannerForm = {
  procedure: "",
  days: 3,
  roomRate: 4000,
  totalBill: 75000,
  sumInsured: null,
  copayPercent: null,
};

export const PreAdmissionPlanner: React.FC<{ privacyMode: boolean }> = ({ privacyMode }) => {
  const { lang, t } = useLanguage();
  const { source, doc, reading, error: readError, choose } = usePolicy();
  const [samples, setSamples] = useState<string[]>([]);
  const [form, setForm] = useState<PlannerForm>(INITIAL_FORM);
  const [plan, setPlan] = useState<PreAdmissionPlan | null>(null);
  const [planning, setPlanning] = useState(false);
  /** As received, so it can be shown in whichever language is selected. */
  const [planError, setPlanError] = useState<string | null>(null);
  const requestRef = useRef(0);
  const formRef = useRef(form);
  formRef.current = form;

  useEffect(() => {
    fetchSamples()
      .then(({ policies }) => setSamples(policies))
      .catch(() => {
        // The navbar already shows the gateway as offline.
      });
  }, []);

  const check = async (docId: string, values: PlannerForm) => {
    const request = ++requestRef.current;
    setPlanning(true);
    setPlanError(null);
    try {
      const next = await fetchPreAdmissionPlan({
        docId,
        procedure: values.procedure.trim(),
        days: values.days,
        roomRate: values.roomRate,
        totalBill: values.totalBill,
        copayPercent: values.copayPercent,
        sumInsured: values.sumInsured,
        language: lang,
        privacyMode,
      });
      if (request === requestRef.current) setPlan(next);
    } catch (err) {
      if (request !== requestRef.current) return;
      setPlan(null);
      setPlanError(err instanceof Error ? err.message : "The plan could not be prepared.");
    } finally {
      if (request === requestRef.current) setPlanning(false);
    }
  };

  // A newly read policy starts clean: nothing typed or shown for the last one carries over.
  const docId = doc?.doc_id;
  useEffect(() => {
    requestRef.current += 1; // drop any answer still on its way
    setPlan(null);
    setPlanError(null);
    setPlanning(false);
    if (!docId) return;
    const values = { ...formRef.current, sumInsured: null, copayPercent: null };
    setForm(values);
    void check(docId, values);
    // Only a different document starts over, not a language or slider change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [docId]);

  const recheck = (change: Partial<PlannerForm> = {}) => {
    const values = { ...form, ...change };
    setForm(values);
    if (doc) void check(doc.doc_id, values);
  };

  const loading = reading || planning;
  const error = readError ?? planError;

  // Recalculated here on every slider step; the plan only supplies the policy's limits.
  const budget =
    plan &&
    calculateBudget({
      days: form.days,
      room_rate: form.roomRate,
      total_bill: form.totalBill,
      room_cap: plan.max_room_rent_per_day,
      sum_insured: plan.sum_insured_limit,
      payout_limit: plan.payout_limit,
      has_proportionate_clause: plan.has_proportionate_clause,
      copay_percent: form.copayPercent ?? defaultCopay(plan),
      associated_fee_percent: plan.associated_fee_percent,
    });

  return (
    <div className="space-y-8">
      <SectionHeader title={t.planner.title} description={t.planner.description} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <PlannerInputs
          form={form}
          onChange={(change) => setForm((prev) => ({ ...prev, ...change }))}
          policy={source}
          samples={samples}
          onPolicyChange={choose}
          onUseSample={() => choose(SAMPLE_POLICY)}
          onCheck={recheck}
          loading={loading}
          plan={plan}
          budget={plan && !plan.needs_sum_insured ? budget : null}
        />

        <div
          aria-busy={loading}
          className={`min-w-0 space-y-5 transition-opacity duration-200 ${
            loading && plan ? "opacity-60" : ""
          }`}
        >
          {error && (
            <AlertBanner title={t.planner.errorTitle}>{serverText(error, lang)}</AlertBanner>
          )}
          {plan && budget ? (
            <PlanResults
              key={plan.policy_id}
              plan={plan}
              budget={budget}
              form={form}
              onPickSum={(sumInsured) => recheck({ sumInsured })}
            />
          ) : loading ? (
            <Skeleton />
          ) : (
            <div className="flex min-h-[22rem] flex-col items-center justify-center rounded-2xl border border-dashed border-ink/20 px-6 py-12 text-center">
              <span className="flex h-14 w-14 items-center justify-center rounded-2xl border border-line bg-card text-accent shadow-card">
                <BedDouble className="h-7 w-7" />
              </span>
              <h3 className="mt-5 text-base font-semibold tracking-tight text-ink">
                {t.planner.emptyTitle}
              </h3>
              <p className="mt-2 max-w-sm text-sm text-muted">{t.planner.emptyBody}</p>
              <button
                type="button"
                onClick={() => choose(SAMPLE_POLICY)}
                className="btn-secondary mt-6 px-5 py-2.5 text-sm"
              >
                <Sparkles className="h-4 w-4 text-accent" />
                {t.planner.useSample}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

const Skeleton: React.FC = () => (
  <div aria-hidden="true" className="animate-pulse space-y-5">
    <div className="surface h-64" />
    <div className="grid gap-5 md:grid-cols-2">
      <div className="surface h-80" />
      <div className="surface h-80" />
    </div>
  </div>
);
