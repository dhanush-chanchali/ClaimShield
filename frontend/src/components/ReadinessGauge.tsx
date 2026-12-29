import React from "react";
import { useCountUp } from "../hooks/useCountUp";
import { useLanguage } from "../i18n/LanguageContext";

interface Props {
  score: number;
  size?: number;
}

const TICKS = 40;
const VIEW = 100;

/** A dial of 40 ticks that fills clockwise as the score counts up. */
export const ReadinessGauge: React.FC<Props> = ({ score, size = 88 }) => {
  const { t } = useLanguage();
  const target = Math.max(0, Math.min(100, Math.round(score)));
  const value = useCountUp(target);
  const lit = Math.round((value / 100) * TICKS);
  const tone =
    target >= 75 ? "stroke-emerald-500" : target >= 45 ? "stroke-amber-500" : "stroke-rose-500";

  return (
    <div
      role="img"
      aria-label={t.kpi.readinessLabel(target)}
      style={{ width: size, height: size }}
      className="relative flex shrink-0 items-center justify-center"
    >
      <svg viewBox={`0 0 ${VIEW} ${VIEW}`} className="absolute inset-0">
        {Array.from({ length: TICKS }, (_, i) => (
          <line
            key={i}
            x1={VIEW / 2}
            x2={VIEW / 2}
            y1="3"
            y2="12"
            strokeWidth="3.4"
            strokeLinecap="round"
            transform={`rotate(${(i / TICKS) * 360} ${VIEW / 2} ${VIEW / 2})`}
            className={i < lit ? tone : "stroke-ink/10"}
          />
        ))}
      </svg>
      <span className="text-2xl font-semibold tabular-nums tracking-tight text-ink">
        {Math.round(value)}
      </span>
    </div>
  );
};
