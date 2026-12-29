import React, { useRef, useState } from "react";
import { motion } from "framer-motion";
import { Play, Plus, ShieldAlert } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";
import { FILTERS } from "../../lib/lineItems";
import { scrollToElement } from "../../lib/scroll";
import { AuditedLineItem, FullBillAuditResponse } from "../../types";
import { AlertBanner } from "../ui/AlertBanner";
import { InspectorPanel, InspectorTab } from "./InspectorPanel";
import { KpiCards } from "./KpiCards";
import { LineItemTable } from "./LineItemTable";
import { PdfLinks } from "../ui/PdfLinks";
import { PdfSource } from "./UploadCard";

interface Props {
  result: FullBillAuditResponse;
  audited: { policy: PdfSource; bill: PdfSource } | null;
  initialTab: InspectorTab;
  onRegenerate: () => void;
  onTrapDemo: () => void;
  onReset: () => void;
}

const isAtRisk = FILTERS.find((f) => f.key === "AT_RISK")!.matches;
const DESKTOP = "(min-width: 1024px)";

/** Mount with a new `key` per audit so selection, tab and filter start fresh. */
export const AuditResults: React.FC<Props> = ({
  result,
  audited,
  initialTab,
  onRegenerate,
  onTrapDemo,
  onReset,
}) => {
  const { lang, t } = useLanguage();
  const firstItem = result.line_items.find(isAtRisk) ?? result.line_items[0] ?? null;
  const [tab, setTab] = useState<InspectorTab>(initialTab);
  const [selectedLineNo, setSelectedLineNo] = useState<number | null>(firstItem?.line_no ?? null);
  const [citationTag, setCitationTag] = useState<string | null>(firstItem?.citation_tag ?? null);
  const inspectorRef = useRef<HTMLDivElement>(null);

  const maskedCount = Object.values(result.pii_masked_counts).reduce((sum, n) => sum + n, 0);

  const selectItem = (item: AuditedLineItem) => {
    setSelectedLineNo(item.line_no);
    setCitationTag(item.citation_tag);
    setTab("citations");
    // The inspector sits below the table on small screens, so bring it into view.
    if (!window.matchMedia(DESKTOP).matches) scrollToElement(inspectorRef.current);
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      className="space-y-6"
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="heading text-2xl sm:text-3xl">{t.results.title}</h2>
          <p className="mt-2 break-words text-xs tabular-nums text-muted">
            {t.results.against(result.bill_id, result.policy_id)} · {t.results.masked(maskedCount)}{" "}
            · {Math.round(result.latency_ms)}&nbsp;ms
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <span className="badge tone-neutral">
              {result.privacy_mode ? t.nav.localOnly : t.results.rulesEngine}
            </span>
            {result.degraded_mode && (
              <span className="badge tone-warn">{t.results.costCapReached}</span>
            )}
            {result.hitl_review_id && (
              <span className="badge tone-warn">
                {t.results.reviewQueued(result.hitl_review_id)}
              </span>
            )}
          </div>
        </div>
        <div className="flex shrink-0 gap-2">
          <button type="button" onClick={onTrapDemo} className="btn-secondary px-3.5 py-2 text-xs">
            <Play className="h-3 w-3 fill-accent text-accent" />
            {t.results.trapDemo}
          </button>
          <button type="button" onClick={onReset} className="btn-primary px-3.5 py-2 text-xs">
            <Plus className="h-3.5 w-3.5" />
            {t.results.newAudit}
          </button>
        </div>
      </div>

      {audited && (audited.policy.kind === "sample" || audited.bill.kind === "sample") && (
        <div className="surface px-4 py-3">
          <p className="text-xs font-semibold text-muted">{t.pdf.crossCheck}</p>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {audited.policy.kind === "sample" && (
              <PdfLinks source={audited.policy} role="policy" />
            )}
            {audited.bill.kind === "sample" && <PdfLinks source={audited.bill} role="bill" />}
          </div>
        </div>
      )}

      {result.security_alerts.length > 0 && (
        <AlertBanner
          icon={ShieldAlert}
          title={
            result.security_alerts.some((a) => /injection/i.test(a))
              ? t.results.injectionTitle
              : t.results.noticeTitle
          }
        >
          {result.security_alerts.map((alert) => (
            <p key={alert}>{serverText(alert, lang)}</p>
          ))}
        </AlertBanner>
      )}

      <KpiCards result={result} atRiskCount={result.line_items.filter(isAtRisk).length} />

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)]">
        <LineItemTable
          items={result.line_items}
          selectedLineNo={selectedLineNo}
          onSelect={selectItem}
        />
        <div ref={inspectorRef} className="scroll-mt-28 lg:sticky lg:top-20">
          <InspectorPanel
            result={result}
            tab={tab}
            onTabChange={setTab}
            selectedLineNo={selectedLineNo}
            citationTag={citationTag}
            onCitationSelect={setCitationTag}
            onRegenerate={onRegenerate}
          />
        </div>
      </div>
    </motion.div>
  );
};
