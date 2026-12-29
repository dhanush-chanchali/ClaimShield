import React, { useEffect, useState } from "react";
import { Cloud, Lock, Moon, Sun } from "lucide-react";
import { useActiveSection } from "../hooks/useActiveSection";
import { ThemeMode } from "../hooks/useTheme";
import { useLanguage } from "../i18n/LanguageContext";
import { scrollToSection, SectionId } from "../lib/scroll";
import { LanguageCode } from "../types";
import { BrandMark } from "./ui/BrandMark";
import { Segmented } from "./ui/Segmented";

interface Props {
  privacyMode: boolean;
  onPrivacyToggle: () => void;
  theme: ThemeMode;
  /** Receives the click so the new theme can open out from the button. */
  onThemeToggle: (e: React.MouseEvent) => void;
  gatewayOnline: boolean;
  killSwitchOn: boolean;
}

const SECTION_IDS: readonly SectionId[] = ["overview", "planner", "workspace", "governance", "metrics"];

export const LANGUAGES: Array<{ key: LanguageCode; label: string }> = [
  { key: "en", label: "EN" },
  { key: "te", label: "తెలుగు" },
  { key: "hi", label: "हिंदी" },
];

export const Navbar: React.FC<Props> = ({
  privacyMode,
  onPrivacyToggle,
  theme,
  onThemeToggle,
  gatewayOnline,
  killSwitchOn,
}) => {
  const { lang, setLang, t } = useLanguage();
  const activeSection = useActiveSection(SECTION_IDS);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const healthy = gatewayOnline && !killSwitchOn;
  const statusLabel = !gatewayOnline
    ? t.nav.offline
    : killSwitchOn
    ? t.nav.killSwitchOn
    : t.nav.active;
  const statusDetail = !gatewayOnline
    ? t.nav.offlineHint
    : killSwitchOn
    ? t.nav.killSwitchHint
    : t.nav.activeHint;
  const themeLabel = theme === "dark" ? t.nav.toLight : t.nav.toDark;

  return (
    <header
      className={`sticky top-0 z-40 border-b transition-[background-color,border-color] duration-300 ${
        scrolled ? "border-line bg-canvas/80 backdrop-blur-xl" : "border-transparent"
      }`}
    >
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-2.5 sm:px-6">
        <button
          type="button"
          onClick={() => scrollToSection("overview")}
          aria-label={t.nav.backToTop}
          className="flex items-center gap-2.5 rounded-lg"
        >
          <BrandMark className="h-8 w-7" />
          <span className="hidden text-base font-semibold tracking-tight text-ink sm:inline">
            ClaimShield
          </span>
        </button>

        <Segmented
          as="nav"
          aria-label={t.nav.sectionsLabel}
          options={SECTION_IDS.map((id) => ({ key: id, label: t.nav.sections[id] }))}
          value={activeSection}
          onChange={scrollToSection}
          itemProps={(_, selected) => ({ "aria-current": selected ? "true" : undefined })}
          className="order-3 w-full lg:order-2 lg:w-auto"
          itemClassName="flex-1 whitespace-nowrap px-1 py-1.5 text-xs sm:px-4"
        />

        <div className="order-2 flex items-center gap-2 lg:order-3">
          <Segmented
            role="group"
            aria-label={t.nav.languageLabel}
            options={LANGUAGES}
            value={lang}
            onChange={setLang}
            itemProps={(code, selected) => ({
              lang: code,
              title: t.appeal.languageNames[code],
              "aria-pressed": selected,
            })}
            className="!p-0.5"
            itemClassName="px-2 py-1 text-2xs sm:px-2.5"
          />

          <button
            type="button"
            onClick={onPrivacyToggle}
            aria-pressed={privacyMode}
            aria-label={t.nav.privacyLabel}
            title={privacyMode ? t.nav.localOnlyHint : t.nav.cloudHint}
            className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-2.5 text-xs font-medium transition-colors duration-200 ${
              privacyMode ? "tone-accent" : "border-line bg-card text-muted hover:text-ink"
            }`}
          >
            {privacyMode ? <Lock className="h-3.5 w-3.5" /> : <Cloud className="h-3.5 w-3.5" />}
            <span className="hidden sm:inline">{privacyMode ? t.nav.localOnly : t.nav.cloud}</span>
          </button>

          <button
            type="button"
            onClick={onThemeToggle}
            aria-label={themeLabel}
            title={themeLabel}
            className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-line bg-card text-muted transition-colors duration-200 hover:text-ink"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>

          <div
            role="status"
            title={statusDetail}
            className={`inline-flex h-8 items-center gap-1.5 rounded-xl px-1.5 text-2xs font-medium ${
              healthy ? "text-muted" : "tone-bad border px-2.5"
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ring-4 ${
                healthy
                  ? "bg-emerald-500 ring-emerald-500/20"
                  : "animate-pulse bg-rose-500 ring-rose-500/20"
              }`}
            />
            <span className="sr-only sm:not-sr-only">{statusLabel}</span>
          </div>
        </div>
      </div>
    </header>
  );
};
