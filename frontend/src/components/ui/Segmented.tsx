import React, { useLayoutEffect, useRef, useState } from "react";

interface Props<K extends string> extends Omit<React.HTMLAttributes<HTMLElement>, "onChange"> {
  as?: "div" | "nav";
  options: ReadonlyArray<{ key: K; label: React.ReactNode }>;
  value: K;
  onChange: (key: K) => void;
  itemClassName?: string;
  /** Extra attributes for each button, such as its ARIA state. */
  itemProps?: (key: K, selected: boolean) => React.ButtonHTMLAttributes<HTMLButtonElement>;
}

/** A row of options with a highlight that slides to the selected one. */
export function Segmented<K extends string>({
  as: Tag = "div",
  options,
  value,
  onChange,
  className = "",
  itemClassName = "",
  itemProps,
  ...rest
}: Props<K>) {
  const ref = useRef<HTMLElement>(null);
  const [box, setBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null);

  useLayoutEffect(() => {
    const container = ref.current;
    if (!container) return;
    const measure = () => {
      const el = container.querySelector<HTMLElement>("[data-selected]");
      if (el) {
        setBox({ x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight });
      }
    };
    measure();
    // Button sizes change with the language, the web fonts and the window.
    const observer = new ResizeObserver(measure);
    container.querySelectorAll("button").forEach((button) => observer.observe(button));
    observer.observe(container);
    return () => observer.disconnect();
  }, [value]);

  return (
    <Tag
      ref={ref as React.Ref<HTMLDivElement>}
      className={`relative isolate flex rounded-xl border border-line bg-canvas/70 p-1 ${className}`}
      {...rest}
    >
      {box && (
        <span
          aria-hidden="true"
          style={{ width: box.w, height: box.h, transform: `translate(${box.x}px, ${box.y}px)` }}
          className="absolute left-0 top-0 -z-10 rounded-lg bg-card shadow-control transition-[transform,width,height] duration-300 ease-out dark:bg-card-hover"
        />
      )}
      {options.map(({ key, label }) => {
        const selected = key === value;
        return (
          <button
            key={key}
            type="button"
            data-selected={selected || undefined}
            onClick={() => onChange(key)}
            className={`rounded-lg font-medium transition-colors duration-200 ${
              selected ? "text-ink" : "text-muted hover:text-ink"
            } ${itemClassName}`}
            {...itemProps?.(key, selected)}
          >
            {label}
          </button>
        );
      })}
    </Tag>
  );
}
