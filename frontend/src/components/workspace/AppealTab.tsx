import React, { useEffect, useState } from "react";
import { Check, Copy, Download, RefreshCw } from "lucide-react";
import { letterIn } from "../../i18n/appealLetter";
import { useLanguage } from "../../i18n/LanguageContext";
import { translations } from "../../i18n/translations";
import { formatInr } from "../../lib/format";
import { AppealLetter } from "../../types";

interface Props {
  letter: AppealLetter;
  /** Only offered when the letter cannot be shown in the selected language without a new audit. */
  onRegenerate: () => void;
}

export const AppealTab: React.FC<Props> = ({ letter: original, onRegenerate }) => {
  const { lang, t } = useLanguage();
  const letter = letterIn(original, lang);
  const languageNames = t.appeal.languageNames;
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const text = `${translations[letter.language].appeal.subjectLine(letter.subject)}\n\n${
    letter.salutation
  }\n\n${letter.body}`;

  useEffect(() => {
    if (copyState === "idle") return;
    const timer = window.setTimeout(() => setCopyState("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [copyState]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `ClaimShield_Appeal_${original.bill_id}_${letter.language}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <p className="text-xs text-muted">
        {t.appeal.draftDisputing(languageNames[letter.language])}
        <span className="font-semibold tabular-nums text-ink">
          {formatInr(original.disputed_amount_inr)}
        </span>
      </p>

      {lang !== letter.language && (
        <button
          type="button"
          onClick={onRegenerate}
          className="btn-secondary w-full px-3 py-2 text-xs"
        >
          <RefreshCw className="h-3.5 w-3.5 text-accent" />
          {t.appeal.rerun(languageNames[lang])}
        </button>
      )}

      <div
        lang={letter.language}
        className="space-y-3 rounded-xl border border-line bg-canvas px-5 py-6 text-sm leading-relaxed text-ink"
      >
        <p className="break-words border-b border-line pb-3 font-semibold leading-snug">
          {letter.subject}
        </p>
        <p>{letter.salutation}</p>
        <p className="whitespace-pre-line">{letter.body}</p>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={() => void copy()}
          className="btn-secondary px-3 py-2.5 text-xs"
        >
          {copyState === "copied" ? (
            <Check className="h-3.5 w-3.5" />
          ) : (
            <Copy className="h-3.5 w-3.5" />
          )}
          <span aria-live="polite">
            {copyState === "copied"
              ? t.appeal.copied
              : copyState === "failed"
              ? t.appeal.copyFailed
              : t.appeal.copy}
          </span>
        </button>
        <button type="button" onClick={download} className="btn-primary px-3 py-2.5 text-xs">
          <Download className="h-3.5 w-3.5" />
          {t.appeal.download}
        </button>
      </div>
    </div>
  );
};
