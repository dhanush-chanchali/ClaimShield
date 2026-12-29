import React, { useState } from "react";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";
import { labelFor } from "../../i18n/translations";
import { closeCut, compactCitation, formatInr, humanize } from "../../lib/format";
import { FilterKey, FILTERS, STATUS_TONES } from "../../lib/lineItems";
import { AuditedLineItem } from "../../types";
import { Segmented } from "../ui/Segmented";

interface Props {
  items: AuditedLineItem[];
  selectedLineNo: number | null;
  onSelect: (item: AuditedLineItem) => void;
}

export const LineItemTable: React.FC<Props> = ({ items, selectedLineNo, onSelect }) => {
  const { lang, t } = useLanguage();
  const [filterKey, setFilterKey] = useState<FilterKey>("ALL");
  const activeFilter = FILTERS.find((f) => f.key === filterKey) ?? FILTERS[0];
  const visible = items.filter(activeFilter.matches);
  const sum = (field: "billed_inr" | "payable_inr" | "disallowed_inr") =>
    visible.reduce((total, item) => total + item[field], 0);

  return (
    <div className="surface min-w-0 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <h3 className="text-base font-semibold tracking-tight text-ink">{t.table.title}</h3>
          <p className="text-xs text-muted">{t.table.hint}</p>
        </div>
        <Segmented
          role="group"
          aria-label={t.table.filterLabel}
          options={FILTERS.map(({ key, matches }) => ({
            key,
            label: (
              <>
                {t.table.filters[key]}{" "}
                <span className="tabular-nums opacity-60">{items.filter(matches).length}</span>
              </>
            ),
          }))}
          value={filterKey}
          onChange={setFilterKey}
          itemProps={(_, selected) => ({ "aria-pressed": selected })}
          className="flex-wrap"
          itemClassName="whitespace-nowrap px-3 py-1.5 text-xs"
        />
      </div>

      <div className="overflow-x-auto">
        <table className="w-full sm:min-w-[560px] text-left text-sm">
          <thead className="border-b border-line text-xs text-muted">
            <tr>
              <th className="px-4 py-2.5 font-medium xl:px-5">{t.table.item}</th>
              <th className="hidden px-2 py-2.5 text-right font-medium sm:table-cell xl:px-3">
                {t.table.billed}
              </th>
              <th className="px-2 py-2.5 text-right font-medium xl:px-3">{t.table.covered}</th>
              <th className="px-2 py-2.5 font-medium xl:px-3">{t.table.verdict}</th>
              <th className="hidden px-4 py-2.5 text-right font-medium sm:table-cell xl:px-5">
                {t.table.citation}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {visible.length === 0 && (
              <tr>
                <td colSpan={5} className="px-5 py-10 text-center text-xs text-muted">
                  {t.table.empty}
                </td>
              </tr>
            )}
            {visible.map((item) => {
              const description = closeCut(serverText(item.description, lang));
              return (
                <tr
                  key={item.line_no}
                  onClick={() => onSelect(item)}
                  className={`cursor-pointer align-top transition-colors duration-150 ${
                    selectedLineNo === item.line_no
                      ? "bg-accent/[0.07] shadow-[inset_2px_0_0_rgb(var(--accent))]"
                      : "hover:bg-card-hover/50"
                  }`}
                >
                  <td className="px-4 py-3.5 xl:px-5">
                    <p title={serverText(item.description, lang)} className="font-medium leading-snug text-ink">
                      {description}
                    </p>
                    <p className="mt-0.5 text-xs text-muted">
                      {labelFor(t.table.categories, item.category) ?? humanize(item.category)}
                      <span className="tabular-nums sm:hidden">
                        {" "}
                        · {formatInr(item.billed_inr)} · {compactCitation(serverText(item.citation_tag, lang))}
                      </span>
                    </p>
                  </td>
                  <td className="hidden whitespace-nowrap px-2 py-3.5 text-right tabular-nums text-muted sm:table-cell xl:px-3">
                    {formatInr(item.billed_inr)}
                  </td>
                  <td className="whitespace-nowrap px-2 py-3.5 xl:px-3 text-right font-semibold tabular-nums text-ink">
                    {formatInr(item.payable_inr)}
                    {item.disallowed_inr > 0 && (
                      <span className="block text-2xs font-medium text-rose-700 dark:text-rose-400">
                        −{formatInr(item.disallowed_inr)}
                      </span>
                    )}
                  </td>
                  <td className="px-2 py-3.5 xl:px-3">
                    <span className={`badge ${STATUS_TONES[item.status]}`}>
                      {t.table.verdicts[item.status]}
                    </span>
                  </td>
                  <td className="hidden px-4 py-3.5 text-right sm:table-cell xl:px-5">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelect(item);
                      }}
                      aria-label={t.table.showClause(
                        compactCitation(serverText(item.citation_tag, lang)),
                        description
                      )}
                      className="badge border-line tabular-nums text-accent-strong transition-colors hover:border-accent hover:bg-accent/10"
                    >
                      {compactCitation(serverText(item.citation_tag, lang))}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
          {visible.length > 0 && (
            <tfoot className="border-t border-line bg-canvas/60 align-top font-semibold tabular-nums text-ink">
              <tr>
                <th scope="row" className="px-4 py-3.5 font-semibold xl:px-5">
                  {t.table.total}
                  <span className="block text-xs font-normal text-muted sm:hidden">
                    {formatInr(sum("billed_inr"))}
                  </span>
                </th>
                <td className="hidden whitespace-nowrap px-2 py-3.5 text-right sm:table-cell xl:px-3">
                  {formatInr(sum("billed_inr"))}
                </td>
                <td className="whitespace-nowrap px-2 py-3.5 text-right xl:px-3">
                  {formatInr(sum("payable_inr"))}
                  {sum("disallowed_inr") > 0 && (
                    <span className="block text-2xs font-medium text-rose-700 dark:text-rose-400">
                      −{formatInr(sum("disallowed_inr"))}
                    </span>
                  )}
                </td>
                <td />
                <td className="hidden sm:table-cell" />
              </tr>
            </tfoot>
          )}
        </table>
      </div>
    </div>
  );
};
