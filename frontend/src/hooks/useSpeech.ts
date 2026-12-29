import { useCallback, useEffect, useRef, useState } from "react";
import type { LanguageCode } from "../types";

/** The browser's built-in Web Speech API. Nothing to install and nothing to pay for. */
const LOCALES: Record<LanguageCode, string> = { en: "en-IN", te: "te-IN", hi: "hi-IN" };

// TypeScript's DOM types do not include speech recognition, so only what is used is declared.
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}
type RecognitionClass = new () => Recognition;

function recognitionClass(): RecognitionClass | undefined {
  const speech = window as unknown as {
    SpeechRecognition?: RecognitionClass;
    webkitSpeechRecognition?: RecognitionClass;
  };
  return speech.SpeechRecognition ?? speech.webkitSpeechRecognition;
}

export type DictationError = "denied" | "failed" | null;

/** Speak a question; the words appear in the text box as they are recognised. */
export function useDictation(lang: LanguageCode, onText: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<DictationError>(null);
  const activeRef = useRef<Recognition | null>(null);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;

  /** Stop at once and ignore anything still on its way. */
  const cancel = useCallback(() => {
    const recognition = activeRef.current;
    activeRef.current = null;
    setListening(false);
    if (!recognition) return;
    recognition.onresult = recognition.onerror = recognition.onend = null;
    recognition.abort();
  }, []);

  /**
   * Stop listening but keep what was heard. The button changes at once; browsers can be slow to
   * confirm, so the microphone is forced off if the last words have not arrived in time.
   */
  const stop = useCallback(() => {
    const recognition = activeRef.current;
    if (!recognition) return;
    setListening(false);
    recognition.stop();
    window.setTimeout(() => {
      if (activeRef.current === recognition) cancel();
    }, 1500);
  }, [cancel]);

  const start = useCallback(
    (typed: string) => {
      const Speech = recognitionClass();
      if (!Speech) return;
      cancel();
      setError(null);
      const recognition = new Speech();
      recognition.lang = LOCALES[lang];
      recognition.continuous = false;
      recognition.interimResults = true;
      const before = typed.trim() ? `${typed.trim()} ` : "";
      recognition.onresult = (event) =>
        onTextRef.current(before + Array.from(event.results, (r) => r[0].transcript).join(""));
      recognition.onerror = (event) => {
        if (event.error === "no-speech" || event.error === "aborted") return;
        const denied = event.error === "not-allowed" || event.error === "service-not-allowed";
        setError(denied ? "denied" : "failed");
      };
      recognition.onend = () => {
        if (activeRef.current !== recognition) return; // a newer one has taken over
        activeRef.current = null;
        setListening(false);
      };
      try {
        recognition.start();
        activeRef.current = recognition;
        setListening(true);
      } catch {
        setError("failed");
      }
    },
    [lang, cancel]
  );

  useEffect(() => cancel, [cancel, lang]);

  return { supported: Boolean(recognitionClass()), listening, error, start, stop, cancel };
}

const canSynthesise = (): boolean =>
  "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;

function pickVoice(
  voices: SpeechSynthesisVoice[],
  lang: LanguageCode,
  onDeviceOnly: boolean
): SpeechSynthesisVoice | undefined {
  const tag = (v: SpeechSynthesisVoice) => v.lang.replace("_", "-").toLowerCase();
  const usable = voices.filter((v) => !onDeviceOnly || v.localService);
  return (
    usable.find((v) => tag(v) === LOCALES[lang].toLowerCase()) ??
    usable.find((v) => tag(v).startsWith(lang))
  );
}

/** Read answers aloud, one at a time. */
export function useReadAloud(onDeviceOnly: boolean) {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [speaking, setSpeaking] = useState<number | null>(null);
  const turnRef = useRef(0);

  useEffect(() => {
    if (!canSynthesise()) return;
    const synth = window.speechSynthesis;
    // Voices arrive after the page loads in most browsers.
    const load = () => setVoices(synth.getVoices());
    load();
    synth.addEventListener?.("voiceschanged", load);
    return () => synth.removeEventListener?.("voiceschanged", load);
  }, []);

  const stop = useCallback(() => {
    turnRef.current += 1;
    setSpeaking(null);
    if (canSynthesise()) window.speechSynthesis.cancel();
  }, []);

  useEffect(() => stop, [stop, onDeviceOnly]);

  /** False when this device has no voice for the language. */
  const canSpeak = (lang: LanguageCode): boolean =>
    canSynthesise() &&
    (voices.length === 0 ? !onDeviceOnly : Boolean(pickVoice(voices, lang, onDeviceOnly)));

  const speak = (id: number, text: string, lang: LanguageCode) => {
    stop();
    if (!canSpeak(lang)) return;
    const turn = turnRef.current;
    const voice = pickVoice(voices, lang, onDeviceOnly);
    // Some browsers cut long passages off, so read a sentence at a time.
    const sentences = text.split(/(?<=[.!?;:।])\s+/).filter(Boolean);
    sentences.forEach((sentence, index) => {
      const utterance = new SpeechSynthesisUtterance(sentence);
      utterance.lang = LOCALES[lang];
      if (voice) utterance.voice = voice;
      const finished = () => {
        if (turn === turnRef.current && index === sentences.length - 1) setSpeaking(null);
      };
      utterance.onend = finished;
      utterance.onerror = finished;
      window.speechSynthesis.speak(utterance);
    });
    setSpeaking(id);
  };

  return { speaking, canSpeak, speak, stop };
}
