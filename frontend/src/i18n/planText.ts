import { formatInr } from "../lib/format";
import type { PlanParams } from "../types";
import type { Translations } from "./translations";

/** Quick picks for the treatment field. The gateway is always sent the English name. */
export const PROCEDURE_CHIPS = {
  surgery: "General Surgery",
  fever: "ICU / Fever",
  orthopedic: "Orthopedic",
  maternity: "Maternity",
} as const;

export type ProcedureChip = keyof typeof PROCEDURE_CHIPS;

/** Show a quick pick in the current language; anything typed by hand stays as typed. */
export function procedureName(name: string, t: Translations): string {
  const chip = (Object.keys(PROCEDURE_CHIPS) as ProcedureChip[]).find(
    (key) => PROCEDURE_CHIPS[key] === name
  );
  return chip ? t.planner.chips[chip] : name;
}

/** Fill `{name}` slots in locales/planner.json. Names ending in `_inr` are rupee amounts. */
export function fillPlanText(template: string, params: PlanParams, t: Translations): string {
  return template.replace(/\{(\w+)\}/g, (slot, name: string) => {
    const value = params[name];
    if (value === undefined) return slot;
    if (name.endsWith("_inr")) return formatInr(Number(value));
    if (name === "concept") {
      return (t.plan.concepts as Record<string, string>)[value] ?? String(value);
    }
    if (name === "procedure") return procedureName(String(value), t);
    return String(value);
  });
}
