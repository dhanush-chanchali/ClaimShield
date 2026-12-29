import React, { useRef, useState } from "react";
import { Power } from "lucide-react";
import { useLanguage } from "../../i18n/LanguageContext";
import { serverText } from "../../i18n/serverText";

/** Stored by the gateway, so always sent in English; `serverText` translates it for display. */
const DEFAULT_REASON = "Emergency halt by operator.";

interface Props {
  enabled: boolean;
  reason?: string | null;
  onToggle: (enabled: boolean, reason: string) => Promise<void>;
}

export const KillSwitchCard: React.FC<Props> = ({ enabled, reason, onToggle }) => {
  const { lang, t } = useLanguage();
  const dialogRef = useRef<HTMLDialogElement>(null);
  /** Null until edited, so the default reason follows the selected language. */
  const [draftReason, setDraftReason] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const confirm = async () => {
    setSaving(true);
    await onToggle(
      !enabled,
      enabled ? "Resumed by operator" : draftReason?.trim() || DEFAULT_REASON
    );
    setSaving(false);
    dialogRef.current?.close(); // a failure is shown in the panel's error banner
  };

  // The card only opens the dialog, so it stays quiet; the button that acts is the loud one.
  const resumeClass = "btn bg-emerald-700 text-white enabled:hover:bg-emerald-800";
  const openClass = enabled ? resumeClass : "btn-danger";
  const confirmClass = enabled
    ? resumeClass
    : "btn bg-rose-600 text-white enabled:hover:bg-rose-700";

  return (
    <div
      className={`rounded-2xl border p-5 sm:p-6 ${
        enabled ? "tone-bad" : "border-line bg-card shadow-card"
      }`}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3.5">
          <span className="tone-bad flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border">
            <Power className="h-5 w-5" />
          </span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-semibold tracking-tight text-ink">
                {t.killSwitch.title}
              </h3>
              <span className={`badge ${enabled ? "tone-bad" : "tone-ok"}`}>
                {enabled ? t.killSwitch.on : t.killSwitch.off}
              </span>
            </div>
            <p className="mt-1 max-w-xl text-xs text-muted">
              {enabled
                ? t.killSwitch.onDescription(
                    reason ? serverText(reason, lang) : t.killSwitch.noReason
                  )
                : t.killSwitch.offDescription}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => dialogRef.current?.showModal()}
          className={`${openClass} shrink-0 px-4 py-2.5 text-xs`}
        >
          {enabled ? t.killSwitch.resume : t.killSwitch.activate}
        </button>
      </div>

      {/* Native <dialog>: focus trapping, Escape and top-layer stacking come built in. */}
      <dialog
        ref={dialogRef}
        aria-labelledby="kill-switch-title"
        className="m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl border border-line bg-card p-6 text-ink shadow-raised backdrop:bg-slate-950/60 backdrop:backdrop-blur-sm"
      >
        <h3 id="kill-switch-title" className="heading text-lg">
          {enabled ? t.killSwitch.confirmResume : t.killSwitch.confirmActivate}
        </h3>
        <p className="mt-1 text-sm text-muted">
          {enabled ? t.killSwitch.resumeBody : t.killSwitch.activateBody}
        </p>
        {!enabled && (
          <label className="mt-4 block text-xs font-medium text-muted">
            {t.killSwitch.reason}
            <input
              type="text"
              value={draftReason ?? serverText(DEFAULT_REASON, lang)}
              onChange={(e) => setDraftReason(e.target.value)}
              className="field mt-1.5 w-full px-3 py-2 text-sm"
            />
          </label>
        )}
        <div className="mt-6 flex justify-end gap-2">
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="btn-secondary px-4 py-2 text-xs"
          >
            {t.killSwitch.cancel}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void confirm()}
            className={`${confirmClass} px-4 py-2 text-xs`}
          >
            {saving ? t.killSwitch.updating : enabled ? t.killSwitch.resume : t.killSwitch.activate}
          </button>
        </div>
      </dialog>
    </div>
  );
};
