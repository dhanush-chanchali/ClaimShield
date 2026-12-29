import { AuditedLineItem, LineItemStatus } from "../types";

export type FilterKey = "ALL" | "AT_RISK" | "NON_PAYABLE" | "DUPLICATES";

export const FILTERS: Array<{
  key: FilterKey;
  matches: (item: AuditedLineItem) => boolean;
}> = [
  { key: "ALL", matches: () => true },
  {
    key: "AT_RISK",
    matches: (i) => i.status !== "COVERED" || i.disallowed_inr > 0,
  },
  {
    // Consumables paid through a rider use the same tool, so also require a deduction.
    key: "NON_PAYABLE",
    matches: (i) => i.tool_used === "check_irdai_non_payable" && i.disallowed_inr > 0,
  },
  {
    key: "DUPLICATES",
    matches: (i) => i.tool_used === "detect_duplicate_charges",
  },
];

export const STATUS_TONES: Record<LineItemStatus, string> = {
  COVERED: "tone-ok",
  PARTIAL: "tone-warn",
  NEEDS_REVIEW: "tone-warn",
  LIKELY_REJECTED: "tone-bad",
};
