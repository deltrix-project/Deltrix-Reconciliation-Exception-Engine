-- Persist exact unmatched count (leftover books + leftover suppliers) on reconciliation_runs.
-- Nullable so pre-V5 runs remain NULL and fall back to counting unmatched books rows in match_pairs.

ALTER TABLE reconciliation_runs
  ADD COLUMN unmatched_count INT NULL;
