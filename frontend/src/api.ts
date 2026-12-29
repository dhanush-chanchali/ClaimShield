import {
  FullBillAuditResponse,
  GovernanceDashboardData,
  LanguageCode,
  PolicyChatReply,
  PolicyDoc,
  PreAdmissionPlan,
} from "./types";

const BASE_URL = import.meta.env.VITE_GATEWAY_URL || "";

export interface HealthResponse {
  service: string;
  version: string;
  status: string;
  kill_switch_enabled: boolean;
  indexed_chunks?: number;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${BASE_URL}/health`);
  if (!res.ok) throw new Error("Health check failed");
  return res.json();
}

/** A bundled synthetic PDF, to check cited pages and lines against. */
export function samplePdfUrl(name: string, download = false): string {
  const id = encodeURIComponent(name.replace(/\.pdf$/, ""));
  return `${BASE_URL}/api/sample-pdf/${id}${download ? "?download=true" : ""}`;
}

export async function fetchSamples(): Promise<{ policies: string[]; bills: string[] }> {
  const res = await fetch(`${BASE_URL}/v1/samples`);
  if (!res.ok) throw new Error("Failed to load sample PDFs");
  return res.json();
}

/** Ask for a new random synthetic bill, so every demo run audits a different claim. */
export async function fetchDemoSample(): Promise<{ policy: string; bill: string }> {
  const res = await fetch(`${BASE_URL}/v1/samples/demo`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to prepare a demo bill");
  return res.json();
}

export async function runFullAudit(params: {
  policyFile: File | null;
  billFile: File | null;
  samplePolicy: string;
  sampleBill: string;
  language: LanguageCode;
  privacyMode: boolean;
}): Promise<FullBillAuditResponse> {
  const form = new FormData();
  if (params.policyFile) form.append("policy_file", params.policyFile);
  if (params.billFile) form.append("bill_file", params.billFile);
  form.append("sample_policy", params.samplePolicy);
  form.append("sample_bill", params.sampleBill);
  form.append("language", params.language);
  form.append("privacy_mode", String(params.privacyMode));

  const res = await fetch(`${BASE_URL}/v1/audit/full`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Audit request failed (${res.status})`);
  }
  return res.json();
}

export async function runStreamingSampleAudit(
  params: {
    samplePolicy: string;
    sampleBill: string;
    language: LanguageCode;
    privacyMode: boolean;
  },
  onStage: (step: string, message: string) => void
): Promise<FullBillAuditResponse> {
  const form = new FormData();
  form.append("sample_policy", params.samplePolicy);
  form.append("sample_bill", params.sampleBill);
  form.append("language", params.language);
  form.append("privacy_mode", String(params.privacyMode));

  const res = await fetch(`${BASE_URL}/v1/audit/stream`, {
    method: "POST",
    body: form,
  });
  if (!res.ok || !res.body) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Streaming audit failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult: FullBillAuditResponse | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const events = buffer.split("\n\n");
    buffer = events.pop() || "";

    for (const block of events) {
      const evLine = block.split("\n").find((l) => l.startsWith("event:"));
      const dataLine = block.split("\n").find((l) => l.startsWith("data:"));
      if (!evLine || !dataLine) continue;
      const evType = evLine.replace("event:", "").trim();
      const payload = JSON.parse(dataLine.replace("data:", "").trim());
      if (evType === "stage") {
        onStage(payload.step, payload.message);
      } else if (evType === "complete") {
        finalResult = payload as FullBillAuditResponse;
      }
    }
  }

  if (!finalResult) {
    throw new Error("Stream ended before complete audit report was received.");
  }
  return finalResult;
}

async function readJson<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    // A list here means a field was out of range, which has no wording of its own.
    throw new Error(typeof err.detail === "string" && err.detail ? err.detail : fallback);
  }
  return res.json();
}

/** Index a PDF (or a bundled sample) by page and line, and get its `doc_id`. */
export async function uploadPolicy(policy: File | string): Promise<PolicyDoc> {
  const form = new FormData();
  if (typeof policy === "string") form.append("sample_policy", policy);
  else form.append("policy_file", policy);
  const res = await fetch(`${BASE_URL}/api/policy/upload`, { method: "POST", body: form });
  return readJson(res, "Could not read this policy PDF.");
}

export async function askPolicy(body: {
  doc_id: string;
  question: string;
  lang: LanguageCode;
  history: Array<{ role: "user" | "assistant"; content: string }>;
  privacy_mode: boolean;
}): Promise<PolicyChatReply> {
  const res = await fetch(`${BASE_URL}/api/policy/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return readJson(res, "The question could not be answered.");
}

export async function fetchPreAdmissionPlan(params: {
  docId: string;
  procedure: string;
  days: number;
  roomRate: number;
  totalBill: number | null;
  copayPercent: number | null;
  sumInsured: number | null;
  language: LanguageCode;
  privacyMode: boolean;
}): Promise<PreAdmissionPlan> {
  const form = new FormData();
  form.append("doc_id", params.docId);
  if (params.procedure) form.append("planned_procedure", params.procedure);
  form.append("expected_days", String(params.days));
  form.append("hospital_room_rate", String(params.roomRate));
  if (params.totalBill) form.append("estimated_total_bill", String(params.totalBill));
  if (params.copayPercent !== null) form.append("copay_percent", String(params.copayPercent));
  if (params.sumInsured) form.append("sum_insured", String(params.sumInsured));
  form.append("lang", params.language);
  form.append("privacy_mode", String(params.privacyMode));

  const res = await fetch(`${BASE_URL}/api/pre-admission-plan`, { method: "POST", body: form });
  return readJson(res, "The plan could not be prepared.");
}

export async function fetchGovernanceDashboard(): Promise<GovernanceDashboardData> {
  const res = await fetch(`${BASE_URL}/v1/admin/governance`);
  if (!res.ok) throw new Error("Failed to load governance dashboard");
  return res.json();
}

export async function toggleKillSwitch(enabled: boolean, reason: string): Promise<void> {
  const res = await fetch(`${BASE_URL}/v1/admin/kill-switch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled, reason }),
  });
  if (!res.ok) throw new Error("Failed to update kill switch");
}

export async function resolveHitlDecision(
  reviewId: string,
  action: "APPROVE" | "OVERRIDE",
  reviewerNote: string
): Promise<void> {
  const res = await fetch(`${BASE_URL}/v1/admin/hitl/${reviewId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, reviewer_note: reviewerNote }),
  });
  if (!res.ok) throw new Error("Failed to resolve HITL queue item");
}
