import React from "react";

export function DegradedBanner({ mlInfo, modelVersion, className = "" }) {
  const version =
    modelVersion ?? mlInfo?.modelVersion ?? mlInfo?.model_version ?? "";
  const isOffline =
    mlInfo?.online === false || mlInfo?.status === "RULES_ONLY_FALLBACK";
  const isRulesOnly =
    isOffline ||
    String(mlInfo?.mode || "")
      .toUpperCase()
      .includes("RULES") ||
    String(version).toLowerCase().includes("rules-only");

  if (!isRulesOnly) {
    return null;
  }

  return (
    <div
      role="status"
      className={`rounded-md border border-amber-400 bg-amber-50 px-4 py-3 text-sm text-amber-900 ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold">
          <span className="inline-block rounded bg-amber-200 px-2 py-0.5 text-xs uppercase tracking-wide text-amber-950">
            RULES-ONLY FALLBACK
          </span>
          <span>
            ML scoring service is unavailable; deterministic rules are active.
          </span>
        </div>
        {version && (
          <span className="font-mono text-xs text-amber-800">
            version: {version}
          </span>
        )}
      </div>
    </div>
  );
}

export default DegradedBanner;
