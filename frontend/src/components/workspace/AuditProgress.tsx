import React from "react";
import { motion } from "framer-motion";
import { Check } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";

export interface AuditStage {
  step: string;
  /** From the gateway; absent while an upload is waiting for its single response. */
  message?: string;
}

/** The stages the gateway streams for sample audits, in order. */
const STREAMED_STEPS = ["pii_mask", "retrieve", "route_tools"] as const;

export const AuditProgress: React.FC<{ stages: AuditStage[] }> = ({ stages }) => {
  const { lang, t } = useLanguage();
  // Uploads get one response at the end, so there are no real steps to tick off.
  const isUpload = stages.some((stage) => stage.step === "upload");

  return (
    <div className="surface flex min-h-[460px] flex-col items-center justify-center gap-10 px-6 py-12 sm:flex-row sm:gap-16">
      <ScannedPage />

      <div role="status" className="w-full max-w-sm">
        <h2 className="heading text-2xl">{t.progress.title}</h2>
        <p className="mt-2 text-sm text-muted">
          {stages.length > 0 ? t.progress.reading : t.progress.starting}
        </p>

        {!isUpload && (
          <ol className="mt-7 space-y-4">
            {STREAMED_STEPS.map((step, i) => {
              const stage = stages.find((s) => s.step === step);
              // Samples finish almost at once, so let the ticks land one after another.
              const transition = { delay: 0.15 + i * 0.28, duration: 0.3 };
              return (
                <li key={step} className="flex items-start gap-3.5">
                  <span className="relative flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line">
                    {stage && (
                      <motion.span
                        initial={{ scale: 0.4, opacity: 0 }}
                        animate={{ scale: 1, opacity: 1 }}
                        transition={transition}
                        className="absolute -inset-px flex items-center justify-center rounded-full bg-accent-strong text-on-accent"
                      >
                        <Check className="h-3.5 w-3.5" strokeWidth={3} />
                      </motion.span>
                    )}
                  </span>
                  <div className="min-h-[2.75rem]">
                    <p
                      className={`text-sm font-medium transition-colors ${
                        stage ? "text-ink" : "text-muted"
                      }`}
                    >
                      {t.progress.steps[step]}
                    </p>
                    {stage?.message && (
                      <motion.p
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        transition={transition}
                        className="mt-0.5 text-xs text-muted"
                      >
                        {serverText(stage.message, lang)}
                      </motion.p>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </div>
  );
};

const ROW_WIDTHS = ["w-24", "w-16", "w-20", "w-24", "w-14", "w-20", "w-16"];

const ScannedPage: React.FC = () => (
  <div
    aria-hidden="true"
    className="relative h-60 w-48 shrink-0 overflow-hidden rounded-xl border border-line bg-canvas p-5 shadow-raised"
  >
    <span className="block h-2 w-20 rounded-full bg-ink/25" />
    <div className="mt-5 space-y-[18px]">
      {ROW_WIDTHS.map((width, i) => (
        <div key={i} className="flex items-center justify-between">
          <span className={`doc-line ${width}`} />
          <span className="doc-line w-6 !bg-ink/20" />
        </div>
      ))}
    </div>
    <div
      style={{ "--scan-distance": "240px" } as React.CSSProperties}
      className="scan-beam absolute inset-x-0 -top-16 h-16 border-b-2 border-accent bg-gradient-to-t from-accent/25 to-transparent"
    />
  </div>
);
