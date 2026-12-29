import React, { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";
import { formatInr } from "../../lib/format";
import { HITLReviewItem } from "../../types";

export type HitlAction = "APPROVE" | "OVERRIDE";

interface Props {
  items: HITLReviewItem[];
  pendingCount: number;
  thresholdInr: number;
  busyId: string | null;
  onDecide: (reviewId: string, action: HitlAction, note: string) => void;
}

const STATUS_TONES: Record<HITLReviewItem["status"], string> = {
  PENDING: "tone-warn",
  APPROVED: "tone-ok",
  OVERRIDDEN: "tone-bad",
};

/** Stored by the gateway, so always sent in English; `serverText` translates them for display. */
const DEFAULT_NOTES: Record<HitlAction, string> = {
  APPROVE: "Citations and deductions checked by reviewer.",
  OVERRIDE: "Manual override applied by reviewer.",
};

const MIN_NOTE_LENGTH = 3; // the gateway rejects shorter notes

const DecisionControls: React.FC<{
  item: HITLReviewItem;
  busy: boolean;
  onDecide: Props["onDecide"];
}> = ({ item, busy, onDecide }) => {
  const { t } = useLanguage();
  const [note, setNote] = useState("");
  const trimmed = note.trim();
  const tooShort = trimmed.length > 0 && trimmed.length < MIN_NOTE_LENGTH;
  const decide = (action: HitlAction) =>
    onDecide(item.review_id, action, trimmed || DEFAULT_NOTES[action]);

  return (
    <div className="flex w-full flex-col gap-2 lg:w-60">
      <input
        type="text"
        value={note}
        maxLength={500}
        onChange={(e) => setNote(e.target.value)}
        placeholder={t.queue.notePlaceholder}
        aria-label={t.queue.noteLabel(item.bill_id)}
        aria-invalid={tooShort}
        className="field w-full px-3 py-2 text-xs"
      />
      {tooShort && (
        <span className="text-2xs text-rose-700 dark:text-rose-400">
          {t.queue.noteTooShort(MIN_NOTE_LENGTH)}
        </span>
      )}
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          disabled={busy || tooShort}
          onClick={() => decide("APPROVE")}
          className="btn-primary px-3 py-2 text-xs"
        >
          {t.queue.approve}
        </button>
        <button
          type="button"
          disabled={busy || tooShort}
          onClick={() => decide("OVERRIDE")}
          className="btn-secondary px-3 py-2 text-xs"
        >
          {t.queue.override}
        </button>
      </div>
    </div>
  );
};

export const HitlQueue: React.FC<Props> = ({
  items,
  pendingCount,
  thresholdInr,
  busyId,
  onDecide,
}) => {
  const { lang, t } = useLanguage();

  return (
    <div className="surface overflow-hidden">
      <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <h3 className="text-base font-semibold tracking-tight text-ink">{t.queue.title}</h3>
          <p className="text-xs text-muted">{t.queue.description(formatInr(thresholdInr))}</p>
        </div>
        <span className={`badge tabular-nums ${pendingCount > 0 ? "tone-warn" : "tone-ok"}`}>
          {t.queue.pending(pendingCount)}
        </span>
      </div>

      {items.length === 0 ? (
        <div className="flex flex-col items-center gap-3 px-5 py-14 text-center text-sm text-muted">
          <ShieldCheck className="h-7 w-7 text-accent" strokeWidth={1.5} />
          {t.queue.empty}
        </div>
      ) : (
        <ul className="max-h-[560px] divide-y divide-line overflow-y-auto">
          {items.map((item) => (
            <li
              key={item.review_id}
              className="flex flex-col gap-4 px-5 py-5 sm:px-6 lg:flex-row lg:items-start lg:gap-8"
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <p className="break-all text-sm font-semibold text-ink">{item.bill_id}</p>
                  <span className={`badge ${STATUS_TONES[item.status]}`}>
                    {t.queue.statuses[item.status]}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-muted">{serverText(item.flagged_reason, lang)}</p>
                <p className="mt-1 text-xs tabular-nums text-muted">
                  {item.review_id} · {t.queue.readiness(item.claim_readiness_score)}
                </p>
              </div>
              <dl className="flex shrink-0 gap-8 text-xs tabular-nums">
                <div className="lg:text-right">
                  <dt className="text-muted">{t.queue.billed}</dt>
                  <dd className="mt-1 text-base font-semibold tracking-tight text-ink">
                    {formatInr(item.total_billed_inr)}
                  </dd>
                </div>
                <div className="lg:text-right">
                  <dt className="text-muted">{t.queue.atRisk}</dt>
                  <dd className="mt-1 text-base font-semibold tracking-tight text-rose-600 dark:text-rose-400">
                    {formatInr(item.total_disallowed_inr)}
                  </dd>
                </div>
              </dl>
              {item.status === "PENDING" ? (
                <DecisionControls
                  item={item}
                  busy={busyId === item.review_id}
                  onDecide={onDecide}
                />
              ) : (
                <p className="text-xs text-muted lg:w-60">
                  {serverText(item.reviewer_note ?? "", lang)}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};
