import { useEffect } from 'react';
import { Badge } from './Badge';

function formatPct(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—';
  }
  return `${(Number(value) * 100).toFixed(digits)}%`;
}

function formatCoef(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—';
  }
  const num = Number(value);
  return `${num >= 0 ? '+' : ''}${num.toFixed(4)}`;
}

export function ModelCardModal({ open, onClose, mlInfo, loading, onRefresh }) {
  useEffect(() => {
    if (!open) return undefined;
    function handleKeyDown(e) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const isOnline = Boolean(mlInfo?.online);
  const testMethods = mlInfo?.testMetrics?.methods || {};
  const valLogreg = mlInfo?.validationMetrics?.logistic_regression || {};
  const valHgb = mlInfo?.validationMetrics?.optional_gradient_boosting?.metrics || {};
  const valRules = mlInfo?.validationMetrics?.rules || {};

  const precision = mlInfo?.precision ?? valHgb.precision ?? valLogreg.precision;
  const recall = mlInfo?.recall ?? valHgb.recall ?? valLogreg.recall;
  const f1 = mlInfo?.f1 ?? valHgb.f1 ?? valLogreg.f1;
  const falseAcceptRate = mlInfo?.falseAcceptRate ?? valHgb.false_accept_rate ?? valLogreg.false_accept_rate;

  const features = Array.isArray(mlInfo?.features) ? mlInfo.features : [];
  const coefficients = mlInfo?.coefficients || {};
  const featureImportances = mlInfo?.featureImportances || {};
  const activeSettings = mlInfo?.activeSettings || {};
  const zoneAccept = activeSettings.zoneAccept ?? mlInfo?.activeThresholds?.zoneAccept ?? mlInfo?.zoneAccept ?? 0.9;
  const zoneReject = activeSettings.zoneReject ?? mlInfo?.activeThresholds?.zoneReject ?? mlInfo?.zoneReject ?? 0.3;
  const matchTolerance = activeSettings.matchTolerance ?? 1.0;

  const availableModels = Array.isArray(mlInfo?.availableModels) ? mlInfo.availableModels : [];
  const rulesBench = testMethods.rules_baseline || testMethods.rules || valRules;

  const comparisonRows = [];
  if (availableModels.length > 0) {
    for (const m of availableModels) {
      comparisonRows.push({
        label: m.displayName || m.modelId,
        split: m.evaluatedOn === 'test' ? 'Test' : 'Validation',
        precision: m.precision,
        recall: m.recall,
        f1: m.f1,
        falseAcceptRate: m.falseAcceptRate,
        speedMs: m.inferenceSpeedMsPer1k,
      });
    }
    if (rulesBench && rulesBench.precision !== undefined) {
      comparisonRows.push({
        label: 'Rules Baseline',
        split: testMethods.rules_baseline || testMethods.rules ? 'Test' : 'Validation',
        precision: rulesBench.precision,
        recall: rulesBench.recall,
        f1: rulesBench.f1,
        falseAcceptRate: rulesBench.false_accept_rate,
        speedMs: rulesBench.inference_speed_ms_per_1k,
      });
    }
  } else {
    if (testMethods.rules || valRules.precision !== undefined) {
      comparisonRows.push({
        label: 'Rules Baseline',
        split: testMethods.rules ? 'Test' : 'Validation',
        precision: testMethods.rules?.precision ?? valRules.precision,
        recall: testMethods.rules?.recall ?? valRules.recall,
        f1: testMethods.rules?.f1 ?? valRules.f1,
        falseAcceptRate: testMethods.rules?.false_accept_rate ?? valRules.false_accept_rate,
        speedMs: null,
      });
    }
    if (testMethods.logistic_regression || valLogreg.precision !== undefined) {
      comparisonRows.push({
        label: 'Logistic Regression',
        split: testMethods.logistic_regression ? 'Test' : 'Validation',
        precision: testMethods.logistic_regression?.precision ?? valLogreg.precision,
        recall: testMethods.logistic_regression?.recall ?? valLogreg.recall,
        f1: testMethods.logistic_regression?.f1 ?? valLogreg.f1,
        falseAcceptRate: testMethods.logistic_regression?.false_accept_rate ?? valLogreg.false_accept_rate,
        speedMs: null,
      });
    }
    if (testMethods.hist_gradient_boosting || valHgb.precision !== undefined) {
      comparisonRows.push({
        label: 'HistGradientBoosting (Active)',
        split: testMethods.hist_gradient_boosting ? 'Test' : 'Validation',
        precision: testMethods.hist_gradient_boosting?.precision ?? valHgb.precision,
        recall: testMethods.hist_gradient_boosting?.recall ?? valHgb.recall,
        f1: testMethods.hist_gradient_boosting?.f1 ?? valHgb.f1,
        falseAcceptRate: testMethods.hist_gradient_boosting?.false_accept_rate ?? valHgb.false_accept_rate,
        speedMs: null,
      });
    }
  }

  const maxImportance = Math.max(0.001, ...Object.values(featureImportances).map((v) => Number(v) || 0));

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="model-card-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card glass-panel dtx-glass dtx-enter">
        <div className="modal-card__header">
          <div>
            <span className="eyebrow">Live ML Intelligence &amp; Model Card</span>
            <h2 id="model-card-title">{mlInfo?.modelVersion || 'ML Scoring Engine'}</h2>
            <p className="muted">
              {mlInfo?.modelType || 'scikit-learn HistGradientBoostingClassifier'}
              {mlInfo?.trainedDate ? ` · Trained ${mlInfo.trainedDate}` : ''}
              {' · Contradiction Guardrail Enabled · Synthetic benchmark'}
            </p>
          </div>
          <div className="badge-row">
            <Badge
              value={isOnline ? 'ML: ACTIVE' : 'RULES-ONLY FALLBACK'}
              tone={isOnline ? 'success' : 'warning'}
            />
            <button
              type="button"
              className="btn btn--sm btn--secondary"
              onClick={onRefresh}
              disabled={loading}
            >
              {loading ? 'Refreshing...' : 'Refresh'}
            </button>
            <button type="button" className="btn btn--sm btn--ghost" onClick={onClose}>
              Close
            </button>
          </div>
        </div>

        {!isOnline && (
          <div className="degraded-banner" role="status">
            <div className="degraded-banner__badge">FALLBACK ACTIVE</div>
            <div className="degraded-banner__text">
              {mlInfo?.message ||
                'Python ML scoring service on port 8000 is offline. Spring Boot automatically routes reconciliation to deterministic rules.'}
            </div>
          </div>
        )}

        <div className="kpi-grid">
          <div className="kpi-tile glass-card dtx-aura-card">
            <span className="kpi-tile__label">Precision</span>
            <strong className="kpi-tile__value">{formatPct(precision)}</strong>
          </div>
          <div className="kpi-tile glass-card dtx-aura-card">
            <span className="kpi-tile__label">Recall</span>
            <strong className="kpi-tile__value">{formatPct(recall)}</strong>
          </div>
          <div className="kpi-tile glass-card dtx-aura-card">
            <span className="kpi-tile__label">F1 Score</span>
            <strong className="kpi-tile__value">{formatPct(f1)}</strong>
          </div>
          <div className="kpi-tile glass-card dtx-aura-card">
            <span className="kpi-tile__label">False-Accept Rate</span>
            <strong className="kpi-tile__value">{formatPct(falseAcceptRate)}</strong>
          </div>
        </div>

        <div className="model-thresholds-bar">
          <div>
            <span className="muted">Active Zone Accept:</span>{' '}
            <strong className="mono">{Number(zoneAccept).toFixed(2)}</strong>
          </div>
          <div>
            <span className="muted">Active Zone Reject:</span>{' '}
            <strong className="mono">{Number(zoneReject).toFixed(2)}</strong>
          </div>
          <div>
            <span className="muted">Match Tolerance:</span>{' '}
            <strong className="mono">{Number(matchTolerance).toFixed(2)}</strong>
          </div>
        </div>

        {comparisonRows.length > 0 && (
          <div className="evidence-section">
            <h4>3-Model Comparison vs Rule Baseline (Synthetic Data)</h4>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Method</th>
                    <th>Split</th>
                    <th className="text-right">Precision</th>
                    <th className="text-right">Recall</th>
                    <th className="text-right">F1</th>
                    <th className="text-right">False-Accept Rate</th>
                    <th className="text-right">Inference Speed</th>
                  </tr>
                </thead>
                <tbody>
                  {comparisonRows.map((row) => (
                    <tr key={row.label}>
                      <td>
                        <strong>{row.label}</strong>
                      </td>
                      <td>{row.split}</td>
                      <td className="text-right mono">{formatPct(row.precision)}</td>
                      <td className="text-right mono">{formatPct(row.recall)}</td>
                      <td className="text-right mono">{formatPct(row.f1)}</td>
                      <td className="text-right mono">{formatPct(row.falseAcceptRate)}</td>
                      <td className="text-right mono">
                        {row.speedMs !== null && row.speedMs !== undefined ? `${Number(row.speedMs).toFixed(2)} ms/1k` : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {features.length > 0 && (
          <div className="evidence-section">
            <h4>Trained Feature Importances &amp; Weights ({features.length} Shared Features)</h4>
            <div className="feature-chip-grid">
              {features.map((feat) => {
                const imp = featureImportances[feat];
                const impPct = imp !== undefined ? Math.round((Number(imp) / maxImportance) * 100) : 0;
                return (
                  <div key={feat} className="feature-chip">
                    <div className="feature-chip__top">
                      <code>{feat}</code>
                      {imp !== undefined ? (
                        <span className="mono coef coef--pos">imp={(Number(imp) * 100).toFixed(1)}%</span>
                      ) : (
                        coefficients[feat] !== undefined && (
                          <span className={`mono coef ${coefficients[feat] >= 0 ? 'coef--pos' : 'coef--neg'}`}>
                            w={formatCoef(coefficients[feat])}
                          </span>
                        )
                      )}
                    </div>
                    {imp !== undefined && (
                      <div className="mini-bar" aria-hidden="true">
                        <div className="mini-bar__fill" style={{ width: `${impPct}%` }} />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
