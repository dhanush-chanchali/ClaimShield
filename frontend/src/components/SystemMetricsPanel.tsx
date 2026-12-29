import React from "react";
import { motion } from "framer-motion";
import { Cpu, Layers, ShieldCheck, TrendingDown } from "lucide-react";
import { useLanguage } from "../i18n/LanguageContext";
import { SectionHeader } from "./ui/SectionHeader";
import { StatCells } from "./ui/StatCells";

const RELEASES = [
  { version: "v0.1", co: "CO1" },
  { version: "v0.2", co: "CO2" },
  { version: "v0.3", co: "CO3" },
  { version: "v0.4", co: "CO4" },
  { version: "v0.5", co: "CO5" },
  { version: "v1.0", co: "CO6" },
] as const;

const ADRS = ["ADR-001", "ADR-002", "ADR-003"] as const;

const HEADLINES = [
  { id: "accuracy", value: "51.4%", icon: Cpu },
  { id: "retrieval", value: "100.0%", icon: Layers },
  { id: "redTeam", value: "13 / 13", icon: ShieldCheck },
  { id: "routing", value: "65.6%", icon: TrendingDown },
] as const;

export const SystemMetricsPanel: React.FC = () => {
  const { t } = useLanguage();

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.1 }}
      transition={{ duration: 0.35 }}
      className="space-y-8"
    >
      <SectionHeader title={t.metrics.title} description={t.metrics.description} />

      <StatCells stats={HEADLINES.map((stat) => ({ ...stat, ...t.metrics.headlines[stat.id] }))} />

      <ol className="surface px-5 py-2 sm:px-6">
        {RELEASES.map(({ version, co }, i) => (
          <li key={version} className="relative flex gap-5 py-4">
            {/* Rail: joins this dot to the next one. */}
            {i < RELEASES.length - 1 && (
              <span
                aria-hidden="true"
                className="absolute -bottom-5 left-[5px] top-6 w-px bg-line"
              />
            )}
            <span
              aria-hidden="true"
              className={`relative mt-1.5 h-[11px] w-[11px] shrink-0 rounded-full border-2 border-accent ${
                i === RELEASES.length - 1 ? "bg-accent ring-4 ring-accent/20" : "bg-card"
              }`}
            />
            <div className="grid flex-1 gap-x-8 gap-y-1.5 lg:grid-cols-[5.5rem_1.1fr_1fr_1.5fr]">
              <p className="text-sm font-semibold tabular-nums text-ink">
                {version} <span className="ml-1 text-xs font-normal text-muted">{co}</span>
              </p>
              <h3 className="text-sm font-semibold text-ink">
                {t.metrics.releases[version].milestone}
              </h3>
              <p className="text-sm font-medium tabular-nums text-accent-strong">
                {t.metrics.releases[version].result}
              </p>
              <p className="text-pretty text-sm leading-relaxed text-muted">
                {t.metrics.releases[version].detail}
              </p>
            </div>
          </li>
        ))}
      </ol>

      <div className="cells grid-cols-1 md:grid-cols-3">
        {ADRS.map((id) => (
          <div key={id} className="p-5 sm:p-6">
            <p className="text-xs font-medium tabular-nums text-muted">{id}</p>
            <h3 className="mt-1.5 text-base font-semibold tracking-tight text-ink">
              {t.metrics.adrs[id].title}
            </h3>
            <p className="mt-3 text-sm font-medium text-ink">{t.metrics.adrs[id].decision}</p>
            <p className="mt-2 text-pretty text-sm leading-relaxed text-muted">
              {t.metrics.adrs[id].rationale}
            </p>
          </div>
        ))}
      </div>
    </motion.div>
  );
};
