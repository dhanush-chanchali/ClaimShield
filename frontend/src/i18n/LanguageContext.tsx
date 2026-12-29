import React, { createContext, useContext, useLayoutEffect, useMemo, useState } from "react";
import type { LanguageCode } from "../types";
import { Translations, translations } from "./translations";

// Keep in step with the inline script in index.html, which sets <html lang> before first paint.
const STORAGE_KEY = "claimshield-language";

interface LanguageContextValue {
  lang: LanguageCode;
  setLang: (lang: LanguageCode) => void;
  t: Translations;
}

const LanguageContext = createContext<LanguageContextValue | null>(null);

function readSavedLanguage(): LanguageCode {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return saved === "te" || saved === "hi" ? saved : "en";
  } catch {
    return "en";
  }
}

export const LanguageProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [lang, setLangState] = useState<LanguageCode>(readSavedLanguage);

  // <html lang> also selects the font stack and script sizing in index.css.
  useLayoutEffect(() => {
    document.documentElement.lang = lang;
    document.title = translations[lang].meta.title;
  }, [lang]);

  const value = useMemo<LanguageContextValue>(
    () => ({
      lang,
      setLang: (next) => {
        try {
          window.localStorage.setItem(STORAGE_KEY, next);
        } catch {
          // Storage can be blocked; the switch still works for this visit.
        }
        setLangState(next);
      },
      t: translations[lang],
    }),
    [lang]
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
};

export function useLanguage(): LanguageContextValue {
  const value = useContext(LanguageContext);
  if (!value) throw new Error("useLanguage must be used inside <LanguageProvider>");
  return value;
}
