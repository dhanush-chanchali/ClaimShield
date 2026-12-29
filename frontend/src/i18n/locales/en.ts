import type { FilterKey } from "../../lib/lineItems";
import type { SectionId } from "../../lib/scroll";
import type {
  AdmissionBudget,
  HITLReviewItem,
  LanguageCode,
  LineItemStatus,
} from "../../types";
import type { ProcedureChip } from "../planText";
import planner from "./planner.json";

/**
 * English is the reference dictionary: `Translations` is inferred from it, so a key that is
 * missing or misspelt in te.ts or hi.ts fails `npm run build`.
 */
export const en = {
  meta: {
    title: "ClaimShield: AI Health Insurance Policy & Hospital Bill Auditor",
  },

  nav: {
    sections: {
      overview: "Overview",
      planner: "Planner",
      workspace: "Workspace",
      governance: "Governance",
      metrics: "Metrics",
    } satisfies Record<SectionId, string>,
    sectionsLabel: "Sections",
    backToTop: "ClaimShield, back to top",
    languageLabel: "Language",
    cloud: "Cloud",
    localOnly: "Local-Only",
    privacyLabel: "Local-only privacy mode",
    cloudHint: "Cloud routing (personal details are still masked locally)",
    localOnlyHint: "Local-only mode: no cloud routing",
    toLight: "Switch to light mode",
    toDark: "Switch to dark mode",
    active: "Active",
    killSwitchOn: "Kill Switch ON",
    offline: "Offline",
    activeHint: "Gateway online",
    killSwitchHint: "New audits are stopped",
    offlineHint: "Gateway offline",
  },

  hero: {
    badge: "AI Policy & Bill Auditor · 25CS2207E",
    headline: "Catch hidden hospital overcharges",
    headlineAccent: "before you pay.",
    subtitle:
      "Every deduction is calculated in Python, tied to a policy page, and ready to appeal in your language.",
    start: "Start Auditing",
    trapDemo: "Try Trap Demo",
    pills: {
      math: "Zero AI Math",
      citations: "Page Citations",
      languages: "En/Te/Hi",
      injection: "Injection Shield",
    },
    scroll: "Scroll to explore",
    sceneLabel:
      "A ClaimShield emblem checks a policy with a ₹5,000 per day room cap against a hospital bill charging ₹9,000 per day, and flags the bill.",
    policyCard: "Policy Card",
    roomCap: "Room Cap",
    hospitalBill: "Hospital Bill",
    flagged: "Flagged",
    room: "Room",
    perDay: (amount: string) => `${amount}/day`,
    injectionBlocked: "Injection Blocked ✓",
    mathVerified: "Math Verified ✓",
  },

  how: {
    title: "How It Works",
    steps: {
      privacy: {
        title: "Privacy Mask",
        desc: "Names, phone numbers, Aadhaar, PAN and policy numbers in the bill become tokens on your own machine.",
      },
      rag: {
        title: "Hybrid Cited RAG",
        desc: "Policy search finds the clause behind each charge and links it to a page and section.",
      },
      math: {
        title: "Python Math Audit",
        desc: "Fixed Python tools work out room-rent deductions, duplicates and IRDAI non-payable items.",
      },
      appeal: {
        title: "Safe Appeal & HITL",
        desc: "Hidden instructions are stripped, high-value claims go to a person, and your appeal is drafted.",
      },
    },
  },

  planner: {
    extractedFrom: (file: string) => `Auto-extracted from ${file}`,
    limitsTitle: "Limits read from your policy",
    notInPdf: "Not specified in this PDF",
    limitRoom: "Room rent per day",
    limitIcu: "ICU per day",
    limitSum: "Sum insured",
    limitCopay: "Co-pay",
    limitProportionate: "Proportionate deduction",
    applies: "Applies",
    noLimit: "No daily limit",
    ofSum: (percent: number) => `${percent}% of sum insured`,
    atMost: (amount: string) => `at most ${amount}`,
    lowerOf: (first: string, second: string) => `lower of ${first} and ${second}`,
    enteredByYou: "Entered by you",
    categoryNote: (room: string) => `Your policy limits the type of room, not a rupee amount. Book: ${room}.`,
    excludedTitle: "This treatment is excluded",
    injectionNote: "This PDF contains text that tries to give instructions to software. It was ignored.",
    unreadableNote: (pages: string) => `Pages with no readable text (possibly scanned): ${pages}`,
    detailsTitle: "Your policy document",
    pagesRead: (pages: number) => `${pages} pages read`,
    noDetails: "No schedule details (name, numbers, dates) were found in this PDF.",
    fullText: (n: number) => `Full policy text (${n} clauses)`,
    searchClauses: "Search the policy text",
    noMatch: "No clause contains that.",
    pageRange: (from: number, to: number) => (from === to ? `p.${from}` : `p.${from}-${to}`),
    title: "Pre-Admission Budget & Coverage Planner",
    description:
      "Getting admitted tomorrow? Check your safe budget, max room rent, and exclusions before you check in.",
    policyTitle: "Your policy",
    policyDescription: "We read the limits from this PDF",
    useSample: "Use Sample Policy",
    treatment: "Planned treatment or reason",
    treatmentPlaceholder: "e.g. Knee replacement",
    chips: {
      surgery: "General Surgery",
      fever: "ICU / Fever",
      orthopedic: "Orthopedic",
      maternity: "Maternity",
    } satisfies Record<ProcedureChip, string>,
    stay: "Expected stay",
    days: (n: number) => `${n} day${n === 1 ? "" : "s"}`,
    roomRate: "Hospital room rate",
    perDay: (amount: string) => `${amount}/day`,
    capMark: (amount: string) => `Your limit: ${amount}`,
    bill: "Estimated total bill",
    billHint: "Ask the hospital for an estimate",
    sumInsured: "Sum insured",
    sumInsuredHint: "On your policy schedule",
    copay: "Co-pay",
    copayAgeHint: (percent: number, age: number) => `Enter ${percent} if the patient is ${age} or older`,
    copayHint: "Leave empty to use the policy's",
    check: "Check My Margin",
    checking: "Reading policy…",
    needPolicy: "Add your policy or use the sample to start.",
    emptyTitle: "Know your limits before you check in",
    emptyBody:
      "Add your policy PDF to see your room limit, what the insurer may pay, and what you may owe.",
    errorTitle: "Could not check this policy",
    budgetTitle: "Safe Budget Margin",
    safeRoom: "Safe room limit",
    safeRoomTotal: (total: string, days: string) => `${total} for ${days}`,
    noRoomLimit: "The policy does not state one",
    insurerPays: "Estimated insurer pays",
    ofBill: (total: string) => `of a ${total} bill`,
    youPay: "Your out-of-pocket",
    youPayShare: (percent: number) => `${percent}% of the bill`,
    status: {
      WITHIN_LIMIT: "Within limit",
      NEAR_LIMIT: "Near limit",
      OVER_LIMIT: "Over limit",
    } satisfies Record<NonNullable<AdmissionBudget["margin_status"]>, string>,
    penaltyActive: "Over limit: penalty active!",
    limitMark: "Limit",
    roomUsage: (percent: number) => `Your room uses ${percent}% of the daily limit`,
    billUsage: (percent: number) => `This bill uses ${percent}% of what the insurer can pay`,
    coverLeft: (amount: string) => `Cover left this policy year: ${amount}, if you have no other claims.`,
    icuLimit: (amount: string) => `ICU limit: ${amount} a day.`,
    assumption: (percent: number) =>
      `An estimate, not a promise. It treats ${percent}% of non-room charges as doctor and surgery fees, and leaves out non-payable items.`,
    billBelowRoom: "The room alone costs more than your estimated bill, so we used the room total.",
    waitingCaveat: "These figures assume the waiting period for this treatment is over. If it is not, the insurer may pay nothing.",
    calculation: "Show the calculation",
    calc: {
      total: "Total bill",
      roomExcess: "Room rent over the limit",
      feeCut: "Cut in doctor and surgery fees",
      copay: "Your co-pay",
      overLimit: "Above the most this policy pays",
      insurer: "Insurer pays",
    },
    pickSum: "Which sum insured do you have?",
    pickSumBody: "This policy is sold with several. Your room limit depends on yours, so pick it to see your budget.",
    trapTitle: "Room-rent trap",
    trapBody: (rate: string, cap: string, percent: string) =>
      `Picking a ${rate}/day room over your ${cap}/day cap triggers proportionate deduction. Your insurer may cut about ${percent}% from doctor and surgery fees too!`,
    trapBodyRoomOnly: (rate: string, cap: string) =>
      `A ${rate}/day room is over your ${cap}/day cap. You pay the difference for every day you stay.`,
    trapRoom: "Room rent you pay",
    trapRate: "Share cut",
    trapFees: "Cut in doctor and surgery fees",
    trapTotal: "Extra cost of this room",
    checkedBy: "Python formula:",
    coveredTitle: "What WILL Be Covered",
    notCoveredTitle: "What Will NOT Be Covered",
    showWording: (tag: string, item: string) => `Show policy wording ${tag} for ${item}`,
    wording: "In the policy",
    nothingFound: "This policy does not list any.",
    warningsTitle: "Waiting Periods & Sub-Limits",
    affectsYou: "Affects your treatment",
    notStatedTitle: "This policy does not say. Ask your insurer about:",
    checklistTitle: "Before You Go: Checklist",
    checklistDone: (done: number, total: number) => `${done} of ${total} done`,
    resetChecklist: "Clear ticks",
  },

  pdf: {
    samplePolicy: "Sample Policy PDF",
    sampleBill: "Sample Bill PDF",
    yourPdf: "Your PDF",
    view: "View",
    download: "Download",
    crossCheck: "Cross-check original PDF",
    viewLabel: (name: string) => `View ${name}`,
    downloadLabel: (name: string) => `Download ${name}`,
  },

  chat: {
    openPage: (page: number) => `Open the PDF at page ${page}`,
    mic: "Speak your question",
    micStop: "Stop listening",
    micUnsupported: "Voice typing is not supported in this browser",
    micLocalOnly: "Voice typing is off in Local-Only mode, because the browser may send audio online",
    listening: "Listening…",
    audioNote: "Your browser may send the audio to its speech service.",
    micDenied: "Microphone access is blocked. Allow it in your browser settings.",
    micFailed: "Voice typing did not work. Please type your question.",
    speak: "Read aloud",
    stopSpeaking: "Stop reading",
    noVoice: "This device has no voice for this language",
    open: "Ask Policy AI",
    title: "Policy Assistant",
    close: "Close",
    active: (file: string, pages: number) => `Active: ${file} · ${pages} pages indexed`,
    noPolicy: "No policy loaded yet. Upload one to ask questions about it.",
    upload: "Upload policy PDF",
    change: "Change PDF",
    useSample: "Use sample policy",
    reading: "Reading the PDF…",
    intro: "I answer only from this PDF and show the page and lines I used.",
    starters: [
      "What is my max room rent per day?",
      "Are gloves and masks covered?",
      "What is the waiting period?",
      "Is dental covered?",
    ],
    placeholder: "Ask about your policy…",
    send: "Send",
    thinking: "Looking through your policy",
    proof: (page: number, lines: string) => `Page ${page} · Lines ${lines}`,
    notFound: "Not found in uploaded PDF",
    blocked: "Blocked for safety",
    byLlm: "Worded by AI, checked against the quotes",
    byLocal: "Found on this device, no AI",
  },

  plan: planner.en,

  workspace: {
    title: "Upload your policy and hospital bill",
    description: "Drop in both PDFs, or load the trap demo to see a complete audit.",
    policyTitle: "Insurance Policy",
    policyDescription: "Policy wording, limits and exclusions",
    policyHint: "PDF only",
    billTitle: "Hospital Bill",
    billDescription: "Itemized final bill",
    billHint: "PDF only · scanned for hidden instructions",
    analyze: "Analyze Claim",
    loadTrapDemo: "Load Trap Demo (1-Click)",
    attachBoth: "Attach both PDFs to analyze your own claim.",
    errorTitle: "Unable to complete the audit",
    unexpectedError: "The audit failed unexpectedly.",
  },

  upload: {
    attached: "Attached",
    dropPrompt: "Drop your PDF here or ",
    browse: "browse",
    sample: (name: string) => `Sample: ${name}`,
    notPdf: (name: string) => `${name} is not a PDF.`,
    remove: (name: string) => `Remove ${name}`,
    uploadLabel: (title: string) => `Upload ${title}`,
    pickSample: "Or pick a synthetic sample",
    selectSample: "Select a sample…",
  },

  progress: {
    title: "Auditing your bill against the policy",
    starting: "Starting the audit…",
    reading: "Reading PDFs, masking details and checking charges…",
    steps: {
      pii_mask: "Personal details masked",
      retrieve: "Clauses found",
      route_tools: "Charges checked",
    },
  },

  results: {
    rulesEngine: "Checked by Python rules, no AI model",
    title: "Claim Audit Report",
    against: (billId: string, policyId: string) => `${billId} against ${policyId}`,
    masked: (n: number) => `${n} personal details masked`,
    tier: (name: string) => `Tier: ${name}`,
    tiers: {
      frontier_hosted: "Frontier cloud model",
      rag_pipeline: "RAG pipeline",
      local_small_ft: "Local small model",
    },
    costCapReached: "Cost cap reached",
    reviewQueued: (id: string) => `Human review queued · ${id}`,
    trapDemo: "Trap Demo",
    newAudit: "New Audit",
    injectionTitle: "Prompt Injection Blocked",
    noticeTitle: "Audit notice",
  },

  kpi: {
    readiness: "Claim Readiness Score",
    readinessLabel: (score: number) => `Claim readiness score ${score} out of 100`,
    billed: "Total Billed",
    billedNote: (n: number) => `${n} itemized charges`,
    covered: "Estimated Covered",
    coveredNote: (pct: number) => `${pct}% of the bill`,
    atRisk: "At Risk / Potential Savings",
    atRiskNote: (n: number) => `${n} line item${n === 1 ? "" : "s"} flagged`,
    decisions: {
      APPROVE: "Ready to approve",
      PARTIAL_DEDUCTION: "Partial deduction",
      FLAG_DUPLICATE: "Duplicate charges found",
      REQUEST_DOCS: "Documents needed",
    },
  },

  table: {
    title: "Line-Item Audit",
    hint: "Select a row to see the policy clause behind it.",
    filterLabel: "Filter line items",
    filters: {
      ALL: "All",
      AT_RISK: "At Risk",
      NON_PAYABLE: "Non-Payable",
      DUPLICATES: "Duplicates",
    } satisfies Record<FilterKey, string>,
    item: "Item",
    billed: "Billed",
    covered: "Covered",
    verdict: "Verdict",
    citation: "Citation",
    total: "Total",
    empty: "No line items match this filter.",
    showClause: (tag: string, item: string) => `Show policy clause ${tag} for ${item}`,
    verdicts: {
      COVERED: "Covered",
      PARTIAL: "Partial",
      LIKELY_REJECTED: "Likely Rejected",
      NEEDS_REVIEW: "Needs Review",
    } satisfies Record<LineItemStatus, string>,
    categories: {
      room_rent: "Room rent",
      icu_rent: "ICU rent",
      associated_medical: "Associated medical",
      consumables: "Consumables",
      pharmacy: "Pharmacy",
      diagnostics: "Diagnostics",
      implants: "Implants",
      surgical_package: "Surgical package",
      other: "Other",
    },
  },

  inspector: {
    label: "Audit details",
    citations: "Citation Evidence",
    docs: "Missing Docs",
    appeal: "Appeal Letter",
    checkedBy: "Checked by",
    match: (pct: number) => `${pct}% match`,
    noExcerpt: "No excerpt was returned for this clause.",
    source: "Source:",
    selectItem: "Select a line item to see its policy clause.",
    allClauses: "All cited clauses",
    showOriginal: "Show the original English text",
    originalBill: "On the bill",
    originalPolicy: "In the policy",
  },

  docs: {
    unchecked: "Not checked",
    uncheckedCount: (n: number) =>
      `The bill does not mention ${n} required document${n === 1 ? "" : "s"}. Check you have ${
        n === 1 ? "it" : "them"
      }.`,
    notRequired: "Not required",
    present: "Present",
    missing: "Missing",
    allPresent: "All required claim documents are present.",
    missingCount: (n: number) =>
      `${n} required document${
        n === 1 ? " is" : "s are"
      } missing. Attach before submitting the claim.`,
  },

  appeal: {
    languageNames: { en: "English", te: "Telugu", hi: "Hindi" } satisfies Record<
      LanguageCode,
      string
    >,
    draftDisputing: (language: string) => `${language} draft disputing `,
    rerun: (language: string) => `Re-run audit for a ${language} letter`,
    subjectLine: (subject: string) => `Subject: ${subject}`,
    copy: "Copy",
    copied: "Copied!",
    copyFailed: "Copy failed",
    download: "Download .txt",
  },

  governance: {
    title: "Human review and safety controls",
    description: "Usage and cost, high-value claims waiting for sign-off, and the emergency stop.",
    refresh: "Refresh",
    errorTitle: "Governance request failed",
    requests: "Requests",
    requestsNote: (rpm: number) => `Limit ${rpm} per minute`,
    tokens: "Tokens (est.)",
    tokensNote: (tokensIn: string, tokensOut: string) => `${tokensIn} in · ${tokensOut} out`,
    cost: "Cost (simulated)",
    costNote: (pct: string, cap: string) => `${pct}% of ${cap} daily cap`,
    injections: "Injections Blocked",
    injectionsNote: (n: number) => `In the last ${n} request${n === 1 ? "" : "s"}`,
  },

  queue: {
    title: "Human Review Queue",
    description: (threshold: string) =>
      `Claims of ${threshold} or more with deductions or missing documents.`,
    pending: (n: number) => `${n} pending`,
    empty: "No claims waiting. Run the trap demo to add one.",
    billed: "Billed",
    atRisk: "At Risk",
    readiness: (score: number) => `Readiness ${score}/100`,
    statuses: {
      PENDING: "Pending",
      APPROVED: "Approved",
      OVERRIDDEN: "Overridden",
    } satisfies Record<HITLReviewItem["status"], string>,
    notePlaceholder: "Reviewer note (optional)",
    noteLabel: (billId: string) => `Reviewer note for ${billId}`,
    noteTooShort: (min: number) => `Use at least ${min} characters`,
    approve: "Approve",
    override: "Override",
  },

  killSwitch: {
    title: "Emergency Kill Switch",
    on: "ON: audits halted",
    off: "Off",
    onDescription: (reason: string) => `New audits are blocked. Reason: ${reason}`,
    noReason: "not given",
    offDescription: "Stops every new audit at the gateway straight away.",
    activate: "Activate Kill Switch",
    resume: "Resume Audits",
    confirmActivate: "Activate the kill switch?",
    confirmResume: "Resume audits?",
    activateBody: "Every new audit will be refused until you resume.",
    resumeBody: "The gateway will start accepting new audits again.",
    reason: "Reason",
    cancel: "Cancel",
    updating: "Updating…",
  },

  metrics: {
    title: "Release progress, v0.1 → v1.0",
    description: "Recorded benchmark results from docs/release_log.md. These are not live figures.",
    headlines: {
      accuracy: {
        label: "Rule accuracy without hints",
        note: "100% when told each item's category (same 35 items)",
      },
      retrieval: { label: "Hybrid RAG Hit@3", note: "0.452 similarity floor before refusing" },
      redTeam: { label: "Red-Team Attacks Blocked", note: "0% false positives" },
      routing: {
        label: "Router Cost Reduction",
        note: "Estimates only: no frontier model was called",
      },
    },
    releases: {
      "v0.1": {
        milestone: "Foundation, Tokenizer Lab & Golden Set",
        result: "91.43% Acc · 4.25x TE Tax",
        detail:
          "Provider-agnostic client + Ollama fallback, 35-item golden set, EN/TE/HI tokenizer cost budget.",
      },
      "v0.2": {
        milestone: "Model Families, Attention & Sampling Sweep",
        result: "94.29% JSON · 0 Over-Refusal",
        detail:
          "BERT 100% bill tagging (26.4 ms), Flan-T5 58.48% key-term retention, T <= 0.2 locked via ADR-001.",
      },
      "v0.3": {
        milestone: "PII Masking & Grounded Hybrid RAG",
        result: "100% Hit@3 · 100% HNSW Recall",
        detail:
          "Local reversible PII masking, section-aware 256/40 chunking, refusal threshold 0.452 (ADR-002).",
      },
      "v0.4": {
        milestone: "Tool Calling, Red-Team & LLM-as-a-Judge",
        result: "13/13 Blocked · LLM judge 93%",
        detail:
          "Deterministic Python math tools (91.43% exact ₹ match), white-text PDF injection defense, GitHub CI.",
      },
      "v0.5": {
        milestone: "LoRA/QLoRA, DPO & 3-Tier Learned Router",
        result: "65.6% Cost Cut · 96% Routing",
        detail:
          "0.094% trainable LoRA adapter (409 KB), 3-tier router ($5.93/1k vs $17.25/1k Frontier), ADR-003.",
      },
      "v1.0": {
        milestone: "Production Microservices, MCP & Governance",
        result: "Production build · 0 lint errors",
        detail:
          "3 FastAPI services, Langfuse tracing, MCP server, non-root Docker, AWS Terraform, Trivy/Checkov CI.",
      },
    },
    adrs: {
      "ADR-001": {
        title: "Generation Defaults",
        decision: "Temperature 0.0; retries at 0.2, Top-k 20, Top-p 0.85",
        rationale:
          "Eliminated formatting errors (0) and over-refusals (0) while keeping 94.29% strict JSON validity.",
      },
      "ADR-002": {
        title: "Hybrid RAG & Section-Aware Chunking",
        decision: "256/40 section-aware chunks + RRF + 0.452 refusal gate",
        rationale:
          "Lifted dense Hit@3 from 33.33% to 93.33%; Hybrid RRF reached 100% Hit@3 with 0.62 ms HNSW.",
      },
      "ADR-003": {
        title: "Adaptation & 3-Tier Learned Routing",
        decision: "Local LoRA / Hybrid RAG / Frontier API with Privacy override",
        rationale:
          "Cuts daily audit spend by 65.6% ($5.93 vs $17.25 per 1k audits) with $0 zero-retention local mode.",
      },
    },
  },

  footer: "ClaimShield v1.0 · Course 25CS2207E · Synthetic test data only",
};

export type Translations = typeof en;
