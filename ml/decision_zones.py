"""Chosen M12 decision thresholds and score-zone classification."""

ACCEPT_THRESHOLD = 0.90
REJECT_THRESHOLD = 0.30
MIN_AUTO_ACCEPT_PRECISION_TARGET = 0.995


def classify_score(
    score,
    accept_threshold=ACCEPT_THRESHOLD,
    reject_threshold=REJECT_THRESHOLD,
):
    """Return accept, review, or reject for a single candidate score."""
    score = float(score)
    if not 0 <= score <= 1:
        raise ValueError("score must be between 0 and 1")
    if not 0 <= reject_threshold < accept_threshold <= 1:
        raise ValueError("thresholds must satisfy 0 <= reject < accept <= 1")
    if score >= accept_threshold:
        return "accept"
    if score <= reject_threshold:
        return "reject"
    return "review"
