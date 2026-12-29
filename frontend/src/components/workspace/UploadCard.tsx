import React, { useRef, useState } from "react";
import { Check, ChevronDown, LucideIcon, Upload, X } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { formatFileSize } from "../../lib/format";

/** Either an uploaded PDF or the name of a bundled sample. */
export type PdfSource = { kind: "file"; file: File } | { kind: "sample"; name: string };

export const sourceName = (source: PdfSource): string =>
  source.kind === "file" ? source.file.name : source.name;

interface Props {
  title: string;
  description: string;
  hint: string;
  icon: LucideIcon;
  source: PdfSource | null;
  samples: string[];
  onChange: (source: PdfSource | null) => void;
  /** A shorter drop area, for use beside other controls. */
  compact?: boolean;
  /** Shown directly under the title, such as links to the attached PDF. */
  underHeader?: React.ReactNode;
}

function isPdf(file: File): boolean {
  return file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
}

export const UploadCard: React.FC<Props> = ({
  title,
  description,
  hint,
  icon: Icon,
  source,
  samples,
  onChange,
  compact = false,
  underHeader,
}) => {
  const { t } = useLanguage();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  /** Name of the last file refused for not being a PDF. */
  const [rejected, setRejected] = useState<string | null>(null);

  const acceptFile = (file: File | undefined) => {
    if (!file) return;
    if (!isPdf(file)) {
      setRejected(file.name);
      return;
    }
    setRejected(null);
    onChange({ kind: "file", file });
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        acceptFile(e.dataTransfer.files[0]);
      }}
      className={`p-5 transition-colors duration-200 sm:p-6 ${
        dragging ? "bg-[color-mix(in_srgb,rgb(var(--accent))_8%,rgb(var(--card)))]" : "bg-card"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3.5">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-line bg-card text-accent shadow-control">
            <Icon className="h-5 w-5" />
          </span>
          <div>
            <h3 className="text-base font-semibold tracking-tight text-ink">{title}</h3>
            <p className="text-xs text-muted">{description}</p>
          </div>
        </div>
        {source && (
          <span className="badge tone-ok">
            <Check className="h-3 w-3" />
            {t.upload.attached}
          </span>
        )}
      </div>

      {underHeader && <div className="mt-3">{underHeader}</div>}

      <div className="relative mt-5">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className={`group flex ${
            compact ? "min-h-20 py-3" : "h-44"
          } w-full flex-col items-center justify-center rounded-xl border px-10 text-center transition-colors duration-200 ${
            source
              ? "border-line bg-canvas/60 hover:border-accent/60"
              : "border-dashed border-ink/20 bg-canvas/60 hover:border-accent hover:bg-accent/5"
          } ${dragging ? "border-accent" : ""}`}
        >
          {!compact && <PageStack attached={source !== null} />}
          <span
            className={`${compact ? "" : "mt-4"} max-w-full break-words text-sm text-muted`}
          >
            {source ? (
              <span className="font-semibold text-ink">
                {source.kind === "sample" ? t.upload.sample(source.name) : source.file.name}
              </span>
            ) : (
              <>
                {t.upload.dropPrompt}
                <span className="font-medium text-accent-strong underline decoration-accent/40 underline-offset-4 group-hover:decoration-accent">
                  {t.upload.browse}
                </span>
              </>
            )}
          </span>
          <span className="mt-1 text-xs tabular-nums text-muted">
            {source?.kind === "file" ? formatFileSize(source.file.size) : hint}
          </span>
        </button>
        {source && (
          <button
            type="button"
            onClick={() => onChange(null)}
            aria-label={t.upload.remove(sourceName(source))}
            className="absolute right-2 top-2 rounded-lg p-1.5 text-muted transition-colors hover:bg-card-hover hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        )}
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          aria-label={t.upload.uploadLabel(title)}
          className="hidden"
          onChange={(e) => {
            acceptFile(e.target.files?.[0]);
            e.target.value = ""; // lets the same file be picked again after removing it
          }}
        />
      </div>

      {rejected && (
        <p role="alert" className="mt-2 text-xs font-medium text-rose-700 dark:text-rose-400">
          {t.upload.notPdf(rejected)}
        </p>
      )}

      <label className="mt-4 block text-xs font-medium text-muted">
        {t.upload.pickSample}
        <span className="relative mt-1.5 block">
          <select
            value={source?.kind === "sample" ? source.name : ""}
            onChange={(e) =>
              onChange(e.target.value ? { kind: "sample", name: e.target.value } : null)
            }
            className="field w-full cursor-pointer appearance-none truncate py-2.5 pl-3.5 pr-10 text-xs shadow-control"
          >
            <option value="">{t.upload.selectSample}</option>
            {samples.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
          <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
        </span>
      </label>
    </div>
  );
};

/** Two loose pages that fan out on hover and square up once a file is attached. */
const PageStack: React.FC<{ attached: boolean }> = ({ attached }) => {
  const page =
    "absolute inset-0 rounded-md border border-ink/10 bg-card shadow-control transition-transform duration-300 ease-out dark:bg-card-hover";
  return (
    <span aria-hidden="true" className="relative block h-14 w-11">
      <span
        className={`${page} ${
          attached
            ? ""
            : "-translate-x-1 -rotate-6 group-hover:-translate-x-2.5 group-hover:-rotate-12"
        }`}
      />
      <span
        className={`${page} flex flex-col items-center justify-center ${
          attached ? "" : "translate-x-1 rotate-3 group-hover:translate-x-2 group-hover:rotate-6"
        }`}
      >
        {attached ? (
          <>
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-600 text-white">
              <Check className="h-3 w-3" strokeWidth={3} />
            </span>
            <span className="doc-line mt-2 w-6" />
            <span className="doc-line mt-1 w-4" />
          </>
        ) : (
          <Upload className="h-4 w-4 text-accent" />
        )}
      </span>
    </span>
  );
};
