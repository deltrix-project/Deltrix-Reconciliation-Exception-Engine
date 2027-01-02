import React, { useEffect, useState } from "react";
import { getSettings, updateSettings } from "../api/settings";

const DEFAULT_FORM = {
  matchTolerance: "0.01",
  acceptThreshold: "0.85",
  reviewThreshold: "0.50",
  dueDaysDefault: "7",
};

export function ThresholdSettingsPanel({ onSaved }) {
  const [form, setForm] = useState(DEFAULT_FORM);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await getSettings();
        if (!active || !data) return;
        setForm({
          matchTolerance: String(
            data.matchTolerance ??
              data.match_tolerance ??
              DEFAULT_FORM.matchTolerance,
          ),
          acceptThreshold: String(
            data.acceptThreshold ??
              data.accept_threshold ??
              DEFAULT_FORM.acceptThreshold,
          ),
          reviewThreshold: String(
            data.reviewThreshold ??
              data.review_threshold ??
              DEFAULT_FORM.reviewThreshold,
          ),
          dueDaysDefault: String(
            data.dueDaysDefault ??
              data.due_days_default ??
              DEFAULT_FORM.dueDaysDefault,
          ),
        });
      } catch (err) {
        if (active) {
          setError(err?.message || "Failed to load settings");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  function handleChange(field) {
    return (e) => {
      setSuccess("");
      setError("");
      setForm((prev) => ({ ...prev, [field]: e.target.value }));
    };
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      const payload = {
        matchTolerance: form.matchTolerance.trim(),
        acceptThreshold: form.acceptThreshold.trim(),
        reviewThreshold: form.reviewThreshold.trim(),
        dueDaysDefault: Number(form.dueDaysDefault),
      };
      const updated = await updateSettings(payload);
      setSuccess("Settings saved.");
      if (onSaved) onSaved(updated);
    } catch (err) {
      setError(err?.message || "Failed to save settings");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="text-sm text-slate-500">
        Loading threshold settings...
      </div>
    );
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div>
        <h3 className="text-base font-semibold text-slate-900">
          Matching Thresholds
        </h3>
        <p className="text-xs text-slate-500">
          Decimal values are sent as exact strings for backend BigDecimal
          handling.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <label className="block text-sm">
          <span className="font-medium text-slate-700">Match Tolerance</span>
          <input
            type="text"
            inputMode="decimal"
            value={form.matchTolerance}
            onChange={handleChange("matchTolerance")}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono focus:border-slate-500 focus:outline-none"
          />
        </label>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">Accept Threshold</span>
          <input
            type="text"
            inputMode="decimal"
            value={form.acceptThreshold}
            onChange={handleChange("acceptThreshold")}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono focus:border-slate-500 focus:outline-none"
          />
        </label>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">Review Threshold</span>
          <input
            type="text"
            inputMode="decimal"
            value={form.reviewThreshold}
            onChange={handleChange("reviewThreshold")}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono focus:border-slate-500 focus:outline-none"
          />
        </label>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">
            Default SLA Due Days
          </span>
          <input
            type="number"
            min="1"
            step="1"
            value={form.dueDaysDefault}
            onChange={handleChange("dueDaysDefault")}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono focus:border-slate-500 focus:outline-none"
          />
        </label>
      </div>

      {error && <p className="text-sm text-red-600">{error}</p>}
      {success && <p className="text-sm text-emerald-700">{success}</p>}

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={saving}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {saving ? "Saving..." : "Save Settings"}
        </button>
      </div>
    </form>
  );
}

export default ThresholdSettingsPanel;
