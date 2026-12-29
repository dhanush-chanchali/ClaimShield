import React from "react";
import { motion, useMotionValue, useReducedMotion, Variants } from "framer-motion";
import { ArrowDown, BookOpen, Calculator, Globe, Play, ShieldCheck } from "lucide-react";
import { useLanguage } from "../i18n/LanguageContext";
import { HeroScene } from "./hero/HeroScene";

interface Props {
  onStartAuditing: () => void;
  onTrapDemo: () => void;
}

const TRUST_PILLS = [
  { id: "math", icon: Calculator },
  { id: "citations", icon: BookOpen },
  { id: "languages", icon: Globe },
  { id: "injection", icon: ShieldCheck },
] as const;

const EASE_OUT = [0.22, 1, 0.36, 1] as const;
const COPY: Variants = { shown: { transition: { staggerChildren: 0.08 } } };
const LINE: Variants = {
  hidden: { opacity: 0, y: 22 },
  shown: { opacity: 1, y: 0, transition: { duration: 0.8, ease: EASE_OUT } },
};

export const Hero3D: React.FC<Props> = ({ onStartAuditing, onTrapDemo }) => {
  const { t } = useLanguage();
  const reducedMotion = useReducedMotion();
  const pointerX = useMotionValue(0);
  const pointerY = useMotionValue(0);

  const trackPointer = (e: React.PointerEvent) => {
    if (reducedMotion || e.pointerType !== "mouse") return;
    pointerX.set(e.clientX / window.innerWidth - 0.5);
    pointerY.set(e.clientY / window.innerHeight - 0.5);
  };

  const resetPointer = () => {
    pointerX.set(0);
    pointerY.set(0);
  };

  return (
    <section
      id="overview"
      onPointerMove={trackPointer}
      onPointerLeave={resetPointer}
      className="relative -mt-[var(--header-h)] flex min-h-[calc(92vh+var(--header-h))] flex-col overflow-hidden pt-[var(--header-h)]"
    >
      <div aria-hidden="true" className="pointer-events-none absolute inset-0">
        <div className="absolute inset-0 bg-[radial-gradient(55%_65%_at_76%_42%,rgb(var(--accent)/0.16),transparent),radial-gradient(45%_50%_at_8%_0%,rgb(56_132_255/0.09),transparent)]" />
        <div className="grain absolute inset-0 opacity-[0.07] dark:opacity-[0.09]" />
        <div className="absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-canvas" />
      </div>

      <div className="relative mx-auto grid w-full max-w-7xl flex-1 grid-cols-1 items-center gap-10 px-4 py-10 sm:px-6 lg:grid-cols-[1.05fr_1fr] lg:gap-10">
        <motion.div variants={COPY} initial="hidden" animate="shown">
          <motion.p
            variants={LINE}
            className="inline-flex items-center gap-2 rounded-full border border-line bg-card/70 px-3.5 py-1.5 text-xs font-medium text-muted shadow-control"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-accent" />
            {t.hero.badge}
          </motion.p>

          <motion.h1
            variants={LINE}
            className="heading mt-7 text-4xl !tracking-[-0.032em] sm:text-5xl xl:text-6xl"
          >
            {t.hero.headline}{" "}
            <span className="inline-block text-accent">{t.hero.headlineAccent}</span>
          </motion.h1>

          <motion.p
            variants={LINE}
            className="mt-6 max-w-xl text-pretty text-base leading-relaxed text-muted sm:text-lg"
          >
            {t.hero.subtitle}
          </motion.p>

          <motion.div variants={LINE} className="mt-9 flex flex-col gap-3 sm:flex-row">
            <button
              type="button"
              onClick={onStartAuditing}
              className="btn-primary group px-6 py-3.5 text-sm"
            >
              {t.hero.start}
              <ArrowDown className="h-4 w-4 transition-transform duration-300 ease-out group-hover:translate-y-0.5" />
            </button>
            <button
              type="button"
              onClick={onTrapDemo}
              className="btn-secondary px-6 py-3.5 text-sm"
            >
              <Play className="h-3.5 w-3.5 fill-accent text-accent" />
              {t.hero.trapDemo}
            </button>
          </motion.div>

          <motion.ul variants={LINE} className="mt-10 flex flex-wrap gap-x-6 gap-y-3">
            {TRUST_PILLS.map(({ id, icon: Icon }) => (
              <li
                key={id}
                className="inline-flex items-center gap-2 text-xs font-medium text-muted"
              >
                <Icon className="h-4 w-4 text-accent" />
                {t.hero.pills[id]}
              </li>
            ))}
          </motion.ul>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, scale: 0.94 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 1.1, delay: 0.15, ease: EASE_OUT }}
        >
          <HeroScene pointerX={pointerX} pointerY={pointerY} />
        </motion.div>
      </div>

      <button
        type="button"
        onClick={onStartAuditing}
        className="relative mx-auto mb-5 flex flex-col items-center gap-2 rounded-lg px-3 text-xs font-medium text-muted transition-colors hover:text-ink"
      >
        {t.hero.scroll}
        <span aria-hidden="true" className="h-8 w-px overflow-hidden bg-line">
          <span className="cue block h-full w-full bg-accent" />
        </span>
      </button>
    </section>
  );
};
