import React, { useRef } from "react";
import { motion, MotionValue, useInView, useSpring, useTransform } from "framer-motion";
import { CheckCircle2, FileText, Receipt, ShieldAlert } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { ShieldEmblem } from "./ShieldEmblem";

interface Props {
  /** Pointer position across the viewport, from -0.5 to 0.5. */
  pointerX: MotionValue<number>;
  pointerY: MotionValue<number>;
}

const SPRING = { stiffness: 90, damping: 18, mass: 0.6 };

const ORBITS = [
  { size: "h-[320px] w-[320px]", duration: "14s", opacity: "opacity-100" },
  { size: "h-[430px] w-[430px]", duration: "24s", opacity: "opacity-70" },
  { size: "h-[540px] w-[540px]", duration: "38s", opacity: "opacity-40" },
];

const GLASS =
  "absolute rounded-2xl border border-white bg-gradient-to-b from-white to-white/85 shadow-raised dark:border-white/10 dark:from-[#1B2740] dark:to-[#0E1729]/95";
const CARD = `drift w-44 p-3.5 sm:w-60 sm:p-4 ${GLASS}`;
const CHIP = `drift flex items-center gap-1.5 px-3 py-2 text-2xs font-semibold ${GLASS}`;

/** Position, depth and rhythm for one floating item (read by `.drift` in index.css). */
const drift = (z: number, durationS: number, delayS: number) =>
  ({
    "--z": `${z}px`,
    "--dur": `${durationS}s`,
    "--delay": `${delayS}s`,
  } as React.CSSProperties);

export const HeroScene: React.FC<Props> = ({ pointerX, pointerY }) => {
  const { t } = useLanguage();
  const stageRef = useRef<HTMLDivElement>(null);
  const inView = useInView(stageRef);
  const rotateY = useTransform(useSpring(pointerX, SPRING), [-0.5, 0.5], [-16, 16]);
  const rotateX = useTransform(useSpring(pointerY, SPRING), [-0.5, 0.5], [12, -12]);

  return (
    <div
      ref={stageRef}
      role="img"
      aria-label={t.hero.sceneLabel}
      className={`scene-3d relative mx-auto h-[440px] w-full max-w-[580px] select-none sm:h-[540px] ${
        inView ? "" : "scene-paused"
      }`}
    >
      <motion.div
        aria-hidden="true"
        style={{ rotateX, rotateY }}
        className="preserve-3d absolute inset-0 flex items-center justify-center"
      >
        <div className="absolute h-[420px] w-[420px] rounded-full bg-[radial-gradient(circle,rgb(var(--accent)/0.28),transparent_66%)]" />

        {ORBITS.map((orbit) => (
          <div
            key={orbit.duration}
            style={{ transform: "translateY(26px) rotateX(74deg)" }}
            className={`absolute rounded-full border border-accent/20 ${orbit.size} ${orbit.opacity}`}
          >
            <div
              style={{ "--dur": orbit.duration } as React.CSSProperties}
              className="orbit-spin h-full w-full rounded-full"
            />
          </div>
        ))}

        <ShieldEmblem />

        <div style={drift(80, 10, 0)} className={`left-1 top-14 sm:left-0 sm:top-10 ${CARD}`}>
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-2xs font-semibold text-ink">
              <FileText className="h-3.5 w-3.5 text-accent" />
              {t.hero.policyCard}
            </span>
            <span className="whitespace-nowrap text-3xs font-medium tabular-nums text-muted">
              p.4 §2.1
            </span>
          </div>
          <span className="doc-line mt-3 w-11/12" />
          <div className="-mx-1.5 my-1.5 rounded-lg bg-accent/10 px-1.5 py-1.5 ring-1 ring-inset ring-accent/25">
            <p className="text-3xs text-muted">{t.hero.roomCap}</p>
            <p className="text-base font-semibold tabular-nums tracking-tight text-ink sm:text-xl">
              {t.hero.perDay("₹5,000")}
            </p>
          </div>
          <span className="doc-line w-full" />
          <span className="doc-line mt-1.5 w-2/3" />
        </div>

        <div
          style={drift(95, 12, -4)}
          className={`bottom-14 right-1 sm:bottom-10 sm:right-0 ${CARD}`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-2xs font-semibold text-ink">
              <Receipt className="h-3.5 w-3.5 text-rose-500" />
              {t.hero.hospitalBill}
            </span>
            <span className="whitespace-nowrap rounded-md bg-rose-600 px-1.5 py-0.5 text-3xs font-semibold text-white">
              {t.hero.flagged}
            </span>
          </div>
          <p className="mt-3 text-3xs text-muted">{t.hero.room}</p>
          <p className="text-base font-semibold tabular-nums tracking-tight text-ink sm:text-xl">
            {t.hero.perDay("₹9,000")}
          </p>
          {/* ₹5,000 of the ₹9,000 is within the cap; the rest is over it. */}
          <div className="mt-2.5 flex h-1.5 gap-0.5 overflow-hidden rounded-full">
            <span className="flex-[5] bg-accent" />
            <span className="flex-[4] bg-rose-500" />
          </div>
          <p className="mt-1.5 flex justify-between text-3xs font-medium tabular-nums">
            <span className="text-muted">₹5,000</span>
            <span className="text-rose-600 dark:text-rose-400">+₹4,000</span>
          </p>
        </div>

        <div
          style={drift(120, 9, -2)}
          className={`right-3 top-2 text-rose-700 dark:text-rose-300 sm:right-1 sm:top-20 ${CHIP}`}
        >
          <ShieldAlert className="h-3.5 w-3.5" />
          {t.hero.injectionBlocked}
        </div>

        <div
          style={drift(110, 11, -6)}
          className={`bottom-3 left-3 text-emerald-700 dark:text-emerald-300 sm:bottom-24 sm:left-3 ${CHIP}`}
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          {t.hero.mathVerified}
        </div>
      </motion.div>
    </div>
  );
};
