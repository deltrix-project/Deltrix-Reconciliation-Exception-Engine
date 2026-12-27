"""Root-cause classifier for unmatched and review reconciliation records (v3)."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any, Mapping, Sequence

import numpy as np

try:
    from .features import normalize_identifier
    from .features_v3 import build_pair_features_v3
except ImportError:
    from features import normalize_identifier
    from features_v3 import build_pair_features_v3

ALLOWED_CAUSES = (
    "FORMAT",
    "ROUNDING",
    "ID_TYPO",
    "MISSING_IN_SUPPLIER_DATA",
    "MISSING_IN_BOOKS",
    "AMOUNT_GAP",
    "DUPLICATE",
    "TIMING",
    "UNKNOWN",
)

SCENARIO_TO_CAUSE = {
    "format_variant": "FORMAT",
    "truncated_invoice": "FORMAT",
    "vendor_alias": "FORMAT",
    "rounding": "ROUNDING",
    "typo_invoice": "ID_TYPO",
    "ocr_confusion": "ID_TYPO",
    "digit_transposition": "ID_TYPO",
    "missing_supplier": "MISSING_IN_SUPPLIER_DATA",
    "lookalike": "MISSING_IN_SUPPLIER_DATA",
    "cross_vendor_lookalike": "MISSING_IN_SUPPLIER_DATA",
    "supplier_only": "MISSING_IN_BOOKS",
    "amount_gap": "AMOUNT_GAP",
    "tax_variant": "AMOUNT_GAP",
    "split_payment": "AMOUNT_GAP",
    "many_to_one": "AMOUNT_GAP",
    "credit_note": "AMOUNT_GAP",
    "duplicate_supplier": "DUPLICATE",
    "duplicate_books": "DUPLICATE",
    "date_shift": "TIMING",
    "date_swap": "TIMING",
    "month_boundary": "TIMING",
    "clean": "UNKNOWN",
}

CAUSE_FEATURE_NAMES = (
    "has_candidate",
    "is_books_side",
    "is_supplier_side",
    "candidate_score",
    "duplicate_like_count",
    "exact_amount_count",
    "same_vendor_count",
    "invoice_similarity",
    "invoice_exact",
    "inv_damerau_sim",
    "inv_token_set_ratio",
    "inv_digits_exact",
    "inv_suffix_match",
    "inv_ocr_norm_exact",
    "vendor_exact",
    "vendor_alias_like",
    "vendor_token_set_ratio",
    "amount_gap_rupees",
    "amount_gap_fraction",
    "amount_within_rounding",
    "amount_exact",
    "tax_variant_indicator",
    "is_negative_amount",
    "credit_note_sign_match",
    "date_gap_days",
    "date_month_end_proximity",
    "date_day_month_swap",
    "same_period",
)


def map_scenario_to_cause(scenario: str, primary_scenario: str | None = None) -> str:
    """Map generator scenario (and primary_scenario for combined) to the project Cause enum."""
    key = primary_scenario if (scenario == "combined" and primary_scenario) else scenario
    return SCENARIO_TO_CAUSE.get(key, "UNKNOWN")


def compute_record_context(records: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    """Compute leak-free block-level duplicate and frequency signals per record ID."""
    fp_counts: Counter[tuple[str, str, str]] = Counter()
    amt_counts: Counter[str] = Counter()
    vend_counts: Counter[str] = Counter()
    for rec in records:
        vn = normalize_identifier(str(rec.get("vendor", "")))
        inorm = normalize_identifier(str(rec.get("invoice", "")))
        amt_s = f"{Decimal(str(rec['amount'])):.2f}"
        fp_counts[(vn, inorm, amt_s)] += 1
        amt_counts[amt_s] += 1
        vend_counts[vn] += 1

    out: dict[str, dict[str, int]] = {}
    for rec in records:
        vn = normalize_identifier(str(rec.get("vendor", "")))
        inorm = normalize_identifier(str(rec.get("invoice", "")))
        amt_s = f"{Decimal(str(rec['amount'])):.2f}"
        out[str(rec["id"])] = {
            "duplicateLikeCount": max(0, fp_counts[(vn, inorm, amt_s)] - 1),
            "exactAmountCount": amt_counts[amt_s],
            "sameVendorCount": vend_counts[vn],
        }
    return out


def build_cause_features(
    record: Mapping[str, Any],
    best_candidate: Mapping[str, Any] | None = None,
    side: str = "BOOKS",
    score: float | None = None,
    context: Mapping[str, int] | None = None,
) -> dict[str, float]:
    """Build numeric feature dict for root-cause classification without touching labels."""
    side_u = side.upper()
    is_books = 1.0 if side_u == "BOOKS" else 0.0
    is_sup = 1.0 if side_u == "SUPPLIER" else 0.0
    ctx = context or {}
    dup_cnt = float(ctx.get("duplicateLikeCount", 0))
    amt_cnt = float(ctx.get("exactAmountCount", 1))
    vend_cnt = float(ctx.get("sameVendorCount", 1))
    cand_score = float(score) if score is not None else -1.0

    feats: dict[str, float] = {name: 0.0 for name in CAUSE_FEATURE_NAMES}
    feats["has_candidate"] = 1.0 if best_candidate is not None else 0.0
    feats["is_books_side"] = is_books
    feats["is_supplier_side"] = is_sup
    feats["candidate_score"] = cand_score
    feats["duplicate_like_count"] = dup_cnt
    feats["exact_amount_count"] = amt_cnt
    feats["same_vendor_count"] = vend_cnt
    feats["is_negative_amount"] = 1.0 if Decimal(str(record["amount"])) < 0 else 0.0

    if best_candidate is not None:
        b_rec, s_rec = (record, best_candidate) if is_books else (best_candidate, record)
        pf = build_pair_features_v3(b_rec, s_rec)
        amt_gap = Decimal(str(pf["amount_gap_rupees"]))
        feats["invoice_similarity"] = float(pf["invoice_similarity"])
        feats["invoice_exact"] = float(pf["invoice_exact"])
        feats["inv_damerau_sim"] = float(pf["inv_damerau_sim"])
        feats["inv_token_set_ratio"] = float(pf["inv_token_set_ratio"])
        feats["inv_digits_exact"] = float(pf["inv_digits_exact"])
        feats["inv_suffix_match"] = float(pf["inv_suffix_match"])
        feats["inv_ocr_norm_exact"] = float(pf["inv_ocr_norm_exact"])
        feats["vendor_exact"] = float(pf["vendor_exact"])
        feats["vendor_alias_like"] = float(pf["vendor_alias_like"])
        feats["vendor_token_set_ratio"] = float(pf["vendor_token_set_ratio"])
        feats["amount_gap_rupees"] = float(amt_gap)
        feats["amount_gap_fraction"] = float(pf["amount_gap_fraction"])
        feats["amount_within_rounding"] = 1.0 if (Decimal("0.00") < amt_gap <= Decimal("1.00")) else 0.0
        feats["amount_exact"] = 1.0 if amt_gap == Decimal("0.00") else 0.0
        feats["tax_variant_indicator"] = float(pf["tax_variant_indicator"])
        feats["is_negative_amount"] = float(pf["is_negative_amount"])
        feats["credit_note_sign_match"] = float(pf["credit_note_sign_match"])
        feats["date_gap_days"] = float(pf["date_gap_days"])
        feats["date_month_end_proximity"] = float(pf["date_month_end_proximity"])
        feats["date_day_month_swap"] = float(pf["date_day_month_swap"])
        feats["same_period"] = float(pf["same_period"])

    return feats


def cause_feature_vector(
    record: Mapping[str, Any],
    best_candidate: Mapping[str, Any] | None = None,
    side: str = "BOOKS",
    score: float | None = None,
    context: Mapping[str, int] | None = None,
) -> list[float]:
    f = build_cause_features(record, best_candidate, side=side, score=score, context=context)
    return [float(f[name]) for name in CAUSE_FEATURE_NAMES]


def rule_classify_cause(feats: Mapping[str, float]) -> str:
    """Deterministic rule baseline for root-cause classification."""
    if feats["duplicate_like_count"] >= 1.0:
        return "DUPLICATE"
    if feats["has_candidate"] < 0.5:
        return "MISSING_IN_SUPPLIER_DATA" if feats["is_books_side"] >= 0.5 else "MISSING_IN_BOOKS"
    if feats["vendor_token_set_ratio"] < 0.72 and feats["inv_damerau_sim"] < 0.65:
        return "MISSING_IN_SUPPLIER_DATA" if feats["is_books_side"] >= 0.5 else "MISSING_IN_BOOKS"
    if feats["amount_within_rounding"] >= 0.5 and feats["invoice_exact"] >= 0.5:
        return "ROUNDING"
    if feats["tax_variant_indicator"] >= 0.5 or feats["amount_gap_rupees"] > 1.0:
        return "AMOUNT_GAP"
    if feats["invoice_exact"] < 0.5 and (feats["inv_ocr_norm_exact"] >= 0.5 or feats["inv_damerau_sim"] >= 0.72):
        if feats["inv_suffix_match"] >= 0.5 and feats["inv_damerau_sim"] < 0.70:
            return "FORMAT"
        return "ID_TYPO"
    if feats["vendor_alias_like"] >= 0.5 or (feats["invoice_exact"] < 0.5 and feats["inv_token_set_ratio"] >= 0.80):
        return "FORMAT"
    if feats["date_gap_days"] > 0.0:
        return "TIMING"
    return "UNKNOWN"


def format_cause_reason(cause: str, feats: Mapping[str, float]) -> str:
    """Short human-readable explanation for a predicted root cause."""
    if cause == "DUPLICATE":
        return f"Record matches {int(feats['duplicate_like_count']) + 1} identical entries on the same side"
    if cause == "MISSING_IN_SUPPLIER_DATA":
        return "No valid matching supplier entry found for books record"
    if cause == "MISSING_IN_BOOKS":
        return "No valid matching books entry found for supplier record"
    if cause == "ROUNDING":
        return f"Small amount variance of {feats['amount_gap_rupees']:.2f} within rounding tolerance"
    if cause == "AMOUNT_GAP":
        if feats["tax_variant_indicator"] >= 0.5:
            return f"Amount differs by {feats['amount_gap_rupees']:.2f} (consistent with GST tax rate ratio)"
        return f"Material amount discrepancy of {feats['amount_gap_rupees']:.2f}"
    if cause == "ID_TYPO":
        if feats["inv_ocr_norm_exact"] >= 0.5:
            return "Invoice matches after OCR character normalization (0/O, 1/l, 5/S, 8/B)"
        return f"Invoice identifier differs slightly (Damerau similarity {feats['inv_damerau_sim']:.0%})"
    if cause == "FORMAT":
        if feats["vendor_alias_like"] >= 0.5:
            return "Vendor name differs via business alias/abbreviation"
        return "Invoice formatting or prefix differs while core digits align"
    if cause == "TIMING":
        if feats["date_day_month_swap"] >= 0.5:
            return "Posting dates appear to have day and month swapped"
        return f"Posting date offset of {int(feats['date_gap_days'])} days"
    return "Insufficient discrepancy signal; manual review required"


def multiclass_brier_score(y_true_indices: np.ndarray, probs: np.ndarray) -> float:
    n, k = probs.shape
    if n == 0:
        return 0.0
    one_hot = np.zeros((n, k), dtype=np.float64)
    one_hot[np.arange(n), y_true_indices] = 1.0
    return float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))
