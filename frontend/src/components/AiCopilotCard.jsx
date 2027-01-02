import React, { useState } from "react";
import { analyzeWithCopilot } from "../api/ai";

export function AiCopilotCard({
  payload,
  title = "AI Reconciliation Copilot",
  onApplyNote,
}) {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  async function handleAnalyze() {
    setLoading(true);
    setError("");
    setCopied(false);
    try {
      const data = await analyzeWithCopilot(payload || {});
      setResult(data);
    } catch (err) {
      setError(err?.message || "Copilot analysis failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleCopyEmail() {
    if (!result?.vendor_email_draft) return;
    try {
      await navigator.clipboard.writeText(result.vendor_email_draft);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy email draft to clipboard.");
    }
  }

  const contradiction = Boolean(result?.contradiction_detected);

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-semibold text-slate-900">{title}</h3>
          <p className="text-xs text-slate-500">
            Grounded diagnosis, recommended action, and vendor email draft
          </p>
        </div>
        <button
          type="button"
          onClick={handleAnalyze}
          disabled={loading}
          className="rounded-md bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {loading
            ? "Analyzing..."
            : result
              ? "Re-analyze"
              : "Analyze with Copilot"}
        </button>
      </div>

      {error && (
        <p className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
          {error}
        </p>
      )}

      {result && (
        <div className="mt-4 space-y-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium text-slate-700">
              {result.mode || "RULES_FALLBACK_COPILOT"}
            </span>
            {contradiction && (
              <span className="rounded bg-amber-200 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-amber-950">
                Contradiction Flagged
              </span>
            )}
          </div>

          <div className="rounded-md bg-slate-50 p-3">
            <div className="text-xs font-semibold text-slate-500">
              Diagnosis
            </div>
            <p className="mt-1 text-slate-800">{result.diagnosis}</p>
          </div>

          <div className="rounded-md bg-slate-50 p-3">
            <div className="text-xs font-semibold text-slate-500">
              Recommended Action
            </div>
            <p className="mt-1 font-mono text-xs text-slate-900">
              {result.recommended_action}
            </p>
          </div>

          {result.suggested_note && (
            <div className="rounded-md bg-slate-50 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-500">
                  Suggested Note
                </span>
                {onApplyNote && (
                  <button
                    type="button"
                    onClick={() => onApplyNote(result.suggested_note)}
                    className="text-xs font-medium text-slate-700 underline hover:text-slate-950"
                  >
                    Use note
                  </button>
                )}
              </div>
              <p className="mt-1 text-xs text-slate-800">
                {result.suggested_note}
              </p>
            </div>
          )}

          {result.vendor_email_draft && (
            <div className="rounded-md border border-slate-200 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-500">
                  Vendor Email Draft
                </span>
                <button
                  type="button"
                  onClick={handleCopyEmail}
                  className="text-xs font-medium text-slate-700 underline hover:text-slate-950"
                >
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>
              <pre className="mt-2 whitespace-pre-wrap font-mono text-xs text-slate-700">
                {result.vendor_email_draft}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default AiCopilotCard;
