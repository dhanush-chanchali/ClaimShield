import React from "react";
import { Check, CircleHelp, Minus, X } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";
import type { Translations } from "../../i18n/translations";
import { MissingDocEntry } from "../../types";

function docStatus(doc: MissingDocEntry, labels: Translations["docs"]) {
  if (!doc.required) return { label: labels.notRequired, tone: "tone-neutral", icon: Minus };
  if (doc.present && doc.verified === false) {
    return { label: labels.unchecked, tone: "tone-warn", icon: CircleHelp };
  }
  if (doc.present) return { label: labels.present, tone: "tone-ok", icon: Check };
  return { label: labels.missing, tone: "tone-bad", icon: X };
}

export const DocumentsTab: React.FC<{ documents: MissingDocEntry[] }> = ({ documents }) => {
  const { lang, t } = useLanguage();
  const missing = documents.filter((d) => d.required && !d.present).length;
  const unchecked = documents.filter((d) => d.required && d.present && d.verified === false).length;

  return (
    <div className="space-y-4">
      <p className="text-sm text-ink">
        {missing > 0
          ? t.docs.missingCount(missing)
          : unchecked > 0
          ? t.docs.uncheckedCount(unchecked)
          : t.docs.allPresent}
      </p>
      <ul className="divide-y divide-line">
        {documents.map((doc) => {
          const { label, tone, icon: Icon } = docStatus(doc, t.docs);
          return (
            <li key={doc.document} className="flex items-start gap-3 py-3.5 first:pt-0 last:pb-0">
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border ${tone}`}
              >
                <Icon className="h-3.5 w-3.5" strokeWidth={2.5} />
              </span>
              <div>
                <p className="text-sm font-medium leading-snug text-ink">
                  {serverText(doc.document, lang)}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {label} · {doc.clause}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
};
