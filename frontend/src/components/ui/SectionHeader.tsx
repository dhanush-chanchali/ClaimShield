import React from "react";

interface Props {
  title: string;
  description?: string;
  aside?: React.ReactNode;
}

export const SectionHeader: React.FC<Props> = ({ title, description, aside }) => (
  <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
    <div>
      <h2 className="heading text-2xl sm:text-3xl">{title}</h2>
      {description && (
        <p className="mt-2 max-w-2xl text-pretty text-sm text-muted sm:text-base">{description}</p>
      )}
    </div>
    {aside}
  </div>
);
