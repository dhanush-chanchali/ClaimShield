export function formatInr(value: number): string {
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

/** `[Policy: p.1, §CL-3.1]` -> `p.1 §CL-3.1` */
export function compactCitation(tag: string): string {
  return (
    tag
      .replace(/^\[Policy:\s*/i, "")
      .replace(/\]$/, "")
      .replace(/,\s*/, " ") || tag
  );
}

/** `PARTIAL_DEDUCTION` -> `Partial deduction` */
export function humanize(value: string): string {
  const text = value.replace(/_/g, " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The gateway cuts clause excerpts at this length, often mid-word. */
const EXCERPT_LIMIT = 220;

/** Mark where an excerpt was cut, so a fragment does not read as a whole sentence. */
export function markCuts(excerpt: string): string {
  const text = excerpt.replace(/\s+/g, " ").trim();
  const start = /^[a-z]/.test(text) ? "… " : "";
  return excerpt.length < EXCERPT_LIMIT
    ? start + text
    : `${start}${text.replace(/[\s,;—-]*[^\s—]*$/, "")}\u00a0…`;
}

export function formatFileSize(bytes: number): string {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Long bill lines arrive cut off inside a bracket, as in "Lab Order #L-505 (billed t". */
export function closeCut(line: string): string {
  return line.lastIndexOf("(") > line.lastIndexOf(")")
    ? `${line.replace(/\s*\S*$/, "")}\u00a0…`
    : line;
}
