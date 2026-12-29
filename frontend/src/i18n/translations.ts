import type { LanguageCode } from "../types";
import { en, Translations } from "./locales/en";
import { hi } from "./locales/hi";
import { te } from "./locales/te";

export type { Translations };

export const translations: Record<LanguageCode, Translations> = { en, te, hi };

/** Look up a label by a key that comes from the API; undefined when the key is unknown. */
export function labelFor(labels: Record<string, string>, key: string): string | undefined {
  return Object.prototype.hasOwnProperty.call(labels, key) ? labels[key] : undefined;
}
