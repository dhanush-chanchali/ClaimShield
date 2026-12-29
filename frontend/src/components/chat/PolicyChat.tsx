import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  MessageCircle,
  Mic,
  MicOff,
  SendHorizontal,
  ShieldAlert,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { askPolicy } from "../../api";
import { SAMPLE_POLICY, usePolicy } from "../../hooks/usePolicy";
import { useDictation, useReadAloud } from "../../hooks/useSpeech";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";
import { prefersReducedMotion } from "../../lib/scroll";
import { PolicyChatReply } from "../../types";
import { LANGUAGES } from "../Navbar";
import { PdfLinks, usePdfLinks } from "../ui/PdfLinks";
import { Segmented } from "../ui/Segmented";
import { SourceProof } from "./SourceProof";

type Message =
  | { role: "user"; text: string }
  | { role: "assistant"; reply: PolicyChatReply }
  | { role: "error"; text: string };

/** A floating button that opens a drawer for questions about the active policy. */
export const PolicyChat: React.FC<{ privacyMode: boolean }> = ({ privacyMode }) => {
  const { lang, setLang, t } = useLanguage();
  const { source, doc, reading, error, choose } = usePolicy();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const requestRef = useRef(0);
  const dictation = useDictation(lang, setDraft);
  // Local-Only mode: audio must not leave the device, so no cloud dictation or cloud voices.
  const readAloud = useReadAloud(privacyMode);
  const pdf = usePdfLinks(source);
  const { cancel: cancelDictation, listening } = dictation;
  const { stop: stopReading } = readAloud;
  const micBlocked = !dictation.supported
    ? t.chat.micUnsupported
    : privacyMode
    ? t.chat.micLocalOnly
    : null;
  const micLabel = micBlocked ?? (listening ? t.chat.micStop : t.chat.mic);

  // Nothing keeps listening or talking once it is out of sight.
  useEffect(() => {
    if (open) return;
    cancelDictation();
    stopReading();
  }, [open, cancelDictation, stopReading]);

  useEffect(() => {
    if (privacyMode) cancelDictation();
  }, [privacyMode, cancelDictation]);

  // Answers belong to one document.
  const docId = doc?.doc_id;
  useEffect(() => {
    requestRef.current += 1;
    setMessages([]);
    setWaiting(false);
    cancelDictation();
    stopReading();
  }, [docId, cancelDictation, stopReading]);

  useEffect(() => {
    endRef.current?.scrollIntoView({
      behavior: prefersReducedMotion() ? "auto" : "smooth",
      block: "nearest",
    });
  }, [messages, waiting, open]);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, docId]);

  const ask = async (question: string) => {
    const text = question.trim();
    if (!text || !doc || waiting) return;
    const request = ++requestRef.current;
    const history = messages.flatMap<{ role: "user" | "assistant"; content: string }>((m) =>
      m.role === "user"
        ? [{ role: "user", content: m.text }]
        : m.role === "assistant"
        ? [{ role: "assistant", content: m.reply.answer }]
        : []
    );
    cancelDictation();
    setMessages((prev) => [...prev, { role: "user", text }]);
    setDraft("");
    setWaiting(true);
    try {
      const reply = await askPolicy({
        doc_id: doc.doc_id,
        question: text,
        lang,
        history: history.slice(-10),
        privacy_mode: privacyMode,
      });
      if (request === requestRef.current) {
        setMessages((prev) => [...prev, { role: "assistant", reply }]);
      }
    } catch (err) {
      if (request === requestRef.current) {
        const message = err instanceof Error ? err.message : "The question could not be answered.";
        setMessages((prev) => [...prev, { role: "error", text: message }]);
      }
    } finally {
      if (request === requestRef.current) setWaiting(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-expanded={open}
        className="btn-primary fixed bottom-4 right-4 z-40 rounded-full px-4 py-3 text-sm shadow-raised sm:bottom-6 sm:right-6"
      >
        <MessageCircle className="h-5 w-5" />
        {t.chat.open}
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            key="backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setOpen(false)}
            className="fixed inset-0 z-50 bg-slate-950/40"
          />
        )}
        {open && (
          <motion.aside
            key="drawer"
            role="dialog"
            aria-modal="true"
            aria-label={t.chat.title}
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 320, damping: 34 }}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-line bg-card shadow-raised"
          >
            <header className="border-b border-line px-4 py-3">
              <div className="flex items-center justify-between gap-3">
                <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
                  <Sparkles className="h-4 w-4 text-accent" />
                  {t.chat.title}
                </h2>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label={t.chat.close}
                  className="rounded-lg p-1.5 text-muted hover:bg-card-hover hover:text-ink"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              {/* The drawer covers the navbar, so the language switch is repeated here. */}
              <Segmented
                role="group"
                aria-label={t.nav.languageLabel}
                options={LANGUAGES}
                value={lang}
                onChange={setLang}
                itemProps={(code, selected) => ({ lang: code, "aria-pressed": selected })}
                className="mt-2 !p-0.5"
                itemClassName="flex-1 px-2 py-1 text-xs"
              />
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <p role="status" className="min-w-0 break-all text-xs text-muted">
                  {reading
                    ? t.chat.reading
                    : doc
                    ? t.chat.active(doc.filename, doc.page_count)
                    : t.chat.noPolicy}
                </p>
                {doc && (
                  <div className="ml-auto flex items-center gap-2">
                    {source && <PdfLinks compact source={source} role="policy" />}
                    <button
                      type="button"
                      onClick={() => fileRef.current?.click()}
                      className="text-xs font-semibold text-accent-strong hover:underline"
                    >
                      {t.chat.change}
                    </button>
                  </div>
                )}
              </div>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,application/pdf"
                className="hidden"
                aria-label={t.chat.upload}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) choose({ kind: "file", file });
                  e.target.value = "";
                }}
              />
            </header>

            <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4" aria-live="polite">
              {error && (
                <p className="tone-bad rounded-xl border px-3.5 py-2.5 text-xs font-medium">
                  {serverText(error, lang)}
                </p>
              )}
              {!doc && !reading && (
                <div className="flex flex-col gap-2">
                  <button
                    type="button"
                    onClick={() => fileRef.current?.click()}
                    className="btn-primary px-4 py-2.5 text-sm"
                  >
                    <Upload className="h-4 w-4" />
                    {t.chat.upload}
                  </button>
                  <button
                    type="button"
                    onClick={() => choose(SAMPLE_POLICY)}
                    className="btn-secondary px-4 py-2.5 text-sm"
                  >
                    {t.chat.useSample}
                  </button>
                </div>
              )}
              {doc && (
                <>
                  <p className="text-xs text-muted">{t.chat.intro}</p>
                  {doc.security_flag && (
                    <p className="tone-warn flex gap-2 rounded-xl border px-3 py-2 text-xs">
                      <ShieldAlert className="h-4 w-4 shrink-0" />
                      {t.planner.injectionNote}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-1.5">
                    {t.chat.starters.map((question) => (
                      <button
                        key={question}
                        type="button"
                        disabled={waiting}
                        onClick={() => void ask(question)}
                        className="rounded-full border border-line px-3 py-1.5 text-left text-xs font-medium text-ink transition-colors hover:border-accent hover:bg-accent/5"
                      >
                        {question}
                      </button>
                    ))}
                  </div>
                </>
              )}

              {messages.map((message, index) =>
                message.role === "user" ? (
                  <p
                    key={index}
                    className="ml-auto w-fit max-w-[85%] break-words rounded-2xl rounded-br-sm bg-accent-strong px-3.5 py-2.5 text-sm text-on-accent"
                  >
                    {message.text}
                  </p>
                ) : message.role === "error" ? (
                  <p key={index} className="tone-bad rounded-xl border px-3.5 py-2.5 text-xs">
                    {serverText(message.text, lang)}
                  </p>
                ) : (
                  <SourceProof
                    key={index}
                    reply={message.reply}
                    pdfUrl={pdf?.view}
                    speaking={readAloud.speaking === index}
                    canSpeak={readAloud.canSpeak(message.reply.answer_lang ?? lang)}
                    onToggleSpeech={() =>
                      readAloud.speaking === index
                        ? readAloud.stop()
                        : readAloud.speak(
                            index,
                            message.reply.answer,
                            message.reply.answer_lang ?? lang
                          )
                    }
                  />
                )
              )}
              {waiting && (
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span aria-hidden="true" className="flex gap-1">
                    {[0, 1, 2].map((dot) => (
                      <span
                        key={dot}
                        style={{ animationDelay: `${dot * 150}ms` }}
                        className="h-1.5 w-1.5 animate-bounce rounded-full bg-accent"
                      />
                    ))}
                  </span>
                  {t.chat.thinking}
                </div>
              )}
              <div ref={endRef} />
            </div>

            {listening && (
              <div role="status" className="border-t border-line px-4 py-2">
                <p className="flex items-center gap-2 text-xs font-semibold text-rose-700 dark:text-rose-400">
                  <span aria-hidden="true" className="relative flex h-2.5 w-2.5">
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-rose-500 opacity-70" />
                    <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-rose-600" />
                  </span>
                  {t.chat.listening}
                </p>
                <p className="mt-0.5 text-2xs text-muted">{t.chat.audioNote}</p>
              </div>
            )}
            {dictation.error && !listening && (
              <p role="alert" className="tone-bad border-t px-4 py-2 text-xs">
                {dictation.error === "denied" ? t.chat.micDenied : t.chat.micFailed}
              </p>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void ask(draft);
              }}
              className="flex gap-2 border-t border-line p-3"
            >
              <input
                ref={inputRef}
                type="text"
                value={draft}
                maxLength={500}
                disabled={!doc}
                readOnly={listening}
                onChange={(e) => setDraft(e.target.value)}
                placeholder={t.chat.placeholder}
                aria-label={t.chat.placeholder}
                className="field min-w-0 flex-1 px-3.5 py-2.5 text-sm"
              />
              {/* The wrapper keeps the reason visible when the button is disabled. */}
              <span title={micLabel} className="flex">
                <button
                  type="button"
                  onClick={() => (listening ? dictation.stop() : dictation.start(draft))}
                  disabled={!doc || micBlocked !== null}
                  aria-label={micLabel}
                  aria-pressed={listening}
                  className={
                    listening
                      ? "btn animate-pulse bg-rose-600 px-3.5 text-white"
                      : "btn-secondary px-3.5"
                  }
                >
                  {micBlocked ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                </button>
              </span>
              <button
                type="submit"
                disabled={!doc || waiting || draft.trim().length < 2}
                aria-label={t.chat.send}
                className="btn-primary px-3.5"
              >
                <SendHorizontal className="h-4 w-4" />
              </button>
            </form>
          </motion.aside>
        )}
      </AnimatePresence>
    </>
  );
};
