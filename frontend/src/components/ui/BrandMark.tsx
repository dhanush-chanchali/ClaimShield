import React from "react";

/** The ClaimShield outline on a 120 x 136 canvas. index.html uses the same path for the favicon. */
export const SHIELD_PATH =
  "M60 4c14 10 33 16 52 17v43c0 33-21 58-52 69C29 122 8 97 8 64V21c19-1 38-7 52-17Z";
export const CHECK_PATH = "m38 68 16 16 30-32";

export const BrandMark: React.FC<{ className?: string }> = ({ className = "" }) => (
  <svg viewBox="0 0 120 136" aria-hidden="true" className={className}>
    <path d={SHIELD_PATH} className="fill-accent" />
    <path
      d={CHECK_PATH}
      fill="none"
      strokeWidth="12"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="stroke-on-accent"
    />
  </svg>
);
