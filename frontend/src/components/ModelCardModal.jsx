import React, { useEffect, useState } from "react";
import { getMlInfo } from "../api/ml";

export function ModelCardModal({ isOpen, onClose, initialInfo = null }) {
  const [info, setInfo] = useState(initialInfo);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    if (initialInfo) {
      setInfo(initialInfo);
    }

    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await getMlInfo();
        if (active) setInfo(data);
      } catch (err) {
        if (active)
          setError(err?.message || "Unable to load ML model metadata.");
      } finally {
        if (active) setLoading(false);
      }
    }

    load();
    return () => {
      active = false;
    };
  }, [isOpen, initialInfo]);

  if (!isOpen) return null;

  const modelVersion =
    info?.modelVersion ?? info?.model_version ?? "rules-only";
  const modelType =
    info?.modelType ?? info?.model_type ?? "Deterministic Rules";
  const status =
    info?.status ?? (info?.online ? "ACTIVE" : "RULES_ONLY_FALLBACK");
  const mode = info?.mode ?? (info?.online ? "ML_LIVE" : "RULES_ONLY");
  const isLive = info?.online === true || mode === "ML_LIVE";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="model-card-title"
    >
      <div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h2
              id="model-card-title"
              className="text-base font-semibold text-slate-900"
            >
              ML Model Card
            </h2>
            <p className="text-xs text-slate-500">
              Live metadata from GET /api/ml/info
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded px-2 py-1 text-sm text-slate-500 hover:bg-slate-100 hover:text-slate-800"
          >
            Close
          </button>
        </div>

        <div className="space-y-4 px-5 py-4 text-sm">
          {loading && (
            <p className="text-slate-500">Loading model metadata...</p>
          )}
          {error && <p className="text-red-600">{error}</p>}

          {!loading && info && (
            <>
              <div className="flex items-center gap-2">
                <span
                  className={`inline-block rounded px-2 py-0.5 text-xs font-semibold uppercase tracking-wide ${
                    isLive
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-amber-100 text-amber-900"
                  }`}
                >
                  {status}
                </span>
                <span className="font-mono text-xs text-slate-600">{mode}</span>
              </div>

              <dl className="grid grid-cols-1 gap-3 rounded-md bg-slate-50 p-4 sm:grid-cols-2">
                <div>
                  <dt className="text-xs font-medium text-slate-500">
                    Model Version
                  </dt>
                  <dd className="mt-0.5 font-mono text-xs text-slate-900">
                    {modelVersion}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-slate-500">
                    Service URL
                  </dt>
                  <dd className="mt-0.5 font-mono text-xs text-slate-900">
                    {info.serviceUrl || "N/A"}
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-xs font-medium text-slate-500">
                    Model Type
                  </dt>
                  <dd className="mt-0.5 text-xs text-slate-900">{modelType}</dd>
                </div>
              </dl>

              {info.activeSettings && (
                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Active Thresholds
                  </h3>
                  <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 p-3 font-mono text-xs text-slate-800 sm:grid-cols-4">
                    <div>
                      <span className="block text-[10px] text-slate-500">
                        Tolerance
                      </span>
                      {String(
                        info.activeSettings.matchTolerance ??
                          info.activeSettings.match_tolerance ??
                          "-",
                      )}
                    </div>
                    <div>
                      <span className="block text-[10px] text-slate-500">
                        Accept
                      </span>
                      {String(
                        info.activeSettings.acceptThreshold ??
                          info.activeSettings.accept_threshold ??
                          "-",
                      )}
                    </div>
                    <div>
                      <span className="block text-[10px] text-slate-500">
                        Review
                      </span>
                      {String(
                        info.activeSettings.reviewThreshold ??
                          info.activeSettings.review_threshold ??
                          "-",
                      )}
                    </div>
                    <div>
                      <span className="block text-[10px] text-slate-500">
                        Due Days
                      </span>
                      {String(
                        info.activeSettings.dueDaysDefault ??
                          info.activeSettings.due_days_default ??
                          "-",
                      )}
                    </div>
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div className="flex justify-end border-t border-slate-200 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md bg-slate-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-slate-800"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}

export default ModelCardModal;
