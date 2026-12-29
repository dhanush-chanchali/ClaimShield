import React, { useEffect, useState } from "react";
import { Download, ExternalLink, FileText } from "lucide-react";
import { samplePdfUrl } from "../../api";
import { useLanguage } from "../../i18n/LanguageContext";
import { PdfSource, sourceName } from "../workspace/UploadCard";

/** Links to the PDF itself: the gateway's copy of a sample, or the file picked in this browser. */
export function usePdfLinks(source: PdfSource | null): { view: string; download: string } | null {
  const file = source?.kind === "file" ? source.file : null;
  const [blobUrl, setBlobUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!file) return;
    // Retyped, so a file that only claims to be a PDF is never rendered as anything else.
    const url = URL.createObjectURL(new Blob([file], { type: "application/pdf" }));
    setBlobUrl(url);
    return () => {
      setBlobUrl(null);
      URL.revokeObjectURL(url);
    };
  }, [file]);

  if (source?.kind === "sample") {
    return { view: samplePdfUrl(source.name), download: samplePdfUrl(source.name, true) };
  }
  return source && blobUrl ? { view: blobUrl, download: blobUrl } : null;
}

interface Props {
  source: PdfSource;
  role: "policy" | "bill";
  /** Icons only, for a crowded status bar. */
  compact?: boolean;
}

export const PdfLinks: React.FC<Props> = ({ source, role, compact = false }) => {
  const { t } = useLanguage();
  const links = usePdfLinks(source);
  if (!links) return null;

  const name = sourceName(source);
  const label =
    source.kind === "file"
      ? t.pdf.yourPdf
      : role === "bill"
      ? t.pdf.sampleBill
      : t.pdf.samplePolicy;
  const button =
    "inline-flex items-center gap-1 rounded-lg border border-line bg-card font-semibold text-accent-strong transition-colors hover:border-accent hover:bg-accent/5";
  const size = compact ? "h-7 w-7 justify-center" : "px-2 py-1 text-xs";

  return (
    <div
      title={`${t.pdf.crossCheck}: ${name}`}
      className={
        compact
          ? "flex shrink-0 gap-1"
          : "flex flex-wrap items-center gap-2 rounded-xl border border-line bg-canvas/60 px-2.5 py-1.5"
      }
    >
      {!compact && (
        <span className="mr-auto flex items-center gap-1.5 text-xs font-semibold text-ink">
          <FileText className="h-3.5 w-3.5 shrink-0 text-accent" />
          {label}
        </span>
      )}
      {/* One group, so the two never end up on different rows. */}
      <span className="flex gap-1.5">
        <a
          href={links.view}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={t.pdf.viewLabel(name)}
          title={t.pdf.viewLabel(name)}
          className={`${button} ${size}`}
        >
          <ExternalLink className="h-3.5 w-3.5" />
          {!compact && t.pdf.view}
        </a>
        <a
          href={links.download}
          download={name}
          aria-label={t.pdf.downloadLabel(name)}
          title={t.pdf.downloadLabel(name)}
          className={`${button} ${size}`}
        >
          <Download className="h-3.5 w-3.5" />
          {!compact && t.pdf.download}
        </a>
      </span>
    </div>
  );
};
