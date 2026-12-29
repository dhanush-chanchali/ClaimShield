import React from "react";
import { LucideIcon, TriangleAlert } from "lucide-react";

interface Props {
  title: string;
  icon?: LucideIcon;
  /** Keep the icon beside the title when the content is long. */
  alignTop?: boolean;
  children: React.ReactNode;
}

export const AlertBanner: React.FC<Props> = ({
  title,
  icon: Icon = TriangleAlert,
  alignTop = false,
  children,
}) => (
  <div
    role="alert"
    className={`tone-bad flex gap-4 rounded-2xl border p-4 sm:px-5 ${
      alignTop ? "items-start" : "items-center"
    }`}
  >
    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-rose-600 text-white shadow-lg shadow-rose-600/25">
      <Icon className="h-5 w-5" />
    </span>
    <div className={`min-w-0 break-words ${alignTop ? "flex-1" : ""}`}>
      <p className="text-sm font-semibold">{title}</p>
      <div className="mt-0.5 text-xs">{children}</div>
    </div>
  </div>
);
