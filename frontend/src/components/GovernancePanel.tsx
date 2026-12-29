import React, { useCallback, useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Activity, Coins, Hash, RefreshCw, ShieldAlert } from "lucide-react";
import { fetchGovernanceDashboard, resolveHitlDecision, toggleKillSwitch } from "../api";
import { useLanguage } from "../i18n/LanguageContext";
import { serverText } from "../i18n/serverText";
import { GovernanceDashboardData, TraceSummary } from "../types";
import { HitlAction, HitlQueue } from "./governance/HitlQueue";
import { KillSwitchCard } from "./governance/KillSwitchCard";
import { AlertBanner } from "./ui/AlertBanner";
import { SectionHeader } from "./ui/SectionHeader";
import { Stat, StatCells } from "./ui/StatCells";

interface Props {
  /** Increment to reload after an audit. */
  refreshSignal: number;
  /** Must be a stable reference: it is a dependency of the loader. */
  onKillSwitchChange: (enabled: boolean) => void;
}

const wasInjectionBlocked = (trace: TraceSummary) =>
  (trace.spans ?? []).some((span) => span.metadata.injection_blocked === true);

export const GovernancePanel: React.FC<Props> = ({ refreshSignal, onKillSwitchChange }) => {
  const { lang, t } = useLanguage();
  const [data, setData] = useState<GovernanceDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const dashboard = await fetchGovernanceDashboard();
      setData(dashboard);
      setError(null);
      onKillSwitchChange(dashboard.governance.kill_switch_enabled);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load governance dashboard");
    } finally {
      setLoading(false);
    }
  }, [onKillSwitchChange]);

  useEffect(() => {
    void load();
  }, [load, refreshSignal]);

  const decide = async (reviewId: string, action: HitlAction, note: string) => {
    setBusyId(reviewId);
    try {
      await resolveHitlDecision(reviewId, action, note);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve HITL queue item");
    } finally {
      setBusyId(null);
    }
  };

  const toggle = async (enabled: boolean, reason: string) => {
    try {
      await toggleKillSwitch(enabled, reason);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update kill switch");
    }
  };

  const refreshButton = (
    <button
      type="button"
      onClick={() => void load()}
      disabled={loading}
      className="btn-secondary self-start px-3.5 py-2 sm:self-auto text-xs"
    >
      <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
      {t.governance.refresh}
    </button>
  );

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.1 }}
      transition={{ duration: 0.35 }}
      className="space-y-8"
    >
      <SectionHeader
        title={t.governance.title}
        description={t.governance.description}
        aside={refreshButton}
      />
      {error && (
        <AlertBanner title={t.governance.errorTitle}>{serverText(error, lang)}</AlertBanner>
      )}
      {data ? (
        <Dashboard data={data} busyId={busyId} onDecide={decide} onToggle={toggle} />
      ) : (
        loading && <div aria-hidden="true" className="surface h-64 animate-pulse" />
      )}
    </motion.div>
  );
};

const Dashboard: React.FC<{
  data: GovernanceDashboardData;
  busyId: string | null;
  onDecide: (reviewId: string, action: HitlAction, note: string) => Promise<void>;
  onToggle: (enabled: boolean, reason: string) => Promise<void>;
}> = ({ data: { governance, observability }, busyId, onDecide, onToggle }) => {
  const { t } = useLanguage();
  const traces = observability.recent_traces;
  const count = (n: number) => n.toLocaleString("en-IN");

  const stats: Stat[] = [
    {
      id: "requests",
      label: t.governance.requests,
      icon: Activity,
      value: count(observability.total_requests),
      note: t.governance.requestsNote(governance.rate_limit_rpm),
    },
    {
      id: "tokens",
      label: t.governance.tokens,
      icon: Hash,
      value: count(observability.total_tokens_in + observability.total_tokens_out),
      note: t.governance.tokensNote(
        count(observability.total_tokens_in),
        count(observability.total_tokens_out)
      ),
    },
    {
      id: "cost",
      label: t.governance.cost,
      icon: Coins,
      value: `$${observability.total_cost_usd.toFixed(4)}`,
      note: t.governance.costNote(
        observability.budget_utilization_pct.toFixed(2),
        `$${governance.daily_cost_cap_usd.toFixed(2)}`
      ),
      meterPct: observability.budget_utilization_pct,
    },
    {
      id: "injections",
      label: t.governance.injections,
      icon: ShieldAlert,
      value: count(traces.filter(wasInjectionBlocked).length),
      note: t.governance.injectionsNote(traces.length),
    },
  ];

  return (
    <div className="space-y-5">
      <StatCells stats={stats} />
      <HitlQueue
        items={governance.hitl_queue}
        pendingCount={governance.hitl_pending_count}
        thresholdInr={governance.hitl_threshold_inr}
        busyId={busyId}
        onDecide={(id, action, note) => void onDecide(id, action, note)}
      />
      <KillSwitchCard
        enabled={governance.kill_switch_enabled}
        reason={governance.kill_switch_reason}
        onToggle={onToggle}
      />
    </div>
  );
};
