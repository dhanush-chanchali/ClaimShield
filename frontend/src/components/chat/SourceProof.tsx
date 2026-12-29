import React from "react";
import {
  Cpu,
  ExternalLink,
  ShieldAlert,
  Sparkles,
  Square,
  TriangleAlert,
  Volume2,
} from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { translations } from "../../i18n/translations";
import { PolicyChatReply } from "../../types";

interface Props {
  reply: PolicyChatReply;
  /** The policy itself, so a source can be opened at its page. */
  pdfUrl?: string;
  speaking: boolean;
  canSpeak: boolean;
  onToggleSpeech: () => void;
}

/** An answer with the exact lines behind it. */
export const SourceProof: React.FC<Props> = ({
  reply,
  pdfUrl,
  speaking,
  canSpeak,
  onToggleSpeech,
}) => {
  const { lang, t } = useLanguage();
  // Labels follow the language the answer is written in, so the bubble reads as one.
  const answerLang = reply.answer_lang ?? lang;
  const labels = translations[answerLang].chat;
  const blocked = reply.security_flag && !reply.supported;
  const Provider = reply.provider_used === "llm" ? Sparkles : Cpu;
  const speechLabel = !canSpeak ? t.chat.noVoice : speaking ? t.chat.stopSpeaking : t.chat.speak;

  return (
    <div className="max-w-[95%] space-y-2">
      <div className="rounded-2xl rounded-bl-sm border border-line bg-canvas px-3.5 py-2.5">
        {!reply.supported && (
          <span className={`badge mb-1.5 ${blocked ? "tone-bad" : "tone-warn"}`}>
            {blocked ? <ShieldAlert className="h-3 w-3" /> : <TriangleAlert className="h-3 w-3" />}
            {blocked ? labels.blocked : labels.notFound}
          </span>
        )}
        <p lang={answerLang} className="break-words text-sm leading-relaxed text-ink">
          {reply.answer}
        </p>
        <div className="mt-1.5 flex items-center justify-between gap-2">
          <p className="flex items-center gap-1 text-2xs text-muted">
            <Provider className="h-3 w-3 shrink-0" />
            {reply.provider_used === "llm" ? labels.byLlm : labels.byLocal}
          </p>
          {/* The wrapper keeps the reason visible when the button is disabled. */}
          <span title={speechLabel} className="shrink-0">
            <button
              type="button"
              onClick={onToggleSpeech}
              disabled={!canSpeak}
              aria-label={speechLabel}
              aria-pressed={speaking}
              className={`flex h-7 w-7 items-center justify-center rounded-lg border transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                speaking ? "tone-accent" : "border-line bg-card text-muted hover:text-ink"
              }`}
            >
              {speaking ? (
                <Square className="h-3 w-3 fill-current" />
              ) : (
                <Volume2 className="h-3.5 w-3.5" />
              )}
            </button>
          </span>
        </div>
      </div>
      {reply.citations.map((c) => (
        <figure
          key={`${c.page}-${c.line_start}-${c.line_end}`}
          className="rounded-xl border border-line bg-card px-3 py-2.5"
        >
          <figcaption lang={answerLang}>
            <a
              href={pdfUrl && `${pdfUrl}#page=${c.page}`}
              target="_blank"
              rel="noopener noreferrer"
              title={t.chat.openPage(c.page)}
              className="badge tone-accent tabular-nums hover:underline"
            >
              {labels.proof(
                c.page,
                c.line_end > c.line_start ? `${c.line_start}–${c.line_end}` : `${c.line_start}`
              )}
              {pdfUrl && <ExternalLink className="h-3 w-3" />}
            </a>
          </figcaption>
          <blockquote
            lang="en"
            className="mt-2 max-h-40 overflow-y-auto whitespace-pre-line break-words border-l-2 border-accent/50 pl-2.5 text-xs leading-relaxed text-ink"
          >
            {c.quote}
          </blockquote>
        </figure>
      ))}
    </div>
  );
};
