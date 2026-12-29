import React, { useCallback, useEffect, useState } from "react";
import { MotionConfig } from "framer-motion";
import { fetchHealth } from "./api";
import { AuditWorkspace } from "./components/AuditWorkspace";
import { GovernancePanel } from "./components/GovernancePanel";
import { Hero3D } from "./components/Hero3D";
import { HowItWorks } from "./components/HowItWorks";
import { Navbar } from "./components/Navbar";
import { PolicyChat } from "./components/chat/PolicyChat";
import { PreAdmissionPlanner } from "./components/PreAdmissionPlanner";
import { SystemMetricsPanel } from "./components/SystemMetricsPanel";
import { BrandMark } from "./components/ui/BrandMark";
import { usePolicy } from "./hooks/usePolicy";
import { useTheme } from "./hooks/useTheme";
import { useLanguage } from "./i18n/LanguageContext";
import { scrollToSection, SectionId } from "./lib/scroll";

const HEALTH_POLL_MS = 15_000;

const PageSection: React.FC<{ id: SectionId; children: React.ReactNode }> = ({ id, children }) => (
  <section id={id} className="scroll-mt-16 border-t border-line py-16 sm:py-24 lg:scroll-mt-6">
    <div className="mx-auto max-w-7xl px-4 sm:px-6">{children}</div>
  </section>
);

export const App: React.FC = () => {
  const { t } = useLanguage();
  const { theme, toggleTheme } = useTheme();
  const [privacyMode, setPrivacyMode] = useState(false);
  const [killSwitchOn, setKillSwitchOn] = useState(false);
  const [gatewayOnline, setGatewayOnline] = useState(true);
  const [trapDemoSignal, setTrapDemoSignal] = useState(0);
  const [governanceSignal, setGovernanceSignal] = useState(0);
  const { follow } = usePolicy();

  const refreshHealth = useCallback(async () => {
    try {
      const health = await fetchHealth();
      setKillSwitchOn(health.kill_switch_enabled);
      setGatewayOnline(true);
    } catch {
      setGatewayOnline(false);
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    const timer = window.setInterval(() => void refreshHealth(), HEALTH_POLL_MS);
    return () => window.clearInterval(timer);
  }, [refreshHealth]);

  return (
    <MotionConfig reducedMotion="user">
      <Navbar
        privacyMode={privacyMode}
        onPrivacyToggle={() => setPrivacyMode((on) => !on)}
        theme={theme}
        onThemeToggle={toggleTheme}
        gatewayOnline={gatewayOnline}
        killSwitchOn={killSwitchOn}
      />

      <main>
        <Hero3D
          onStartAuditing={() => scrollToSection("workspace")}
          onTrapDemo={() => setTrapDemoSignal((n) => n + 1)}
        />
        <HowItWorks />
        <PageSection id="planner">
          <PreAdmissionPlanner privacyMode={privacyMode} />
        </PageSection>
        <PageSection id="workspace">
          <AuditWorkspace
            privacyMode={privacyMode}
            trapDemoSignal={trapDemoSignal}
            onAuditComplete={() => setGovernanceSignal((n) => n + 1)}
            onPolicyChosen={follow}
          />
        </PageSection>
        <PageSection id="governance">
          <GovernancePanel refreshSignal={governanceSignal} onKillSwitchChange={setKillSwitchOn} />
        </PageSection>
        <PageSection id="metrics">
          <SystemMetricsPanel />
        </PageSection>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-7xl flex-col items-center gap-4 px-4 py-10 text-center text-xs text-muted sm:flex-row sm:justify-between sm:px-6 sm:text-left">
          <span className="flex items-center gap-2.5 text-sm font-semibold tracking-tight text-ink">
            <BrandMark className="h-7 w-6" />
            ClaimShield
          </span>
          {t.footer}
        </div>
      </footer>
      <PolicyChat privacyMode={privacyMode} />
    </MotionConfig>
  );
};

export default App;
