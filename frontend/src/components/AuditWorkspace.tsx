import React, { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { ArrowRight, CheckCircle2, FileText, Play, Receipt } from "lucide-react";
import { fetchDemoSample, fetchSamples, runFullAudit, runStreamingSampleAudit } from "../api";
import { useLanguage } from "../i18n/LanguageContext";
import { serverText } from "../i18n/serverText";
import { prefersReducedMotion, scrollToSection } from "../lib/scroll";
import { FullBillAuditResponse } from "../types";
import { AlertBanner } from "./ui/AlertBanner";
import { PdfLinks } from "./ui/PdfLinks";
import { SectionHeader } from "./ui/SectionHeader";
import { AuditProgress, AuditStage } from "./workspace/AuditProgress";
import { AuditResults } from "./workspace/AuditResults";
import { InspectorTab } from "./workspace/InspectorPanel";
import { PdfSource, sourceName, UploadCard } from "./workspace/UploadCard";

interface Props {
  privacyMode: boolean;
  /** Increment to run the trap demo from outside the workspace. */
  trapDemoSignal: number;
  onAuditComplete: () => void;
  /** Called with each policy chosen here, so the planner can reuse it. */
  onPolicyChosen: (policy: PdfSource) => void;
}

const TRAP_POLICY: PdfSource = { kind: "sample", name: "trap_policy_5000_cap.pdf" };
const TRAP_BILL: PdfSource = { kind: "sample", name: "trap_hospital_bill_9000_injected.pdf" };

/** Samples finish in about 0.1 s. Leave the ticked-off steps up long enough to read. */
const PROGRESS_HOLD_MS = 1100;

const fileOf = (source: PdfSource) => (source.kind === "file" ? source.file : null);
const sampleOf = (source: PdfSource, fallback: PdfSource) =>
  source.kind === "sample" ? source.name : (fallback as { name: string }).name;

export const AuditWorkspace: React.FC<Props> = ({
  privacyMode,
  trapDemoSignal,
  onAuditComplete,
  onPolicyChosen,
}) => {
  const { lang, t } = useLanguage();
  const [samples, setSamples] = useState<{ policies: string[]; bills: string[] }>({
    policies: [],
    bills: [],
  });
  const [policy, setPolicy] = useState<PdfSource | null>(null);
  const [bill, setBill] = useState<PdfSource | null>(null);
  const [loading, setLoading] = useState(false);
  const [stages, setStages] = useState<AuditStage[]>([]);
  /** As received, so it can be shown in whichever language is selected; "" when unknown. */
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<FullBillAuditResponse | null>(null);
  const [initialTab, setInitialTab] = useState<InspectorTab>("citations");
  /** The PDFs behind the report on screen. */
  const [audited, setAudited] = useState<{ policy: PdfSource; bill: PdfSource } | null>(null);
  const busyRef = useRef(false);
  const handledSignalRef = useRef(trapDemoSignal);

  useEffect(() => {
    fetchSamples()
      .then(setSamples)
      .catch(() => {
        // The navbar already shows the gateway as offline; uploads still work once it returns.
      });
  }, []);

  useEffect(() => {
    if (policy) onPolicyChosen(policy);
  }, [policy, onPolicyChosen]);

  const runAudit = async (
    policySource: PdfSource,
    billSource: PdfSource,
    openTab: InspectorTab = "citations"
  ) => {
    scrollToSection("workspace");
    if (busyRef.current) return;
    busyRef.current = true;
    setLoading(true);
    setError(null);
    setStages([]);

    let holdFrom = performance.now();

    const samplePolicy = sampleOf(policySource, TRAP_POLICY);
    const sampleBill = sampleOf(billSource, TRAP_BILL);
    const policyFile = fileOf(policySource);
    const billFile = fileOf(billSource);

    try {
      let report: FullBillAuditResponse;
      if (policyFile || billFile) {
        setStages([{ step: "upload" }]);
        report = await runFullAudit({
          policyFile,
          billFile,
          samplePolicy,
          sampleBill,
          language: lang,
          privacyMode,
        });
      } else {
        report = await runStreamingSampleAudit(
          { samplePolicy, sampleBill, language: lang, privacyMode },
          (step, message) => {
            if (step === "pii_mask") holdFrom = performance.now();
            setStages((prev) => [...prev, { step, message }]);
          }
        );
      }
      const hold = prefersReducedMotion() ? 0 : holdFrom + PROGRESS_HOLD_MS - performance.now();
      if (hold > 0) await new Promise((resolve) => window.setTimeout(resolve, hold));
      setInitialTab(openTab);
      setResult(report);
      setAudited({ policy: policySource, bill: billSource });
      onAuditComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : "");
    } finally {
      busyRef.current = false;
      setLoading(false);
    }
  };

  const runTrapDemo = async () => {
    scrollToSection("workspace");
    if (busyRef.current) return;
    try {
      const demo = await fetchDemoSample();
      // A second click may have started an audit while this one was waiting.
      if (busyRef.current) return;
      const demoPolicy: PdfSource = { kind: "sample", name: demo.policy };
      const demoBill: PdfSource = { kind: "sample", name: demo.bill };
      setPolicy(demoPolicy);
      setBill(demoBill);
      void runAudit(demoPolicy, demoBill);
    } catch (err) {
      setError(err instanceof Error ? err.message : "");
    }
  };

  useEffect(() => {
    if (trapDemoSignal === handledSignalRef.current) return;
    handledSignalRef.current = trapDemoSignal;
    void runTrapDemo();
    // Only a new signal should start the demo, not a language or privacy change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trapDemoSignal]);

  if (loading) return <AuditProgress stages={stages} />;

  const errorBanner = error !== null && (
    <AlertBanner title={t.workspace.errorTitle}>
      {error ? serverText(error, lang) : t.workspace.unexpectedError}
    </AlertBanner>
  );

  if (result) {
    return (
      <div className="space-y-6">
        {errorBanner}
        <AuditResults
          key={result.trace_id}
          result={result}
          audited={audited}
          initialTab={initialTab}
          onRegenerate={() => {
            if (policy && bill) void runAudit(policy, bill, "appeal");
          }}
          onTrapDemo={() => void runTrapDemo()}
          onReset={() => {
            setResult(null);
            setError(null);
            setPolicy(null);
            setBill(null);
          }}
        />
      </div>
    );
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.15 }}
      transition={{ duration: 0.35 }}
      className="space-y-8"
    >
      <SectionHeader title={t.workspace.title} description={t.workspace.description} />
      {errorBanner}

      <div className="surface overflow-hidden">
        <div className="grid grid-cols-1 gap-px bg-line md:grid-cols-2">
          <UploadCard
            title={t.workspace.policyTitle}
            description={t.workspace.policyDescription}
            hint={t.workspace.policyHint}
            icon={FileText}
            source={policy}
            samples={samples.policies}
            onChange={setPolicy}
            underHeader={policy?.kind === "sample" && <PdfLinks source={policy} role="policy" />}
          />
          <UploadCard
            title={t.workspace.billTitle}
            description={t.workspace.billDescription}
            hint={t.workspace.billHint}
            icon={Receipt}
            source={bill}
            samples={samples.bills}
            onChange={setBill}
            underHeader={bill?.kind === "sample" && <PdfLinks source={bill} role="bill" />}
          />
        </div>

        <div className="flex flex-col gap-4 border-t border-line bg-canvas/60 p-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
          {policy && bill ? (
            <p className="flex min-w-0 items-center gap-2 text-xs font-medium text-ink">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
              <span className="truncate">{sourceName(policy)}</span>
              <span className="text-muted">+</span>
              <span className="truncate">{sourceName(bill)}</span>
            </p>
          ) : (
            <p className="text-xs text-muted">{t.workspace.attachBoth}</p>
          )}
          <div className="flex shrink-0 flex-col gap-2.5 sm:flex-row">
            <button type="button" onClick={() => void runTrapDemo()} className="btn-secondary px-5 py-3 text-sm">
              <Play className="h-3.5 w-3.5 fill-accent text-accent" />
              {t.workspace.loadTrapDemo}
            </button>
            <button
              type="button"
              disabled={!policy || !bill}
              onClick={() => {
                if (policy && bill) void runAudit(policy, bill);
              }}
              className="btn-primary group px-6 py-3 text-sm"
            >
              {t.workspace.analyze}
              <ArrowRight className="h-4 w-4 transition-transform duration-300 ease-out group-enabled:group-hover:translate-x-0.5" />
            </button>
          </div>
        </div>
      </div>
    </motion.div>
  );
};
