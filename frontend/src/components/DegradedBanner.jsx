export function DegradedBanner({ modelVersion }) {
  if (!modelVersion || !modelVersion.includes('rules-only')) {
    return null;
  }

  return (
    <div className="degraded-banner dtx-enter" role="status">
      <div className="degraded-banner__badge dtx-degraded-pulse">RULES-ONLY FALLBACK</div>
      <div className="degraded-banner__text">
        <strong>Scoring service degraded ({modelVersion}):</strong> The ML scoring service was
        unavailable or timed out, so deterministic rule-based matching ran instead. Results are
        labelled <code>rules-only</code> and doubtful pairs still route to human review.
      </div>
    </div>
  );
}
