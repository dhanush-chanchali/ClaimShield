import React from "react";
import { CHECK_PATH, SHIELD_PATH } from "../ui/BrandMark";

const DEPTH_LAYERS = [-22, -18, -14, -10, -6, -2, 2, 6];
const layer = (z: number) => ({ transform: `translateZ(${z}px)` });
const GLINT_MASK = `url("data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 136'><path d='${SHIELD_PATH}'/></svg>`
)}") center / 100% 100%`;

/** ClaimShield emblem extruded in 3D by stacking flat shields along the Z axis. */
export const ShieldEmblem: React.FC = () => (
  <div className="emblem-sway preserve-3d relative h-[212px] w-[187px] sm:h-[258px] sm:w-[228px]">
    {DEPTH_LAYERS.map((z, i) => (
      <svg
        key={z}
        viewBox="0 0 120 136"
        style={layer(z)}
        className="absolute inset-0 h-full w-full"
      >
        <path d={SHIELD_PATH} fill={i % 2 ? "#0B5F59" : "#0F766E"} />
      </svg>
    ))}

    <svg viewBox="0 0 120 136" style={layer(10)} className="absolute inset-0 h-full w-full">
      <defs>
        <linearGradient id="shield-rim" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#CCFBF1" />
          <stop offset="0.35" stopColor="#2DD4BF" />
          <stop offset="0.7" stopColor="#0F766E" />
          <stop offset="1" stopColor="#5EEAD4" />
        </linearGradient>
        <radialGradient id="shield-face" cx="0.32" cy="0.12" r="1.05">
          <stop offset="0" stopColor="#2DD4BF" />
          <stop offset="0.45" stopColor="#0D9488" />
          <stop offset="1" stopColor="#0A4F4A" />
        </radialGradient>
        <linearGradient id="shield-inner" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#042F2E" stopOpacity="0.55" />
          <stop offset="0.5" stopColor="#042F2E" stopOpacity="0" />
          <stop offset="1" stopColor="#99F6E4" stopOpacity="0.55" />
        </linearGradient>
      </defs>
      <path d={SHIELD_PATH} fill="url(#shield-rim)" />
      {/* The face sits inside the rim: a dark upper edge and a lit lower one make it look recessed. */}
      <g transform="translate(60 67) scale(0.88) translate(-60 -67)">
        <path d={SHIELD_PATH} fill="url(#shield-face)" />
        <path d={SHIELD_PATH} fill="none" stroke="url(#shield-inner)" strokeWidth="1.6" />
      </g>
    </svg>

    <div
      style={{ ...layer(11), WebkitMask: GLINT_MASK, mask: GLINT_MASK }}
      className="absolute inset-0 overflow-hidden"
    >
      <div className="glint h-full w-full" />
    </div>

    {[
      { z: 16, stroke: "#0B5F59" },
      { z: 20, stroke: "#99F6E4" },
      { z: 24, stroke: "#FFFFFF" },
    ].map(({ z, stroke }) => (
      <svg
        key={z}
        viewBox="0 0 120 136"
        style={layer(z)}
        className="absolute inset-0 h-full w-full"
      >
        <path
          d={CHECK_PATH}
          fill="none"
          stroke={stroke}
          strokeWidth="9"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    ))}
  </div>
);
