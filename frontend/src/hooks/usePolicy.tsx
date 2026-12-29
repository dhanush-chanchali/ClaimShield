import React, { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { uploadPolicy } from "../api";
import { PdfSource } from "../components/workspace/UploadCard";
import { PolicyDoc } from "../types";

interface PolicyContextValue {
  source: PdfSource | null;
  /** Set once the PDF has been read; cleared the moment another one is chosen. */
  doc: PolicyDoc | null;
  reading: boolean;
  /** As received from the gateway, so it can be shown in any language. */
  error: string | null;
  choose: (source: PdfSource | null) => void;
  /** A policy picked in the audit workspace; ignored once one was chosen here. */
  follow: (source: PdfSource) => void;
}

const PolicyContext = createContext<PolicyContextValue | null>(null);

/** The one policy the planner and the chat are both working from. */
export const PolicyProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [source, setSource] = useState<PdfSource | null>(null);
  const [doc, setDoc] = useState<PolicyDoc | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestRef = useRef(0);
  const pinnedRef = useRef(false);

  const load = useCallback(async (next: PdfSource | null) => {
    const request = ++requestRef.current;
    setSource(next);
    setDoc(null); // nothing from the previous policy may linger
    setError(null);
    setReading(next !== null);
    if (!next) return;
    try {
      const read = await uploadPolicy(next.kind === "file" ? next.file : next.name);
      if (request === requestRef.current) setDoc(read);
    } catch (err) {
      if (request === requestRef.current) {
        setError(err instanceof Error ? err.message : "Could not read this policy PDF.");
      }
    } finally {
      if (request === requestRef.current) setReading(false);
    }
  }, []);

  const choose = useCallback(
    (next: PdfSource | null) => {
      pinnedRef.current = true;
      void load(next);
    },
    [load]
  );

  const follow = useCallback(
    (next: PdfSource) => {
      if (!pinnedRef.current) void load(next);
    },
    [load]
  );

  const value = useMemo(
    () => ({ source, doc, reading, error, choose, follow }),
    [source, doc, reading, error, choose, follow]
  );
  return <PolicyContext.Provider value={value}>{children}</PolicyContext.Provider>;
};

export function usePolicy(): PolicyContextValue {
  const value = useContext(PolicyContext);
  if (!value) throw new Error("usePolicy must be used inside <PolicyProvider>");
  return value;
}

export const SAMPLE_POLICY: PdfSource = { kind: "sample", name: "trap_policy_5000_cap.pdf" };
