import React, { useId } from "react";

interface Props {
  label: string;
  value: number;
  /** The value as shown beside the label and read out by screen readers. */
  display: string;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  /** Turns the slider rose. */
  over?: boolean;
  /** A limit to point out on the track. */
  mark?: { value: number; label: string };
}

const THUMB_PX = 20;

export const RangeField: React.FC<Props> = ({
  label,
  value,
  display,
  min,
  max,
  step,
  onChange,
  over = false,
  mark,
}) => {
  const id = useId();
  const share = (n: number) => (Math.min(max, Math.max(min, n)) - min) / (max - min);
  // The thumb's centre stops half a thumb short of each end of the track.
  const position = (n: number) =>
    `calc(${THUMB_PX / 2}px + (100% - ${THUMB_PX}px) * ${share(n)})`;
  const style = {
    "--fill": position(value),
    ...(over && { "--tone": "rgb(225 29 72)" }),
  } as React.CSSProperties;

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-xs font-medium text-muted">
          {label}
        </label>
        <output
          htmlFor={id}
          className={`text-sm font-semibold tabular-nums transition-colors ${
            over ? "text-rose-700 dark:text-rose-400" : "text-ink"
          }`}
        >
          {display}
        </output>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-valuetext={display}
        onChange={(e) => onChange(Number(e.target.value))}
        style={style}
        className="slider mt-1 block"
      />
      {mark && (
        <div className="relative h-5 text-2xs tabular-nums text-muted">
          <span
            aria-hidden="true"
            style={{ left: position(mark.value) }}
            className="absolute -top-1 h-1.5 w-px bg-ink/50"
          />
          <span
            style={
              share(mark.value) > 0.5
                ? { right: `calc(100% - ${position(mark.value)})` }
                : { left: position(mark.value) }
            }
            className="absolute top-0.5 whitespace-nowrap"
          >
            {mark.label}
          </span>
        </div>
      )}
    </div>
  );
};
