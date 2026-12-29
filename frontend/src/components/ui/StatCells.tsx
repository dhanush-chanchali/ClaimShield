import React from "react";
import { LucideIcon } from "lucide-react";

export interface Stat {
  id: string;
  label: string;
  value: string;
  note: string;
  icon: LucideIcon;
  /** Share of a limit used, 0 to 100. Draws a thin meter. */
  meterPct?: number;
}

export const StatCells: React.FC<{ stats: Stat[] }> = ({ stats }) => (
  <div className="cells grid-cols-2 lg:grid-cols-4">
    {stats.map(({ id, label, value, note, icon: Icon, meterPct }) => (
      <div key={id} className="flex flex-col p-4 sm:p-6">
        <div className="flex items-start justify-between gap-3 text-xs font-medium text-muted">
          {label}
          <Icon className="h-4 w-4 shrink-0 text-muted/70" />
        </div>
        <p className="mt-3 text-2xl font-semibold tabular-nums tracking-tight text-ink sm:text-3xl">
          {value}
        </p>
        <p className="mt-1.5 text-xs tabular-nums text-muted">{note}</p>
        {meterPct !== undefined && (
          <span aria-hidden="true" className="mt-3 h-1 overflow-hidden rounded-full bg-ink/10">
            <span
              style={{ width: `${Math.min(100, Math.max(1, meterPct))}%` }}
              className="block h-full rounded-full bg-accent"
            />
          </span>
        )}
      </div>
    ))}
  </div>
);
