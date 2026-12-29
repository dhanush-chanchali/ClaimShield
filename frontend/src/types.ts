export type LanguageCode = "en" | "te" | "hi";

export type LineItemStatus = "COVERED" | "PARTIAL" | "LIKELY_REJECTED" | "NEEDS_REVIEW";

export interface CitationItem {
  tag: string;
  page: number;
  section: string;
  doc_id: string;
  score: number;
  excerpt: string;
}

export interface AuditedLineItem {
  line_no: number;
  category: string;
  description: string;
  billed_inr: number;
  disallowed_inr: number;
  payable_inr: number;
  status: LineItemStatus;
  citation_tag: string;
  reason: string;
  tool_used?: string | null;
}

export interface MissingDocEntry {
  /** False when the bill gives no evidence either way. */
  verified?: boolean;
  document: string;
  present: boolean;
  required: boolean;
  clause: string;
}

export interface AppealLetter {
  bill_id: string;
  policy_id: string;
  language: LanguageCode;
  subject: string;
  salutation: string;
  body: string;
  disputed_amount_inr: number;
  cited_clauses: string[];
  fallback_used: boolean;
}

export interface FullBillAuditResponse {
  trace_id: string;
  bill_id: string;
  policy_id: string;
  language: LanguageCode;
  privacy_mode: boolean;
  route_tier: string;
  degraded_mode: boolean;
  claim_readiness_score: number;
  overall_decision: string;
  total_billed_inr: number;
  total_disallowed_inr: number;
  net_payable_inr: number;
  summary: string;
  line_items: AuditedLineItem[];
  citations: CitationItem[];
  missing_docs_checklist: MissingDocEntry[];
  pii_masked_counts: Record<string, number>;
  security_alerts: string[];
  appeal_letter: AppealLetter;
  hitl_review_id?: string | null;
  estimated_cost_usd: number;
  latency_ms: number;
}

export interface HITLReviewItem {
  review_id: string;
  trace_id: string;
  bill_id: string;
  policy_id: string;
  total_billed_inr: number;
  total_disallowed_inr: number;
  claim_readiness_score: number;
  overall_decision: string;
  flagged_reason: string;
  status: "PENDING" | "APPROVED" | "OVERRIDDEN";
  reviewer_note?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export interface TraceSpan {
  name: string;
  metadata: Record<string, unknown>;
}

export interface TraceSummary {
  trace_id: string;
  name: string;
  started_at: string;
  route_tier: string;
  privacy_mode: boolean;
  total_latency_ms: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_cost_usd: number;
  status: string;
  sink: string;
  span_count: number;
  spans?: TraceSpan[];
}

export interface GovernanceDashboardData {
  governance: {
    kill_switch_enabled: boolean;
    kill_switch_reason?: string | null;
    kill_switch_updated_at?: string | null;
    rate_limit_rpm: number;
    daily_cost_cap_usd: number;
    daily_spend_usd: number;
    hitl_threshold_inr: number;
    hitl_pending_count: number;
    hitl_queue: HITLReviewItem[];
  };
  observability: {
    langfuse_connected: boolean;
    active_sink: string;
    total_requests: number;
    total_tokens_in: number;
    total_tokens_out: number;
    total_cost_usd: number;
    daily_cost_cap_usd: number;
    budget_utilization_pct: number;
    tier_breakdown: Record<string, number>;
    recent_traces: TraceSummary[];
  };
}

/** Whole rupees. Mirrors AdmissionBudget in services/gateway/pre_admission.py. */
export interface AdmissionBudget {
  total_bill: number;
  room_total: number;
  safe_room_total: number | null;
  excess_room_per_day: number;
  room_excess_total: number;
  proportionate_deduction_applies: boolean;
  deduction_percent: number;
  associated_fees: number;
  associated_fee_deduction: number;
  copay_amount: number;
  over_payout_limit: number;
  estimated_insurer_payout: number;
  estimated_out_of_pocket: number;
  policy_year_margin: number | null;
  usage_percent: number | null;
  margin_driver: "ROOM" | "BILL" | null;
  margin_status: "WITHIN_LIMIT" | "NEAR_LIMIT" | "OVER_LIMIT" | null;
}

export type PlanParams = Record<string, string | number>;

export interface LineRef {
  page: number;
  line_start: number;
  line_end: number;
  /** The page's own words on those lines. */
  quote: string;
}

export interface PlanCitation extends LineRef {
  tag: string;
  section: string | null;
  doc_id: string;
}

/**
 * Plan items carry a code and its values. The UI words them from locales/planner.json, so they
 * follow the language switch; the gateway also returns them as text, which the UI does not use.
 */
export interface PlanItem {
  code: string;
  params: PlanParams;
  citation: PlanCitation | null;
}

export interface CitedPlanItem extends PlanItem {
  citation: PlanCitation;
}

export interface PolicyDetail {
  code: string;
  value: string;
  page: number;
}

export interface PolicyClause {
  ref: string | null;
  title: string;
  page: number;
  end_page: number;
  text: string;
}

export type RoomCategory = "any_room" | "single_private_ac" | "twin_sharing" | "shared";

/** A policy that has been read and indexed by page and line. */
export interface PolicyDoc {
  doc_id: string;
  filename: string;
  page_count: number;
  line_count: number;
  unreadable_pages: number[];
  security_flag: boolean;
  details: PolicyDetail[];
}

export interface ChatCitation extends LineRef {
  relevance_score: number;
}

export interface PolicyChatReply {
  answer: string;
  /** Language of the answer; the question's script can override the selected one. */
  answer_lang?: LanguageCode;
  supported: boolean;
  citations: ChatCitation[];
  security_flag: boolean;
  provider_used: "llm" | "local_extractive";
}

export interface PreAdmissionPlan extends AdmissionBudget {
  policy_id: string;
  doc_id: string;
  filename: string;
  security_flag: boolean;
  page_count: number;
  unreadable_pages: number[];
  policy_details: PolicyDetail[];
  policy_clauses: PolicyClause[];
  needs_sum_insured: boolean;
  room_cap_at_most: number | null;
  room_category: RoomCategory | null;
  icu_cap_percent: number | null;
  icu_cap_at_most: number | null;
  sum_insured_source: PlanCitation | null;
  room_rent_source: PlanCitation | null;
  icu_source: PlanCitation | null;
  copay_source: PlanCitation | null;
  proportionate_source: PlanCitation | null;
  procedure_excluded: boolean;
  planned_procedure: string | null;
  sum_insured_limit: number | null;
  sum_insured_options: number[];
  max_room_rent_per_day: number | null;
  room_cap_percent: number | null;
  icu_cap_per_day: number | null;
  payout_limit: number | null;
  has_proportionate_clause: boolean;
  copay_percent: number;
  policy_copay_percent: number | null;
  policy_copay_min_age: number | null;
  associated_fee_percent: number;
  covered_items: Array<CitedPlanItem & { note_code: string }>;
  not_covered_items: CitedPlanItem[];
  sub_limits_and_waiting: Array<CitedPlanItem & { applies_to_procedure: boolean }>;
  pre_admission_checklist: PlanItem[];
  not_stated: Array<{ code: string }>;
  refusal_note: string | null;
}
