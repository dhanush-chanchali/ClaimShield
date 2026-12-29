import React from "react";
import { motion } from "framer-motion";
import { useLanguage } from "../../i18n/LanguageContext";
import { FullBillAuditResponse } from "../../types";
import { Segmented } from "../ui/Segmented";
import { AppealTab } from "./AppealTab";
import { CitationTab } from "./CitationTab";
import { DocumentsTab } from "./DocumentsTab";

export type InspectorTab = "citations" | "docs" | "appeal";

interface Props {
  result: FullBillAuditResponse;
  tab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  selectedLineNo: number | null;
  citationTag: string | null;
  onCitationSelect: (tag: string) => void;
  onRegenerate: () => void;
}

export const InspectorPanel: React.FC<Props> = ({
  result,
  tab,
  onTabChange,
  selectedLineNo,
  citationTag,
  onCitationSelect,
  onRegenerate,
}) => {
  const { t } = useLanguage();
  const missingCount = result.missing_docs_checklist.filter((d) => d.required && !d.present).length;
  const tabs: Array<{ key: InspectorTab; label: string; count?: number }> = [
    { key: "citations", label: t.inspector.citations },
    { key: "docs", label: t.inspector.docs, count: missingCount },
    { key: "appeal", label: t.inspector.appeal },
  ];

  return (
    <div className="surface overflow-hidden">
      <div className="border-b border-line p-2">
        <Segmented
          role="tablist"
          aria-label={t.inspector.label}
          options={tabs.map(({ key, label, count }) => ({
            key,
            label: (
              <>
                {label}
                {Boolean(count) && (
                  <span className="ml-1 rounded-full bg-rose-600 px-1.5 text-3xs font-semibold tabular-nums text-white">
                    {count}
                  </span>
                )}
              </>
            ),
          }))}
          value={tab}
          onChange={onTabChange}
          itemProps={(key, selected) => ({
            role: "tab",
            id: `inspector-tab-${key}`,
            "aria-selected": selected,
            "aria-controls": "inspector-panel",
          })}
          className="!grid grid-cols-3"
          itemClassName="px-1.5 py-2 text-xs"
        />
      </div>

      <div
        role="tabpanel"
        id="inspector-panel"
        aria-labelledby={`inspector-tab-${tab}`}
        className="max-h-[70vh] overflow-y-auto p-5"
      >
        <motion.div
          key={tab}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
        >
          {tab === "citations" && (
            <CitationTab
              lineItem={result.line_items.find((i) => i.line_no === selectedLineNo) ?? null}
              citations={result.citations}
              activeTag={citationTag}
              onSelect={onCitationSelect}
            />
          )}
          {tab === "docs" && <DocumentsTab documents={result.missing_docs_checklist} />}
          {tab === "appeal" && (
            <AppealTab letter={result.appeal_letter} onRegenerate={onRegenerate} />
          )}
        </motion.div>
      </div>
    </div>
  );
};
