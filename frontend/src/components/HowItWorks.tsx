import React from "react";
import { motion } from "framer-motion";
import { ArrowRight, Check, UserRound } from "lucide-react";
import { useLanguage } from "../i18n/LanguageContext";

/* Small drawings of what each step does. They use only codes and ₹ figures, so need no translation. */

const MaskDrawing = () => (
  <div className="w-full space-y-2">
    {[
      ["98765 43210", "[PHONE_1]"],
      ["1234 5678 9012", "[AADHAAR_1]"],
      ["ABCDE1234F", "[PAN_1]"],
    ].map(([value, token]) => (
      <div key={token} className="flex items-center justify-between gap-2">
        <span className="text-muted line-through decoration-ink/30">{value}</span>
        <ArrowRight className="h-3 w-3 shrink-0 text-muted/60" />
        <span className="rounded-md bg-accent/10 px-1.5 py-0.5 font-medium text-accent-strong">
          {token}
        </span>
      </div>
    ))}
  </div>
);

const ClauseDrawing = () => (
  <div className="w-full">
    <span className="doc-line w-full" />
    <span className="doc-line mt-2 w-4/5" />
    <div className="-mx-2 my-2.5 flex items-center justify-between gap-3 rounded-lg bg-accent/10 px-2 py-2 ring-1 ring-inset ring-accent/25">
      <span className="flex-1 space-y-1.5">
        <span className="doc-line w-full !bg-accent/40" />
        <span className="doc-line w-3/5 !bg-accent/40" />
      </span>
      <span className="font-medium text-accent-strong">p.1 §CL-3.1</span>
    </div>
    <span className="doc-line w-11/12" />
    <span className="doc-line mt-2 w-1/2" />
  </div>
);

const MathDrawing = () => (
  <div className="w-full text-sm">
    <p className="text-right text-ink">₹9,000 × 2</p>
    <p className="mt-1 flex justify-between text-rose-700 dark:text-rose-400">
      <span>−</span>₹4,000 × 2
    </p>
    <p className="mt-2 flex justify-between border-t border-ink/20 pt-2 text-base font-semibold text-ink">
      <span>=</span>₹10,000
    </p>
  </div>
);

const LetterDrawing = () => (
  <div className="flex w-full items-center gap-4">
    <div className="flex-1 rounded-lg border border-line bg-card p-3 shadow-control">
      <span className="doc-line w-2/5 !bg-ink/25" />
      <span className="doc-line mt-3 w-full" />
      <span className="doc-line mt-1.5 w-full" />
      <span className="doc-line mt-1.5 w-3/4" />
      <p className="mt-2.5 font-semibold text-ink">₹31,100</p>
    </div>
    <span className="relative flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-line bg-card text-muted shadow-control">
      <UserRound className="h-5 w-5" />
      <span className="absolute -bottom-1 -right-1 flex h-5 w-5 items-center justify-center rounded-full bg-emerald-600 text-white ring-2 ring-canvas">
        <Check className="h-3 w-3" strokeWidth={3} />
      </span>
    </span>
  </div>
);

const STEPS = [
  { num: "01", id: "privacy", Drawing: MaskDrawing },
  { num: "02", id: "rag", Drawing: ClauseDrawing },
  { num: "03", id: "math", Drawing: MathDrawing },
  { num: "04", id: "appeal", Drawing: LetterDrawing },
] as const;

export const HowItWorks: React.FC = () => {
  const { t } = useLanguage();

  return (
    <section aria-labelledby="how-title" className="py-16 sm:py-24">
      <div className="mx-auto max-w-7xl px-4 sm:px-6">
        <h2 id="how-title" className="heading text-2xl sm:text-3xl">
          {t.how.title}
        </h2>
        <ol className="mt-10 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ num, id, Drawing }, i) => (
            <motion.li
              key={num}
              initial={{ opacity: 0, y: 28 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.3 }}
              transition={{ duration: 0.7, delay: i * 0.09, ease: [0.22, 1, 0.36, 1] }}
              className="surface flex flex-col p-2"
            >
              <div
                aria-hidden="true"
                className="flex h-40 items-center rounded-xl bg-canvas px-5 text-2xs tabular-nums"
              >
                <Drawing />
              </div>
              <div className="px-3 pb-4 pt-5">
                <h3 className="flex items-baseline gap-2.5 text-base font-semibold tracking-tight text-ink">
                  <span className="text-xs font-medium tabular-nums text-accent-strong">{num}</span>
                  {t.how.steps[id].title}
                </h3>
                <p className="mt-2 text-pretty text-sm leading-relaxed text-muted">
                  {t.how.steps[id].desc}
                </p>
              </div>
            </motion.li>
          ))}
        </ol>
      </div>
    </section>
  );
};
