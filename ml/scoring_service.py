"""FastAPI scoring & applied-AI copilot service for Deltrix (M14+ and v3)."""

import json
import os
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

import joblib
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from rapidfuzz import fuzz, process
from rapidfuzz.distance import Levenshtein
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching
from scipy.special import expit

try:
    from .assign_matches import assign_score_matrix
    from .cause_classifier import (
        ALLOWED_CAUSES,
        CAUSE_FEATURE_NAMES,
        build_cause_features,
        format_cause_reason,
    )
    from .decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD, classify_score
    from .features import FEATURE_NAMES, build_pair_features, normalize_identifier
    from .features_v3 import (
        FEATURE_NAMES_V3,
        build_block_features_v3,
        build_pair_features_v3,
        generate_candidates_v3,
    )
    from .group_detector import detect_group_payments
    from .score_offline import DEFAULT_METADATA, DEFAULT_MODEL
except ImportError:
    from assign_matches import assign_score_matrix
    from cause_classifier import (
        ALLOWED_CAUSES,
        CAUSE_FEATURE_NAMES,
        build_cause_features,
        format_cause_reason,
    )
    from decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD, classify_score
    from features import FEATURE_NAMES, build_pair_features, normalize_identifier
    from features_v3 import (
        FEATURE_NAMES_V3,
        build_block_features_v3,
        build_pair_features_v3,
        generate_candidates_v3,
    )
    from group_detector import detect_group_payments
    from score_offline import DEFAULT_METADATA, DEFAULT_MODEL

ML_DIR = Path(__file__).resolve().parent
DEFAULT_GRADIENT_MODEL = ML_DIR / "artifacts" / "m08" / "hist_gradient_boosting.joblib"
DEFAULT_V3_ARTIFACT_DIR = ML_DIR / "artifacts" / "v3"
DEFAULT_TEST_METRICS = ML_DIR / "data" / "m16_test_metrics.json"
FAST_BLOCK_PAIR_THRESHOLD = 2_000
MAX_BOOKS_PER_BLOCK = 5_000
MAX_SUPPLIERS_PER_BLOCK = 5_000
MAX_TOTAL_RECORDS_PER_REQUEST = 15_000
CONTRADICTION_WARNING = "High score overridden by supplier/date contradiction — human review required"
CONTRADICTION_MAX_DATE_GAP_DAYS = 14
CONTRADICTION_MIN_INVOICE_SIM = 0.75
# Aligned with LiveMlClient.classifyCauses (>= 0.45) to avoid divergent UNKNOWN fallbacks.
CAUSE_CONFIDENCE_THRESHOLD = 0.45


class TransactionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    vendor: str
    invoice: str
    date: str
    amount: Decimal


class ScoreBlock(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    block_id: str = Field(alias="blockId")
    books: list[TransactionRecord]
    suppliers: list[TransactionRecord]


class ScoreRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    blocks: list[ScoreBlock]
    zone_accept: float | None = Field(default=None, alias="zoneAccept")
    zone_reject: float | None = Field(default=None, alias="zoneReject")
    model_id: str | None = Field(default=None, alias="modelId")
    model_choice: str | None = Field(default=None, alias="modelChoice")


class Contribution(BaseModel):
    feature: str
    value: float
    contribution: float


class FeatureSignals(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    invoice_similarity: float = Field(alias="invoiceSimilarity")
    invoice_exact: bool = Field(alias="invoiceExact")
    amount_gap: float | None = Field(alias="amountGap")
    amount_gap_fraction: float | None = Field(alias="amountGapFraction")
    date_gap_days: int | None = Field(alias="dateGapDays")
    vendor_match: str = Field(alias="vendorMatch")
    same_period: bool = Field(alias="samePeriod")
    contradiction_triggered: bool = Field(default=False, alias="contradictionTriggered")
    contradiction_reason: str | None = Field(default=None, alias="contradictionReason")


class RecordScore(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    block_id: str = Field(alias="blockId")
    books_id: str = Field(alias="booksId")
    supplier_id: str | None = Field(alias="supplierId")
    score: float
    zone: Literal["ACCEPT", "REVIEW", "REJECT"]
    contributions: list[Contribution]
    feature_signals: FeatureSignals = Field(alias="featureSignals")
    reasons: str
    model_version: str = Field(alias="modelVersion")


class ScoreResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    model_version: str = Field(alias="modelVersion")
    model_id: str | None = Field(default=None, alias="modelId")
    zone_accept: float = Field(alias="zoneAccept")
    zone_reject: float = Field(alias="zoneReject")
    results: list[RecordScore]


class ModelInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    model_version: str = Field(alias="modelVersion")
    model_type: str = Field(alias="modelType")
    default_model_id: str | None = Field(default=None, alias="defaultModelId")
    available_models: list[dict[str, Any]] = Field(default_factory=list, alias="availableModels")
    scikit_learn_version: str | None = Field(default=None, alias="scikitLearnVersion")
    features: list[str]
    trained_date: str | None = Field(alias="trainedDate")
    trained_on: str | None = Field(default=None, alias="trainedOn")
    evaluated_on: str | None = Field(default=None, alias="evaluatedOn")
    synthetic_data: bool = Field(default=True, alias="syntheticData")
    model_loaded: bool = Field(alias="modelLoaded")
    zone_accept: float = Field(alias="zoneAccept")
    zone_reject: float = Field(alias="zoneReject")
    active_thresholds: dict[str, float] = Field(default_factory=dict, alias="activeThresholds")
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    false_accept_rate: float | None = Field(default=None, alias="falseAcceptRate")
    validation_metrics: dict[str, Any] = Field(alias="validationMetrics")
    test_metrics: dict[str, Any] | None = Field(default=None, alias="testMetrics")
    coefficients: dict[str, float] = Field(default_factory=dict)
    feature_importances: dict[str, float] = Field(default_factory=dict, alias="featureImportances")
    feature_set_version: str = Field(default="v1", alias="featureSetVersion")
    thresholds: dict[str, float] = Field(default_factory=dict)


class CauseItemRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    record_id: str = Field(alias="recordId")
    side: Literal["BOOKS", "SUPPLIER"] = "BOOKS"
    record: TransactionRecord
    best_candidate: TransactionRecord | None = Field(default=None, alias="bestCandidate")
    score: float | None = None
    zone: str | None = None
    context: dict[str, int] | None = None


class ClassifyCausesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    items: list[CauseItemRequest]


class CausePrediction(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    record_id: str = Field(alias="recordId")
    cause: str
    probability: float
    probabilities: dict[str, float]
    reason: str


class ClassifyCausesResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    model_version: str = Field(alias="modelVersion")
    results: list[CausePrediction]


class AiAnalyzeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")

    pair_id: int | str | None = Field(default=None, alias="pairId")
    case_id: int | str | None = Field(default=None, alias="caseId")
    books_record: dict[str, Any] | None = Field(default=None, alias="booksRecord")
    supplier_record: dict[str, Any] | None = Field(default=None, alias="supplierRecord")
    score: float | None = None
    zone: str | None = None
    reasons: str | None = None
    signals: dict[str, Any] | None = None
    vendor: str | None = None
    invoice: str | None = None
    value_amount: Decimal | float | str | None = Field(default=None, alias="valueAmount")
    cause: str | None = None
    status: str | None = None
    due_date: str | None = Field(default=None, alias="dueDate")
    age_days: int | None = Field(default=None, alias="ageDays")
    record: dict[str, Any] | None = None
    tolerance: Decimal | float | str | None = None


class AiAnalyzeResponse(BaseModel):
    diagnosis: str
    recommended_action: str
    suggested_note: str
    vendor_email_draft: str
    mode: str = "APPLIED_AI_COPILOT"
    contradiction_detected: bool = False


def _compute_f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    denom = precision + recall
    if denom <= 0:
        return 0.0
    return round(2.0 * precision * recall / denom, 6)


def _compute_false_accept_rate(
    false_positives: int | float | None,
    true_positives: int | float | None,
    precision: float | None = None,
) -> float | None:
    if false_positives is not None and true_positives is not None:
        accepted = float(false_positives) + float(true_positives)
        if accepted > 0:
            return round(float(false_positives) / accepted, 6)
    if precision is not None:
        return round(max(0.0, 1.0 - float(precision)), 6)
    return None


def _build_feature_signals(
    features: dict[str, int | Decimal],
    contradiction_triggered: bool = False,
    contradiction_reason: str | None = None,
) -> FeatureSignals:
    if features["vendor_exact"]:
        vendor_match = "EXACT"
    elif features["vendor_one_char_off"]:
        vendor_match = "ONE_CHAR_OFF"
    else:
        vendor_match = "DIFFERENT"
    return FeatureSignals(
        invoiceSimilarity=round(float(features["invoice_similarity"]), 4),
        invoiceExact=bool(features["invoice_exact"]),
        amountGap=round(float(features["amount_gap_rupees"]), 2),
        amountGapFraction=round(float(features["amount_gap_fraction"]), 4),
        dateGapDays=int(features["date_gap_days"]),
        vendorMatch=vendor_match,
        samePeriod=bool(features["same_period"]),
        contradictionTriggered=contradiction_triggered,
        contradictionReason=contradiction_reason,
    )


def _format_human_reasons(
    features: dict[str, int | Decimal],
    prefix: str | None = None,
) -> str:
    parts: list[str] = []
    if prefix:
        parts.append(prefix)

    if features["invoice_exact"]:
        parts.append("Exact normalized invoice match")
    else:
        pct = round(float(features["invoice_similarity"]) * 100)
        parts.append(f"Invoice similarity {pct}%")

    if features["vendor_exact"]:
        parts.append("exact vendor")
    elif features["vendor_one_char_off"]:
        parts.append("vendor 1-char diff")
    else:
        parts.append("different vendor")

    amount_gap = Decimal(str(features["amount_gap_rupees"]))
    if amount_gap == 0:
        parts.append("exact amount")
    else:
        parts.append(f"amount gap {amount_gap:.2f}")

    date_gap = int(features["date_gap_days"])
    if date_gap == 0:
        parts.append("same date")
    else:
        parts.append(f"date offset {date_gap}d")

    return "; ".join(parts)[:400]


def _extract_feature_weights(
    model: Any,
    surrogate_model: Any | None = None,
    feature_importances: dict[str, float] | None = None,
) -> np.ndarray:
    if hasattr(model, "coef_"):
        return np.asarray(model.coef_[0], dtype=np.float64)
    if surrogate_model is not None and hasattr(surrogate_model, "coef_"):
        return np.asarray(surrogate_model.coef_[0], dtype=np.float64)
    # Signed directional weights scaled by importances if linear surrogate is absent
    signs = np.array([2.0, 2.5, -1.5, -0.5, -0.6, 2.0, -1.0, -2.0, 1.5], dtype=np.float64)
    if feature_importances:
        imp = np.array([max(0.05, float(feature_importances.get(n, 0.1))) for n in FEATURE_NAMES])
        return signs * (1.0 + imp * 2.0)
    return signs


def _evaluate_contradiction(signals: dict[str, Any]) -> tuple[bool, str | None]:
    vendor_match = str(signals.get("vendorMatch", "EXACT")).upper()
    inv_sim = signals.get("invoiceSimilarity")
    date_gap = signals.get("dateGapDays")

    reasons: list[str] = []
    if vendor_match not in ("EXACT",):
        reasons.append(f"supplier vendor mismatch ({vendor_match})")
    if inv_sim is not None and float(inv_sim) < CONTRADICTION_MIN_INVOICE_SIM:
        reasons.append(f"low invoice similarity ({round(float(inv_sim) * 100)}%)")
    if date_gap is not None and int(date_gap) > CONTRADICTION_MAX_DATE_GAP_DAYS:
        reasons.append(f"excessive date gap ({int(date_gap)}d)")

    if reasons:
        return True, f"{CONTRADICTION_WARNING} ({', '.join(reasons)})"
    return False, None


def _explain_pair(
    book: dict[str, Any],
    supplier: dict[str, Any],
    weights: np.ndarray,
    prefix: str | None = None,
) -> tuple[list[Contribution], FeatureSignals, str]:
    features = build_pair_features(book, supplier)
    contribution_rows = [
        Contribution(
            feature=name,
            value=float(features[name]),
            contribution=round(float(weights[index]) * float(features[name]), 6),
        )
        for index, name in enumerate(FEATURE_NAMES)
    ]
    contribution_rows.sort(key=lambda row: abs(row.contribution), reverse=True)
    signals = _build_feature_signals(features)
    reasons = _format_human_reasons(features, prefix=prefix)
    return contribution_rows, signals, reasons


def _validate_block(block: ScoreBlock) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    books = [record.model_dump() for record in block.books]
    suppliers = [record.model_dump() for record in block.suppliers]
    for label, records in (("books", books), ("supplier", suppliers)):
        ids = [record["id"] for record in records]
        if any(not value for value in ids) or len(ids) != len(set(ids)):
            raise ValueError(f"{label} IDs must be present and unique within each block")
    return books, suppliers


def _score_vendor_block_exact(
    books: list[dict[str, Any]],
    suppliers: list[dict[str, Any]],
    model: Any,
    reject_threshold: float,
    batch_size: int = 20_000,
):
    book_ids = [book["id"] for book in books]
    supplier_ids = [supplier["id"] for supplier in suppliers]
    scores = np.empty((len(books), len(suppliers)), dtype=float)
    total_pairs = len(books) * len(suppliers)

    for start in range(0, total_pairs, batch_size):
        flat_indices = np.arange(start, min(start + batch_size, total_pairs))
        book_indices, supplier_indices = np.divmod(flat_indices, len(suppliers))
        feature_rows = []
        for book_index, supplier_index in zip(book_indices, supplier_indices):
            features = build_pair_features(
                books[int(book_index)],
                suppliers[int(supplier_index)],
            )
            feature_rows.append([float(features[name]) for name in FEATURE_NAMES])
        probabilities = model.predict_proba(np.asarray(feature_rows, dtype=np.float64))[:, 1]
        scores[book_indices, supplier_indices] = probabilities

    assignments, ambiguous = assign_score_matrix(
        book_ids,
        supplier_ids,
        scores,
        reject_threshold=reject_threshold,
    )
    best_by_book = {}
    for row, book in enumerate(books):
        best_column = int(np.argmax(scores[row]))
        best_by_book[book["id"]] = (
            supplier_ids[best_column],
            float(scores[row, best_column]),
        )
    return assignments, ambiguous, best_by_book


def _explain_pair_fast(
    book_inv_norm: str,
    supplier_inv_norm: str,
    book_amt: float,
    supplier_amt: float,
    book_date: date,
    supplier_date: date,
    weights: np.ndarray,
    prefix: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    if book_inv_norm and supplier_inv_norm:
        if book_inv_norm == supplier_inv_norm:
            inv_sim = 1.0
            inv_exact = 1
        else:
            inv_sim = fuzz.ratio(book_inv_norm, supplier_inv_norm) / 100.0
            inv_exact = 0
    else:
        inv_sim = 0.0
        inv_exact = 0

    amt_gap = abs(book_amt - supplier_amt)
    ref_amt = max(abs(book_amt), abs(supplier_amt))
    amt_frac = amt_gap / ref_amt if ref_amt > 0 else 0.0
    date_gap = abs((book_date - supplier_date).days)
    same_per = 1 if (book_date.year, book_date.month) == (supplier_date.year, supplier_date.month) else 0

    feat_values = (
        inv_sim,
        float(inv_exact),
        amt_frac,
        amt_gap,
        float(date_gap),
        1.0,
        0.0,
        0.0,
        float(same_per),
    )
    contribution_rows = [
        {
            "feature": name,
            "value": float(val),
            "contribution": round(float(weights[idx]) * float(val), 6),
        }
        for idx, (name, val) in enumerate(zip(FEATURE_NAMES, feat_values))
        if val != 0.0
    ]
    contribution_rows.sort(key=lambda row: abs(row["contribution"]), reverse=True)
    contribution_rows = contribution_rows[:3]

    signals = {
        "invoiceSimilarity": round(inv_sim, 4),
        "invoiceExact": bool(inv_exact),
        "amountGap": round(amt_gap, 2),
        "amountGapFraction": round(amt_frac, 4),
        "dateGapDays": int(date_gap),
        "vendorMatch": "EXACT",
        "samePeriod": bool(same_per),
        "contradictionTriggered": False,
        "contradictionReason": None,
    }

    parts: list[str] = []
    if prefix:
        parts.append(prefix)
    parts.append("Exact normalized invoice match" if inv_exact else f"Invoice similarity {round(inv_sim * 100)}%")
    parts.append("exact vendor")
    parts.append("exact amount" if amt_gap == 0 else f"amount gap {amt_gap:.2f}")
    parts.append("same date" if date_gap == 0 else f"date offset {date_gap}d")
    reasons = "; ".join(parts)[:400]

    return contribution_rows, signals, reasons


def _score_vendor_block_fast(
    books: list[dict[str, Any]],
    suppliers: list[dict[str, Any]],
    model: Any,
    reject_threshold: float,
):
    """Vectorized sparse scoring + bipartite matching for large same-vendor blocks (LogReg & HistGradientBoosting)."""
    book_ids = [book["id"] for book in books]
    supplier_ids = [supplier["id"] for supplier in suppliers]
    nb, ns = len(books), len(suppliers)

    b_inv = [normalize_identifier(str(b["invoice"])) for b in books]
    s_inv = [normalize_identifier(str(s["invoice"])) for s in suppliers]
    b_amt = np.array([float(b["amount"]) for b in books], dtype=np.float64)
    s_amt = np.array([float(s["amount"]) for s in suppliers], dtype=np.float64)
    b_dates = [date.fromisoformat(str(b["date"])) for b in books]
    s_dates = [date.fromisoformat(str(s["date"])) for s in suppliers]
    b_ord = np.array([d.toordinal() for d in b_dates], dtype=np.int32)
    s_ord = np.array([d.toordinal() for d in s_dates], dtype=np.int32)
    b_ym = np.array([d.year * 12 + d.month for d in b_dates], dtype=np.int32)
    s_ym = np.array([d.year * 12 + d.month for d in s_dates], dtype=np.int32)

    is_linear = hasattr(model, "coef_") and hasattr(model, "intercept_")
    if is_linear:
        coef = np.asarray(model.coef_[0], dtype=np.float64)
        intercept = float(model.intercept_[0])
        can_prune = coef[3] < 0 and coef[4] < 0 and coef[2] <= 0
    else:
        coef = None
        intercept = 0.0
        can_prune = False

    if is_linear and can_prune:
        pos_max = (
            intercept
            + max(0.0, float(coef[0]))
            + max(0.0, float(coef[1]))
            + max(0.0, float(coef[5]))
            + max(0.0, float(coef[8]))
        )
        target_logit = float(np.log(max(1e-6, reject_threshold) / max(1e-6, 1.0 - reject_threshold)))
        limit = pos_max - target_logit + 0.5
        c3 = abs(float(coef[3]))
        c4 = abs(float(coef[4]))

        cand_r = []
        cand_c = []
        for start in range(0, nb, 500):
            end = min(start + 500, nb)
            ag = np.abs(b_amt[start:end, None] - s_amt[None, :])
            dg = np.abs(b_ord[start:end, None] - s_ord[None, :])
            r_idx, c_idx = np.nonzero((ag * c3 + dg * c4) <= limit)
            cand_r.append(r_idx + start)
            cand_c.append(c_idx)
        rows_e = np.concatenate(cand_r) if cand_r else np.empty(0, dtype=np.int32)
        cols_e = np.concatenate(cand_c) if cand_c else np.empty(0, dtype=np.int32)
    elif not is_linear and (nb * ns > 10_000):
        # Fast candidate pre-filter for tree ensembles on large blocks:
        # keep all exact-invoice matches, all close amount/date candidates, plus top-5 closest per book.
        s_inv_map: dict[str, list[int]] = defaultdict(list)
        for col, inv in enumerate(s_inv):
            if inv:
                s_inv_map[inv].append(col)

        cand_r = []
        cand_c = []
        for start in range(0, nb, 500):
            end = min(start + 500, nb)
            ag = np.abs(b_amt[start:end, None] - s_amt[None, :])
            dg = np.abs(b_ord[start:end, None] - s_ord[None, :])
            mask = ((ag <= 100.0) & (dg <= 45)) | (ag <= 1.0)
            for local_r in range(end - start):
                inv = b_inv[start + local_r]
                for col in s_inv_map.get(inv, ()):
                    mask[local_r, col] = True
                if int(mask[local_r].sum()) < 3 and ns > 0:
                    dist = ag[local_r] + dg[local_r] * 10.0
                    top_k = min(5, ns)
                    best_cols = np.argpartition(dist, top_k - 1)[:top_k]
                    mask[local_r, best_cols] = True
            r_idx, c_idx = np.nonzero(mask)
            cand_r.append(r_idx + start)
            cand_c.append(c_idx)
        rows_e = np.concatenate(cand_r) if cand_r else np.empty(0, dtype=np.int32)
        cols_e = np.concatenate(cand_c) if cand_c else np.empty(0, dtype=np.int32)
    else:
        rr, cc = np.meshgrid(np.arange(nb, dtype=np.int32), np.arange(ns, dtype=np.int32), indexing="ij")
        rows_e = rr.ravel()
        cols_e = cc.ravel()

    # Ensure every book has at least its closest candidate
    has_cand = np.zeros(nb, dtype=bool)
    if len(rows_e) > 0:
        has_cand[rows_e] = True
    missing_rows = np.flatnonzero(~has_cand)
    if len(missing_rows) > 0:
        c3_w = max(1e-6, abs(float(coef[3]))) if coef is not None else 1.0
        c4_w = max(1e-6, abs(float(coef[4]))) if coef is not None else 10.0
        extra_r = []
        extra_c = []
        for r in missing_rows:
            best_c = int(np.argmin(np.abs(s_amt - b_amt[r]) * c3_w + np.abs(s_ord - b_ord[r]) * c4_w))
            extra_r.append(r)
            extra_c.append(best_c)
        rows_e = np.concatenate([rows_e, np.array(extra_r, dtype=np.int32)])
        cols_e = np.concatenate([cols_e, np.array(extra_c, dtype=np.int32)])

    if len(rows_e) == nb * ns and nb * ns <= 10_000:
        sim_mat = process.cdist(b_inv, s_inv, scorer=fuzz.ratio, dtype=np.float64) / 100.0
        inv_sim_e = sim_mat[rows_e, cols_e]
        inv_ex_e = np.array(
            [1.0 if (b_inv[r] and b_inv[r] == s_inv[c]) else 0.0 for r, c in zip(rows_e, cols_e)],
            dtype=np.float64,
        )
    else:
        inv_sim_e = np.array(
            [fuzz.ratio(b_inv[r], s_inv[c]) / 100.0 if (b_inv[r] and s_inv[c]) else 0.0 for r, c in zip(rows_e, cols_e)],
            dtype=np.float64,
        )
        inv_ex_e = np.array(
            [1.0 if (b_inv[r] and b_inv[r] == s_inv[c]) else 0.0 for r, c in zip(rows_e, cols_e)],
            dtype=np.float64,
        )

    ba = b_amt[rows_e]
    sa = s_amt[cols_e]
    amt_gap_e = np.abs(ba - sa)
    ref_e = np.maximum(np.abs(ba), np.abs(sa))
    amt_frac_e = np.divide(amt_gap_e, ref_e, out=np.zeros_like(amt_gap_e), where=ref_e > 0)
    date_gap_e = np.abs(b_ord[rows_e] - s_ord[cols_e]).astype(np.float64)
    same_per_e = (b_ym[rows_e] == s_ym[cols_e]).astype(np.float64)

    if is_linear:
        logits_e = (
            intercept
            + coef[5]
            + coef[0] * inv_sim_e
            + coef[1] * inv_ex_e
            + coef[2] * amt_frac_e
            + coef[3] * amt_gap_e
            + coef[4] * date_gap_e
            + coef[8] * same_per_e
        )
        probs_e = expit(logits_e)
    else:
        ones = np.ones(len(rows_e), dtype=np.float64)
        zeros = np.zeros(len(rows_e), dtype=np.float64)
        x_mat = np.column_stack(
            (
                inv_sim_e,
                inv_ex_e,
                amt_frac_e,
                amt_gap_e,
                date_gap_e,
                ones,
                zeros,
                zeros,
                same_per_e,
            )
        )
        probs_e = model.predict_proba(x_mat)[:, 1]

    row_candidates: list[list[tuple[int, float]]] = [[] for _ in range(nb)]
    for r, c, p in zip(rows_e, cols_e, probs_e):
        row_candidates[int(r)].append((int(c), float(p)))

    ambiguous: dict[str, tuple[float, list[str]]] = {}
    best_by_book: dict[str, tuple[str, float]] = {}
    for row, book_id in enumerate(book_ids):
        cands = row_candidates[row]
        best_col, best_score = max(cands, key=lambda item: item[1])
        best_by_book[book_id] = (supplier_ids[best_col], best_score)
        if best_score > reject_threshold:
            tied = sorted(
                supplier_ids[c]
                for c, p in cands
                if p > reject_threshold and abs(p - best_score) <= 1e-12
            )
            if len(tied) > 1:
                ambiguous[book_id] = (best_score, tied)

    keep = probs_e > reject_threshold
    if ambiguous:
        keep &= np.array([book_ids[int(r)] not in ambiguous for r in rows_e], dtype=bool)
    re_k = rows_e[keep]
    ce_k = cols_e[keep]
    pe_k = probs_e[keep]

    vals_e = 2.0 - (pe_k - reject_threshold)
    dummy_rows = np.arange(nb, dtype=np.int32)
    dummy_cols = np.arange(ns, ns + nb, dtype=np.int32)
    all_r = np.concatenate([re_k, dummy_rows])
    all_c = np.concatenate([ce_k, dummy_cols])
    all_v = np.concatenate([vals_e, np.full(nb, 2.0, dtype=np.float64)])
    cost_matrix = csr_matrix((all_v, (all_r, all_c)), shape=(nb, ns + nb))
    r_ind, c_ind = min_weight_full_bipartite_matching(cost_matrix)

    assignments: dict[str, tuple[str, float]] = {}
    prob_lookup = {(int(r), int(c)): float(p) for r, c, p in zip(re_k, ce_k, pe_k)}
    for row, col in zip(r_ind, c_ind):
        if col < ns:
            score = prob_lookup.get((int(row), int(col)))
            if score is not None and score > reject_threshold:
                assignments[book_ids[int(row)]] = (supplier_ids[int(col)], score)

    preparsed = {
        "b_inv": b_inv,
        "s_inv": s_inv,
        "b_amt": b_amt,
        "s_amt": s_amt,
        "b_dates": b_dates,
        "s_dates": s_dates,
        "b_idx": {bid: i for i, bid in enumerate(book_ids)},
        "s_idx": {sid: i for i, sid in enumerate(supplier_ids)},
    }
    return assignments, ambiguous, best_by_book, preparsed


def _score_block(
    block_id: str,
    books: list[dict[str, Any]],
    suppliers: list[dict[str, Any]],
    model: Any,
    model_version: str,
    accept_threshold: float,
    reject_threshold: float,
    feature_weights: np.ndarray,
) -> list[dict[str, Any]]:
    books_by_vendor: dict[str, list[dict[str, Any]]] = defaultdict(list)
    suppliers_by_vendor: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for book in books:
        books_by_vendor[normalize_identifier(str(book["vendor"]))].append(book)
    for supplier in suppliers:
        suppliers_by_vendor[normalize_identifier(str(supplier["vendor"]))].append(supplier)
    suppliers_by_id = {supplier["id"]: supplier for supplier in suppliers}
    results: list[dict[str, Any]] = []

    allow_near_vendor = len(books) * len(suppliers) <= 100

    for vendor_key, block_books in books_by_vendor.items():
        block_suppliers = suppliers_by_vendor.get(vendor_key, [])
        using_near_vendor = False
        if not block_suppliers and allow_near_vendor:
            near_suppliers = [
                s
                for s_vendor, s_list in suppliers_by_vendor.items()
                if s_vendor and vendor_key and Levenshtein.distance(vendor_key, s_vendor) == 1
                for s in s_list
            ]
            if near_suppliers:
                block_suppliers = near_suppliers
                using_near_vendor = True

        if not block_suppliers:
            for book in block_books:
                results.append(
                    {
                        "blockId": block_id,
                        "booksId": book["id"],
                        "supplierId": None,
                        "score": 0.0,
                        "zone": "REJECT",
                        "contributions": [],
                        "featureSignals": {
                            "invoiceSimilarity": 0.0,
                            "invoiceExact": False,
                            "amountGap": None,
                            "amountGapFraction": None,
                            "dateGapDays": None,
                            "vendorMatch": "NONE",
                            "samePeriod": False,
                            "contradictionTriggered": False,
                            "contradictionReason": None,
                        },
                        "reasons": "No same-vendor supplier candidate",
                        "modelVersion": model_version,
                    }
                )
            continue

        pair_count = len(block_books) * len(block_suppliers)
        preparsed = None
        if not using_near_vendor and pair_count > FAST_BLOCK_PAIR_THRESHOLD:
            assignments, ambiguous, best_by_book, preparsed = _score_vendor_block_fast(
                block_books,
                block_suppliers,
                model,
                reject_threshold=reject_threshold,
            )
        else:
            assignments, ambiguous, best_by_book = _score_vendor_block_exact(
                block_books,
                block_suppliers,
                model,
                reject_threshold=reject_threshold,
            )

        for book in block_books:
            book_id = book["id"]
            assigned = assignments.get(book_id)
            if assigned is not None:
                supplier_id, score = assigned
                zone = classify_score(
                    score,
                    accept_threshold=accept_threshold,
                    reject_threshold=reject_threshold,
                ).upper()
                prefix = None
            else:
                supplier_id, score = best_by_book[book_id]
                zone = "REVIEW" if score > reject_threshold else "REJECT"
                if book_id in ambiguous:
                    tied_ids = ambiguous[book_id][1]
                    prefix = f"ambiguous equal-score candidates ({len(tied_ids)})"
                elif zone == "REVIEW":
                    prefix = "unmatched after one-to-one assignment"
                else:
                    prefix = "best candidate below reject threshold"

            if preparsed is not None:
                bi = preparsed["b_idx"][book_id]
                si = preparsed["s_idx"][supplier_id]
                contributions, signals, reasons = _explain_pair_fast(
                    preparsed["b_inv"][bi],
                    preparsed["s_inv"][si],
                    float(preparsed["b_amt"][bi]),
                    float(preparsed["s_amt"][si]),
                    preparsed["b_dates"][bi],
                    preparsed["s_dates"][si],
                    feature_weights,
                    prefix=prefix,
                )
            else:
                supplier = suppliers_by_id[supplier_id]
                c_objs, s_obj, reasons = _explain_pair(book, supplier, feature_weights, prefix=prefix)
                contributions = [c.model_dump() for c in c_objs]
                signals = s_obj.model_dump(by_alias=True)

            # Contradiction Guardrail: downgrade high-score ACCEPT when supplier/date signals contradict
            if assigned is not None and zone == "ACCEPT":
                triggered, contradiction_msg = _evaluate_contradiction(signals)
                if triggered:
                    zone = "REVIEW"
                    signals["contradictionTriggered"] = True
                    signals["contradictionReason"] = contradiction_msg
                    reasons = f"{CONTRADICTION_WARNING}; {reasons}"[:400]

            results.append(
                {
                    "blockId": block_id,
                    "booksId": book_id,
                    "supplierId": supplier_id if assigned is not None else None,
                    "score": round(float(score), 4),
                    "zone": zone,
                    "contributions": contributions,
                    "featureSignals": signals,
                    "reasons": reasons,
                    "modelVersion": model_version,
                }
            )
    return results


def _enrich_validation_metrics(metadata: dict[str, Any]) -> dict[str, Any]:
    comparison = metadata.get("comparison", {})
    logreg = dict(comparison.get("logistic_regression", {}))
    provisional = dict(
        comparison.get("model_provisional_zones")
        or comparison.get("model_decision_zones")
        or {}
    )
    rules = dict(comparison.get("rules", {}))
    hgb_raw = metadata.get("optional_gradient_boosting")
    hgb = dict(hgb_raw) if isinstance(hgb_raw, dict) else None

    if logreg:
        logreg.setdefault("f1", _compute_f1(logreg.get("precision"), logreg.get("recall")))
        logreg.setdefault(
            "false_accept_rate",
            _compute_false_accept_rate(
                logreg.get("false_positives"),
                logreg.get("true_positives"),
                logreg.get("precision"),
            ),
        )
    if rules:
        rules.setdefault("f1", _compute_f1(rules.get("precision"), rules.get("recall")))
        rules.setdefault(
            "false_accept_rate",
            _compute_false_accept_rate(
                rules.get("false_positives"),
                rules.get("true_positives"),
                rules.get("precision"),
            ),
        )
    if provisional:
        provisional.setdefault(
            "false_accept_rate",
            _compute_false_accept_rate(None, None, provisional.get("auto_accept_precision")),
        )
    if hgb and isinstance(hgb.get("metrics"), dict):
        hm = dict(hgb["metrics"])
        hm.setdefault("f1", _compute_f1(hm.get("precision"), hm.get("recall")))
        hm.setdefault(
            "false_accept_rate",
            _compute_false_accept_rate(
                hm.get("false_positives"),
                hm.get("true_positives"),
                hm.get("precision"),
            ),
        )
        hgb["metrics"] = hm

    return {
        "rules": rules,
        "logistic_regression": logreg,
        "model_provisional_zones": provisional,
        "optional_gradient_boosting": hgb,
        "decision_policy": metadata.get("decision_policy", {}),
        "pair_counts": metadata.get("pair_counts", {}),
    }


def _enrich_test_metrics(raw_test: dict[str, Any] | None) -> dict[str, Any] | None:
    if not raw_test:
        return None
    by_method: dict[str, dict[str, Any]] = {}
    for entry in raw_test.get("metrics", []):
        item = dict(entry)
        item["f1"] = _compute_f1(item.get("precision"), item.get("recall"))
        item["false_accept_rate"] = _compute_false_accept_rate(
            item.get("false_positives"),
            item.get("true_positives"),
            item.get("precision"),
        )
        by_method[item.get("method", "unknown")] = item

    return {
        "split": raw_test.get("split", "test"),
        "synthetic_data": raw_test.get("synthetic_data", True),
        "books_count": raw_test.get("books_count"),
        "supplier_count": raw_test.get("supplier_count"),
        "truth_match_count": raw_test.get("truth_match_count"),
        "same_vendor_candidate_pair_count": raw_test.get("same_vendor_candidate_pair_count"),
        "accept_threshold": raw_test.get("accept_threshold", ACCEPT_THRESHOLD),
        "reject_threshold": raw_test.get("reject_threshold", REJECT_THRESHOLD),
        "methods": by_method,
        "timings_seconds": raw_test.get("timings_seconds", {}),
        "hardware": raw_test.get("hardware", {}),
    }


def _safe_decimal(val: Any, default: Decimal = Decimal("0.00")) -> Decimal:
    if val is None:
        return default
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return default


def _analyze_case_or_pair(req: AiAnalyzeRequest) -> AiAnalyzeResponse:
    books = req.books_record
    supplier = req.supplier_record
    contradiction_detected = False

    if books and supplier:
        b_vendor = str(books.get("vendor", req.vendor or "Unknown Vendor"))
        s_vendor = str(supplier.get("vendor", b_vendor))
        b_inv = str(books.get("invoice", req.invoice or "N/A"))
        s_inv = str(supplier.get("invoice", "N/A"))
        b_date = str(books.get("date", ""))
        s_date = str(supplier.get("date", ""))
        b_amt = _safe_decimal(books.get("amount"))
        s_amt = _safe_decimal(supplier.get("amount"))
        tolerance = _safe_decimal(req.tolerance, Decimal("1.00"))
        amt_diff = abs(b_amt - s_amt)

        features = None
        try:
            features = build_pair_features(books, supplier)
        except Exception:
            features = None

        b_inv_norm = normalize_identifier(b_inv)
        s_inv_norm = normalize_identifier(s_inv)
        inv_dist = Levenshtein.distance(b_inv_norm, s_inv_norm) if b_inv_norm and s_inv_norm else 99
        b_vend_norm = normalize_identifier(b_vendor)
        s_vend_norm = normalize_identifier(s_vendor)
        vend_diff = b_vend_norm != s_vend_norm
        date_gap = int(features["date_gap_days"]) if features else 0
        inv_sim = float(features["invoice_similarity"]) if features else (1.0 if inv_dist == 0 else 0.0)

        sig_dict = req.signals or {}
        fs = sig_dict.get("featureSignals") if isinstance(sig_dict.get("featureSignals"), dict) else sig_dict
        if fs.get("contradictionTriggered") or (req.reasons and "contradiction" in req.reasons.lower()):
            contradiction_detected = True
        elif req.score is not None and float(req.score) >= ACCEPT_THRESHOLD and (
            vend_diff or inv_sim < CONTRADICTION_MIN_INVOICE_SIM or date_gap > CONTRADICTION_MAX_DATE_GAP_DAYS
        ):
            contradiction_detected = True

        score_txt = f"{req.score * 100:.1f}%" if req.score is not None else "N/A"

        if contradiction_detected:
            diagnosis = (
                f"Contradiction Guardrail triggered on {b_vendor} invoice {b_inv} (ML score {score_txt}). "
                f"Books show {b_vendor} / {b_inv} ({b_date}, {b_amt:.2f}) while supplier shows {s_vendor} / {s_inv} ({s_date}, {s_amt:.2f}) — "
                f"a {date_gap}-day date offset and {amt_diff:.2f} amount variance require human verification."
            )
            recommended_action = "HOLD_FOR_VERIFICATION: Verify vendor entity & invoice copy before accepting or rejecting to exception worklist."
            suggested_note = (
                f"Reviewed contradiction flag on {b_inv} vs {s_inv} (score {score_txt}, date gap {date_gap}d, "
                f"amount diff {amt_diff:.2f}). Verified supporting voucher before final disposition."
            )
        elif str(req.zone or "").upper() == "ACCEPT":
            reason_note = f" ({req.reasons})" if req.reasons else ""
            diagnosis = (
                f"Auto-accepted match on {b_vendor} invoice {b_inv} (ML score {score_txt}){reason_note}. "
                f"Books ({b_amt:.2f}) and Supplier ({s_amt:.2f}) align across invoice identifier, vendor, and billing period."
            )
            recommended_action = "APPROVE_MATCH: Confirm GST/tax posting alignment and keep pair in Accepted state."
            suggested_note = (
                f"Verified ML-accepted match for {b_inv} ({b_vendor}, score {score_txt}){reason_note}."
            )
        elif inv_dist == 1 and amt_diff <= tolerance:
            diagnosis = (
                f"Likely 1-character invoice identifier typo between Books ({b_inv}) and Supplier ({s_inv}) for {b_vendor}. "
                f"Amounts align within tolerance (Books {b_amt:.2f} vs Supplier {s_amt:.2f}, gap {amt_diff:.2f}; date gap {date_gap}d)."
            )
            recommended_action = "ACCEPT_PAIR: Confirm typo correction in voucher log and accept match."
            suggested_note = (
                f"Confirmed 1-char invoice typo ({b_inv} vs {s_inv}) for {b_vendor}; "
                f"amount variance {amt_diff:.2f} is within tolerance {tolerance:.2f}. Accepted match."
            )
        elif amt_diff > tolerance:
            diagnosis = (
                f"Material amount variance of {amt_diff:.2f} detected on {b_vendor} invoice {b_inv} "
                f"(Books {b_amt:.2f} vs Supplier {s_amt:.2f}, exceeding tolerance {tolerance:.2f}). "
                f"Invoice similarity is {round(inv_sim * 100)}% with a {date_gap}-day date offset."
            )
            recommended_action = "REJECT_TO_CASE: Reject pair into AMOUNT_GAP exception worklist and request vendor credit/debit memo."
            suggested_note = (
                f"Rejected pair for {b_inv} due to {amt_diff:.2f} amount gap "
                f"(Books {b_amt:.2f} vs Supplier {s_amt:.2f} > tolerance {tolerance:.2f}). Escalated for supplier reconciliation."
            )
        elif vend_diff:
            diagnosis = (
                f"Vendor code discrepancy for invoice {b_inv} (Books {b_vendor} vs Supplier {s_vendor}) "
                f"with matching amount {b_amt:.2f} and {date_gap}-day date delta."
            )
            recommended_action = "VERIFY_VENDOR_MASTER: Confirm vendor alias mapping before approving pair."
            suggested_note = (
                f"Verified vendor alias ({b_vendor} -> {s_vendor}) on invoice {b_inv} ({b_amt:.2f})."
            )
        else:
            diagnosis = (
                f"Pair {b_inv} ({b_vendor}) exhibits {round(inv_sim * 100)}% invoice similarity, "
                f"amount gap {amt_diff:.2f}, and {date_gap}-day date offset (ML score {score_txt})."
            )
            recommended_action = "REVIEW_EVIDENCE: Inspect line-item PDF and accept if dates/amounts reconcile."
            suggested_note = (
                f"Inspected {b_inv} vs {s_inv} ({b_vendor}): amount gap {amt_diff:.2f}, date offset {date_gap}d."
            )

        if str(req.zone or "").upper() == "ACCEPT" and not contradiction_detected:
            vendor_email_draft = (
                f"Subject: Reconciliation Confirmation — {b_vendor} Invoice {b_inv} ({b_date})\n\n"
                f"Hello {b_vendor} Accounts Receivable Team,\n\n"
                f"We have verified and auto-matched invoice {b_inv} in our period reconciliation:\n"
                f"  - Our Books: Invoice {b_inv}, Date {b_date}, Amount {b_amt:.2f}\n"
                f"  - Your Statement: Invoice {s_inv}, Date {s_date}, Amount {s_amt:.2f}\n"
                f"  - Variance Note: {amt_diff:.2f} ({req.reasons or 'within tax/posting alignment'})\n\n"
                f"No further action is required—please keep this confirmation for your tax/ledger records.\n\n"
                f"Thank you,\nDeltrix Finance Operations"
            )
        else:
            vendor_email_draft = (
                f"Subject: Reconciliation Inquiry — {b_vendor} Invoice {b_inv} ({b_date})\n\n"
                f"Hello {b_vendor} Accounts Receivable Team,\n\n"
                f"During our period reconciliation, we flagged a discrepancy on invoice {b_inv}:\n"
                f"  - Our Books: Invoice {b_inv}, Date {b_date}, Amount {b_amt:.2f}\n"
                f"  - Your Statement: Invoice {s_inv}, Date {s_date}, Amount {s_amt:.2f}\n"
                f"  - Net Variance: {amt_diff:.2f} | Date Offset: {date_gap} days\n\n"
                f"Could you please share the itemized invoice copy or confirm if a credit/adjustment note applies?\n\n"
                f"Thank you,\nDeltrix Finance Operations"
            )
        return AiAnalyzeResponse(
            diagnosis=diagnosis,
            recommended_action=recommended_action,
            suggested_note=suggested_note,
            vendor_email_draft=vendor_email_draft,
            contradiction_detected=contradiction_detected,
        )

    # Exception Case or single-sided record analysis
    rec = req.record or books or supplier or {}
    vendor = str(req.vendor or rec.get("vendor") or "Vendor")
    invoice = str(req.invoice or rec.get("invoice") or "N/A")
    inv_date = str(rec.get("date") or "current period")
    val_amt = _safe_decimal(req.value_amount if req.value_amount is not None else rec.get("amount"))
    cause = str(req.cause or "UNKNOWN").upper()
    age_days = int(req.age_days or 0)
    due_str = str(req.due_date or "unscheduled")

    if cause == "MISSING_IN_SUPPLIER_DATA":
        diagnosis = (
            f"Books record {invoice} for {vendor} ({val_amt:.2f}, dated {inv_date}) has no matching entry "
            f"in the supplier feed after {age_days} days open (SLA due {due_str})."
        )
        recommended_action = "REQUEST_STATEMENT_CONFIRMATION: Contact supplier for missing statement entry or verify timing cut-off."
        suggested_note = (
            f"Contacted {vendor} regarding missing supplier entry for {invoice} ({val_amt:.2f}, {inv_date}); monitoring carry-over."
        )
    elif cause == "MISSING_IN_BOOKS":
        diagnosis = (
            f"Supplier reported invoice {invoice} from {vendor} ({val_amt:.2f}, dated {inv_date}), "
            f"but no corresponding purchase entry exists in our books."
        )
        recommended_action = "CHECK_GRN_AND_ACCRUAL: Verify goods receipt note and post missing bill if validated."
        suggested_note = (
            f"Checked receiving logs for {vendor} invoice {invoice} ({val_amt:.2f}, {inv_date}); awaiting AP posting confirmation."
        )
    elif cause == "AMOUNT_GAP":
        diagnosis = (
            f"Invoice {invoice} ({vendor}, {inv_date}) exhibits a material amount discrepancy totaling {val_amt:.2f} value at risk "
            f"and has been open {age_days} days (due {due_str})."
        )
        recommended_action = "RECONCILE_INVOICE_LINE_ITEMS: Compare tax/freight lines against PO and request credit memo if overbilled."
        suggested_note = (
            f"Compared PO and voucher for {invoice} ({val_amt:.2f}); requested revised statement from {vendor}."
        )
    else:
        diagnosis = (
            f"Exception case on {vendor} invoice {invoice} ({val_amt:.2f}) classified as {cause}; "
            f"open for {age_days} days with SLA due {due_str}."
        )
        recommended_action = "INVESTIGATE_AND_DOCUMENT: Assign owner, verify source voucher, and record audit note."
        suggested_note = (
            f"Reviewed {cause} exception for {vendor} / {invoice} ({val_amt:.2f}); following up with vendor contact."
        )

    vendor_email_draft = (
        f"Subject: Action Required — Unreconciled Invoice {invoice} ({vendor}, {val_amt:.2f})\n\n"
        f"Hello {vendor} Billing Team,\n\n"
        f"Our reconciliation exception tracker shows an unresolved {cause.replace('_', ' ').lower()} item:\n"
        f"  - Vendor: {vendor}\n"
        f"  - Invoice: {invoice}\n"
        f"  - Posting Date: {inv_date}\n"
        f"  - Amount at Risk: {val_amt:.2f}\n"
        f"  - Target Resolution Date: {due_str}\n\n"
        f"Please provide a copy of invoice {invoice} or confirm its billing status so we can close this item.\n\n"
        f"Best regards,\nDeltrix Reconciliation Team"
    )

    return AiAnalyzeResponse(
        diagnosis=diagnosis,
        recommended_action=recommended_action,
        suggested_note=suggested_note,
        vendor_email_draft=vendor_email_draft,
        contradiction_detected=False,
    )


def _evaluate_contradiction_v3(pair_feats: dict[str, Any]) -> tuple[bool, str | None]:
    """V3 contradiction guardrail that allows vendor aliases, OCR/transpositions, and day/month swaps."""
    reasons: list[str] = []
    if (
        not pair_feats["vendor_exact"]
        and not pair_feats["vendor_alias_like"]
        and float(pair_feats["vendor_token_set_ratio"]) < 0.70
    ):
        reasons.append("vendor mismatch (not an alias)")
    if (
        float(pair_feats["inv_damerau_sim"]) < 0.55
        and not pair_feats["inv_ocr_norm_exact"]
        and not pair_feats["inv_digits_exact"]
        and not pair_feats["inv_suffix_match"]
    ):
        reasons.append(f"low invoice similarity ({round(float(pair_feats['inv_damerau_sim']) * 100)}%)")
    if int(pair_feats["date_gap_days"]) > 35 and not pair_feats["date_day_month_swap"]:
        reasons.append(f"excessive date gap ({int(pair_feats['date_gap_days'])}d)")
    if float(pair_feats["amount_gap_fraction"]) > 0.35 and not pair_feats["tax_variant_indicator"]:
        pct_gap = round(float(pair_feats["amount_gap_fraction"]) * 100)
        reasons.append(f"material non-tax amount gap ({pct_gap}%)")
    if not pair_feats["credit_note_sign_match"]:
        reasons.append("credit-note sign mismatch")

    if reasons:
        return True, f"{CONTRADICTION_WARNING} ({', '.join(reasons)})"
    return False, None


def _batch_explain_v3(
    model: Any,
    feature_names: list[str],
    accept_rows: list[tuple[int, np.ndarray, float]],
    perturb_rows_to_explain: list[tuple[int, np.ndarray, float]],
    bg_vec: np.ndarray,
    importance_vec: np.ndarray | None = None,
    top_k: int = 10,
) -> dict[int, list[dict[str, Any]]]:
    """Fast feature_importances*value for ACCEPT pairs; 38-feature perturbation for REVIEW/REJECT pairs."""
    if not accept_rows and not perturb_rows_to_explain:
        return {}

    out: dict[int, list[dict[str, Any]]] = {}

    if accept_rows:
        if hasattr(model, "coef_"):
            fast_weights = np.asarray(model.coef_[0], dtype=np.float64)
        elif importance_vec is not None and len(importance_vec) == len(feature_names) and float(np.sum(np.abs(importance_vec))) > 0:
            fast_weights = np.asarray(importance_vec, dtype=np.float64)
        else:
            fast_weights = np.full(len(feature_names), 1.0 / max(1, len(feature_names)), dtype=np.float64)
        for bi, x_vec, _ in accept_rows:
            contribs = [
                {
                    "feature": name,
                    "value": round(float(x_vec[j]), 6),
                    "contribution": round(float(fast_weights[j] * x_vec[j]), 6),
                }
                for j, name in enumerate(feature_names)
            ]
            contribs.sort(key=lambda r: abs(r["contribution"]), reverse=True)
            out[bi] = contribs[:top_k]

    if not perturb_rows_to_explain:
        return out

    if hasattr(model, "coef_"):
        weights = np.asarray(model.coef_[0], dtype=np.float64)
        for bi, x_vec, _ in perturb_rows_to_explain:
            contribs = [
                {
                    "feature": name,
                    "value": round(float(x_vec[j]), 6),
                    "contribution": round(float(weights[j] * x_vec[j]), 6),
                }
                for j, name in enumerate(feature_names)
            ]
            contribs.sort(key=lambda r: abs(r["contribution"]), reverse=True)
            out[bi] = contribs[:top_k]
        return out

    # Batched baseline substitution for REVIEW & REJECT pairs only
    perturbed_rows: list[np.ndarray] = []
    index_map: list[tuple[int, int, float, float]] = []
    for bi, x_vec, orig_score in perturb_rows_to_explain:
        for j in range(len(feature_names)):
            if abs(float(x_vec[j]) - float(bg_vec[j])) > 1e-12:
                mod = x_vec.copy()
                mod[j] = bg_vec[j]
                perturbed_rows.append(mod)
                index_map.append((bi, j, float(x_vec[j]), orig_score))

    delta_by_book: dict[int, dict[int, float]] = defaultdict(dict)
    if perturbed_rows:
        probs = model.predict_proba(np.asarray(perturbed_rows, dtype=np.float64))[:, 1]
        for (bi, j, _, orig_score), new_p in zip(index_map, probs):
            delta_by_book[bi][j] = float(orig_score) - float(new_p)

    for bi, x_vec, _ in perturb_rows_to_explain:
        deltas = delta_by_book.get(bi, {})
        contribs = [
            {
                "feature": name,
                "value": round(float(x_vec[j]), 6),
                "contribution": round(deltas.get(j, 0.0), 6),
            }
            for j, name in enumerate(feature_names)
        ]
        contribs.sort(key=lambda r: abs(r["contribution"]), reverse=True)
        out[bi] = contribs[:top_k]
    return out


def _format_v3_reasons(pf: dict[str, Any], prefix: str | None = None) -> str:
    parts: list[str] = []
    if prefix:
        parts.append(prefix)
    if pf["invoice_exact"]:
        parts.append("Exact normalized invoice match")
    elif pf.get("inv_ocr_norm_exact"):
        parts.append("Invoice OCR-normalized match")
    elif pf.get("inv_digits_exact"):
        parts.append("Invoice digits match")
    else:
        pct = round(float(pf["inv_damerau_sim"]) * 100)
        parts.append(f"Invoice similarity {pct}%")

    if pf["vendor_exact"]:
        parts.append("exact vendor")
    elif pf.get("vendor_alias_like"):
        parts.append("vendor alias match")
    elif pf["vendor_one_char_off"]:
        parts.append("vendor 1-char diff")
    else:
        parts.append("different vendor")

    amt_gap = Decimal(str(pf["amount_gap_rupees"]))
    if amt_gap == 0:
        parts.append("exact amount")
    elif pf.get("tax_variant_indicator"):
        parts.append(f"GST tax-variant gap {amt_gap:.2f}")
    else:
        parts.append(f"amount gap {amt_gap:.2f}")

    date_gap = int(pf["date_gap_days"])
    if date_gap == 0:
        parts.append("same date")
    elif pf.get("date_day_month_swap"):
        parts.append("day/month swap")
    else:
        parts.append(f"date offset {date_gap}d")
    return "; ".join(parts)[:400]


def _score_block_v3(
    block_id: str,
    books: list[dict[str, Any]],
    suppliers: list[dict[str, Any]],
    model: Any,
    model_version: str,
    feature_names: list[str],
    bg_vec: np.ndarray,
    accept_threshold: float,
    reject_threshold: float,
    importance_vec: np.ndarray | None = None,
) -> list[dict[str, Any]]:
    if not books:
        return []
    if not suppliers:
        return [
            {
                "blockId": block_id,
                "booksId": book["id"],
                "supplierId": None,
                "score": 0.0,
                "zone": "REJECT",
                "contributions": [],
                "featureSignals": {
                    "invoiceSimilarity": 0.0,
                    "invoiceExact": False,
                    "amountGap": None,
                    "amountGapFraction": None,
                    "dateGapDays": None,
                    "vendorMatch": "NONE",
                    "samePeriod": False,
                    "contradictionTriggered": False,
                    "contradictionReason": None,
                },
                "reasons": "No supplier candidates in block",
                "modelVersion": model_version,
            }
            for book in books
        ]

    cands, X_list, _ = build_block_features_v3(books, suppliers, return_pair_dicts=False)

    nb, ns = len(books), len(suppliers)
    book_ids = [b["id"] for b in books]
    supplier_ids = [s["id"] for s in suppliers]

    score_mat_lookup: dict[tuple[int, int], float] = {}
    pair_row_idx: dict[tuple[int, int], int] = {}
    best_cand_idx: dict[int, tuple[int, float]] = {}
    row_cands: dict[int, list[tuple[int, float]]] = defaultdict(list)

    X_arr: np.ndarray | None = None
    if X_list:
        X_arr = np.asarray(X_list, dtype=np.float64)
        probs = np.clip(model.predict_proba(X_arr)[:, 1], 0.0, 1.0)
        for idx, ((bi, si), p_val) in enumerate(zip(cands, probs)):
            p_f = float(p_val)
            score_mat_lookup[(bi, si)] = p_f
            pair_row_idx[(bi, si)] = idx
            row_cands[bi].append((si, p_f))

    ambiguous: dict[str, tuple[float, list[str]]] = {}
    for bi in range(nb):
        rc = row_cands.get(bi)
        if rc:
            best_si, best_p = max(rc, key=lambda item: item[1])
            best_cand_idx[bi] = (best_si, best_p)
            if best_p > reject_threshold:
                tied = sorted(supplier_ids[si] for si, sc in rc if sc > reject_threshold and abs(sc - best_p) <= 1e-12)
                if len(tied) > 1:
                    ambiguous[book_ids[bi]] = (best_p, tied)

    # Sparse bipartite assignment (O(|E|) memory instead of dense O(nb * ns))
    keep_r, keep_c, keep_v = [], [], []
    for (bi, si), sc in score_mat_lookup.items():
        if sc > reject_threshold and book_ids[bi] not in ambiguous:
            keep_r.append(bi)
            keep_c.append(si)
            keep_v.append(2.0 - (sc - reject_threshold))
    dummy_r = np.arange(nb, dtype=np.int32)
    dummy_c = np.arange(ns, ns + nb, dtype=np.int32)
    all_r = np.concatenate([np.asarray(keep_r, dtype=np.int32), dummy_r])
    all_c = np.concatenate([np.asarray(keep_c, dtype=np.int32), dummy_c])
    all_v = np.concatenate([np.asarray(keep_v, dtype=np.float64), np.full(nb, 2.0, dtype=np.float64)])
    cost_csr = csr_matrix((all_v, (all_r, all_c)), shape=(nb, ns + nb))
    r_ind, c_ind = min_weight_full_bipartite_matching(cost_csr)

    assignments: dict[str, tuple[str, float]] = {}
    for r_i, c_i in zip(r_ind, c_ind):
        if int(c_i) < ns:
            sc = score_mat_lookup.get((int(r_i), int(c_i)))
            if sc is not None and sc > reject_threshold:
                assignments[book_ids[int(r_i)]] = (supplier_ids[int(c_i)], sc)

    # Build pair feature dicts ONLY for selected pairs (<= nb dicts instead of 30k+ candidate dicts)
    selected_pf_cache: dict[tuple[int, int], dict[str, Any]] = {}

    def _get_pf(bi: int, si: int) -> dict[str, Any]:
        key = (bi, si)
        pf_val = selected_pf_cache.get(key)
        if pf_val is None:
            pf_val = build_pair_features_v3(books[bi], suppliers[si])
            selected_pf_cache[key] = pf_val
        return pf_val

    # Detect split and many-to-one payments among all non-ACCEPT books & their unaccepted suppliers
    accepted_book_ids: set[str] = set()
    accepted_sup_ids: set[str] = set()
    contradiction_cache: dict[int, tuple[bool, str | None]] = {}
    book_idx_by_id = {b["id"]: bi for bi, b in enumerate(books)}
    sup_idx_by_id = {s["id"]: si for si, s in enumerate(suppliers)}
    for bid, (sid, sc) in assignments.items():
        if sc >= accept_threshold:
            bi = book_idx_by_id[bid]
            si = sup_idx_by_id[sid]
            pf = _get_pf(bi, si)
            triggered, c_msg = _evaluate_contradiction_v3(pf)
            contradiction_cache[bi] = (triggered, c_msg)
            if not triggered:
                accepted_book_ids.add(bid)
                accepted_sup_ids.add(sid)

    non_accept_books = [b for b in books if b["id"] not in accepted_book_ids]
    non_accept_sups = [s for s in suppliers if s["id"] not in accepted_sup_ids]
    group_matches = detect_group_payments(non_accept_books, non_accept_sups)

    # Evaluate final zones FIRST so only REVIEW/REJECT run 38-feature perturbation,
    # while ACCEPT uses fast global feature_importances * value
    accept_explain_inputs: list[tuple[int, np.ndarray, float]] = []
    perturb_explain_inputs: list[tuple[int, np.ndarray, float]] = []
    chosen_pair: dict[int, tuple[int | None, float, str | None, str, str | None, dict[str, Any] | None, bool, str | None]] = {}

    for bi, book in enumerate(books):
        bid = book["id"]
        assigned = assignments.get(bid)
        if bid in group_matches and bid not in accepted_book_ids:
            gm = group_matches[bid]
            si = sup_idx_by_id.get(gm.best_candidate_supplier_id)
            sc = float(score_mat_lookup.get((bi, si), 0.0)) if si is not None else 0.0
            zone = "REVIEW"
            prefix = gm.reason
            if si is not None and (bi, si) in pair_row_idx and X_arr is not None:
                pf = _get_pf(bi, si)
                x_vec = X_arr[pair_row_idx[(bi, si)]]
                perturb_explain_inputs.append((bi, x_vec, sc))
            else:
                pf = None
            chosen_pair[bi] = (si, sc, None, zone, prefix, pf, False, None)
        elif assigned is not None:
            sid, sc = assigned
            si = sup_idx_by_id[sid]
            zone = classify_score(sc, accept_threshold=accept_threshold, reject_threshold=reject_threshold).upper()
            prefix = None
            pf = _get_pf(bi, si)
            triggered, c_msg = (False, None)
            if zone == "ACCEPT":
                triggered, c_msg = contradiction_cache.get(bi) or _evaluate_contradiction_v3(pf)
                if triggered:
                    zone = "REVIEW"
            x_vec = X_arr[pair_row_idx[(bi, si)]]
            if zone == "ACCEPT":
                accept_explain_inputs.append((bi, x_vec, sc))
            else:
                perturb_explain_inputs.append((bi, x_vec, sc))
            chosen_pair[bi] = (si, sc, sid, zone, prefix, pf, triggered, c_msg)
        elif bi in best_cand_idx:
            si, sc = best_cand_idx[bi]
            zone = "REVIEW" if sc > reject_threshold else "REJECT"
            if bid in ambiguous:
                prefix = f"ambiguous equal-score candidates ({len(ambiguous[bid][1])})"
            elif zone == "REVIEW":
                prefix = "unmatched after one-to-one assignment"
            else:
                prefix = "best candidate below reject threshold"
            pf = _get_pf(bi, si)
            x_vec = X_arr[pair_row_idx[(bi, si)]]
            perturb_explain_inputs.append((bi, x_vec, sc))
            chosen_pair[bi] = (si, sc, None, zone, prefix, pf, False, None)
        else:
            chosen_pair[bi] = (None, 0.0, None, "REJECT", "No matching candidate in block", None, False, None)

    contribs_by_book = _batch_explain_v3(
        model,
        feature_names,
        accept_explain_inputs,
        perturb_explain_inputs,
        bg_vec,
        importance_vec=importance_vec,
    )

    results: list[dict[str, Any]] = []
    for bi, book in enumerate(books):
        bid = book["id"]
        si, sc, out_sid, zone, prefix, pf, triggered, c_msg = chosen_pair[bi]
        if pf is None:
            results.append(
                {
                    "blockId": block_id,
                    "booksId": bid,
                    "supplierId": None,
                    "score": 0.0,
                    "zone": zone,
                    "contributions": [],
                    "featureSignals": {
                        "invoiceSimilarity": 0.0,
                        "invoiceExact": False,
                        "amountGap": None,
                        "amountGapFraction": None,
                        "dateGapDays": None,
                        "vendorMatch": "NONE",
                        "samePeriod": False,
                        "contradictionTriggered": False,
                        "contradictionReason": None,
                    },
                    "reasons": prefix or "No matching candidate in block",
                    "modelVersion": model_version,
                }
            )
            continue

        if pf["vendor_exact"]:
            vendor_match = "EXACT"
        elif pf.get("vendor_alias_like"):
            vendor_match = "ALIAS"
        elif pf["vendor_one_char_off"]:
            vendor_match = "ONE_CHAR_OFF"
        else:
            vendor_match = "DIFFERENT"

        signals = {
            "invoiceSimilarity": round(float(pf["invoice_similarity"]), 4),
            "invoiceExact": bool(pf["invoice_exact"]),
            "amountGap": round(float(pf["amount_gap_rupees"]), 2),
            "amountGapFraction": round(float(pf["amount_gap_fraction"]), 4),
            "dateGapDays": int(pf["date_gap_days"]),
            "vendorMatch": vendor_match,
            "samePeriod": bool(pf["same_period"]),
            "contradictionTriggered": triggered,
            "contradictionReason": c_msg,
        }
        reasons = _format_v3_reasons(pf, prefix=prefix)
        if triggered:
            reasons = f"{CONTRADICTION_WARNING}; {reasons}"[:400]

        results.append(
            {
                "blockId": block_id,
                "booksId": bid,
                "supplierId": out_sid,
                "score": round(float(sc), 4),
                "zone": zone,
                "contributions": contribs_by_book.get(bi, []),
                "featureSignals": signals,
                "reasons": reasons,
                "modelVersion": model_version,
            }
        )
    return results


def create_app(
    model_path: Path | str | None = None,
    metadata_path: Path | str = DEFAULT_METADATA,
    test_metrics_path: Path | str = DEFAULT_TEST_METRICS,
    artifact_dir: Path | str | None = None,
    cause_model_path: Path | str | None = None,
    cause_metadata_path: Path | str | None = None,
):
    """Build the FastAPI app, preferring v3 multi-model artifacts before legacy m08 fallback."""
    app = FastAPI(title="Deltrix Scoring & Applied-AI Service", version="3.0.0")
    model = None
    surrogate_model = None
    metadata: dict[str, Any] = {}
    test_metrics_raw: dict[str, Any] | None = None
    load_error: str | None = None
    active_algorithm = "hist_gradient_boosting"

    cause_model = None
    cause_metadata: dict[str, Any] = {}
    models_registry: dict[str, dict[str, Any]] = {}
    default_model_id: str | None = None
    benchmarks_v3: dict[str, Any] | None = None

    env_art_dir = os.environ.get("DELTRIX_ARTIFACT_DIR")
    chosen_art_dir = Path(artifact_dir).resolve() if artifact_dir is not None else (Path(env_art_dir).resolve() if env_art_dir else None)

    resolved_metadata_path = Path(metadata_path).resolve()
    resolved_test_metrics_path = Path(test_metrics_path).resolve()
    resolved_model_path = Path(model_path).resolve() if model_path is not None else None

    def _force_single_thread(est: Any) -> None:
        if est is None:
            return
        if hasattr(est, "n_jobs"):
            try:
                est.n_jobs = 1
            except Exception:
                pass
        for inner in getattr(est, "calibrated_classifiers_", []) or []:
            _force_single_thread(getattr(inner, "estimator", None))
        base = getattr(est, "estimator", None)
        if base is not None:
            _force_single_thread(base)

    def _build_v3_entry(
        model_id: str,
        loaded_model: Any,
        meta_dict: dict[str, Any],
        m_path: Path,
        bench_entry: dict[str, Any] | None = None,
        fallback_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        _force_single_thread(loaded_model)
        f_names = list(meta_dict.get("feature_names", FEATURE_NAMES_V3))
        bg_map = meta_dict.get("background_medians") or {}
        bg_v = np.asarray([float(bg_map.get(n, 0.0)) for n in f_names], dtype=np.float64)

        f_imps: dict[str, float] = {}
        if isinstance(meta_dict.get("feature_importances"), dict) and meta_dict["feature_importances"]:
            f_imps = {str(k): round(float(v), 6) for k, v in meta_dict["feature_importances"].items()}
        elif isinstance(meta_dict.get("linear_coefficients"), dict) and meta_dict["linear_coefficients"]:
            abs_vals = {str(k): abs(float(v)) for k, v in meta_dict["linear_coefficients"].items()}
            tot = sum(abs_vals.values()) or 1.0
            f_imps = {k: round(v / tot, 6) for k, v in abs_vals.items()}
        imp_v = np.asarray([float(f_imps.get(n, 0.0)) for n in f_names], dtype=np.float64)

        pol = meta_dict.get("decision_policy") or {}
        acc_th = float(pol.get("accept_threshold", ACCEPT_THRESHOLD))
        rej_th = float(pol.get("reject_threshold", REJECT_THRESHOLD))
        tuning = pol.get("tuning_slice_metrics") or {}
        val_sum = meta_dict.get("validation_summary") or {}

        metric_src = bench_entry or val_sum or {}
        prec = metric_src.get("precision", tuning.get("precision"))
        rec = metric_src.get("recall", tuning.get("recall_1to1"))
        f1_v = metric_src.get("f1", _compute_f1(prec, rec))
        far_v = metric_src.get(
            "false_accept_rate",
            _compute_false_accept_rate(tuning.get("fp_accept"), tuning.get("tp_accept"), prec),
        )
        m_ver = str(meta_dict.get("model_version") or (fallback_info or {}).get("model_version") or model_id)
        m_type = str((fallback_info or {}).get("model_type") or meta_dict.get("model_type") or meta_dict.get("algorithm") or model_id)
        d_name = str((fallback_info or {}).get("display_name") or meta_dict.get("display_name") or model_id)
        is_champ = bool((fallback_info or {}).get("is_champion", meta_dict.get("is_champion", False)))

        return {
            "model_id": model_id,
            "display_name": d_name,
            "model_type": m_type,
            "is_champion": is_champ,
            "model_version": m_ver,
            "algorithm": str(meta_dict.get("algorithm", m_type)),
            "model": loaded_model,
            "metadata": meta_dict,
            "model_path": m_path,
            "feature_names": f_names,
            "background_vec": bg_v,
            "feature_importances": f_imps,
            "importance_vec": imp_v,
            "accept_threshold": acc_th,
            "reject_threshold": rej_th,
            "summary": {
                "modelId": model_id,
                "displayName": d_name,
                "modelVersion": m_ver,
                "modelType": m_type,
                "isChampion": is_champ,
                "precision": round(float(prec), 6) if prec is not None else None,
                "recall": round(float(rec), 6) if rec is not None else None,
                "f1": round(float(f1_v), 6) if f1_v is not None else None,
                "falseAcceptRate": round(float(far_v), 6) if far_v is not None else None,
                "prAuc": round(float(metric_src["pr_auc"]), 6) if metric_src.get("pr_auc") is not None else None,
                "rocAuc": round(float(metric_src["roc_auc"]), 6) if metric_src.get("roc_auc") is not None else None,
                "brier": round(float(metric_src["brier"]), 6) if metric_src.get("brier") is not None else None,
                "inferenceSpeedMsPer1k": metric_src.get("inference_speed_ms_per_1k", val_sum.get("inference_speed_ms_per_1k")),
                "zoneAccept": acc_th,
                "zoneReject": rej_th,
                "evaluatedOn": "test" if bench_entry else "val_tuning",
            },
        }

    def _try_load_v3_dir(v3_dir: Path) -> bool:
        nonlocal model, metadata, active_algorithm, resolved_model_path, resolved_metadata_path
        nonlocal cause_model, cause_metadata, load_error, models_registry, default_model_id, benchmarks_v3
        latest_path = v3_dir / "latest.json"
        if not latest_path.is_file():
            return False
        try:
            latest = json.loads(latest_path.read_text(encoding="utf-8"))
            bench_path = v3_dir / "benchmarks_v3.json"
            if bench_path.is_file():
                benchmarks_v3 = json.loads(bench_path.read_text(encoding="utf-8"))
            bench_methods = (benchmarks_v3 or {}).get("methods") or {}

            models_registry.clear()
            raw_models = latest.get("models")
            if isinstance(raw_models, dict) and raw_models:
                for mid, info in raw_models.items():
                    s_p = v3_dir / info["scorer_model"]
                    m_p = v3_dir / info["scorer_metadata"]
                    if not s_p.is_file() or not m_p.is_file():
                        continue
                    m_obj = joblib.load(s_p)
                    m_meta = json.loads(m_p.read_text(encoding="utf-8"))
                    models_registry[mid] = _build_v3_entry(
                        mid,
                        m_obj,
                        m_meta,
                        s_p,
                        bench_entry=bench_methods.get(mid),
                        fallback_info=info,
                    )

            s_path = v3_dir / latest["scorer_model"]
            m_path = v3_dir / latest["scorer_metadata"]
            metadata = json.loads(m_path.read_text(encoding="utf-8"))
            fallback_id = str(latest.get("default_model") or metadata.get("champion_family") or "hist_gradient_boosting")
            if fallback_id not in models_registry and s_path.is_file():
                loaded_m = joblib.load(s_path)
                models_registry[fallback_id] = _build_v3_entry(
                    fallback_id,
                    loaded_m,
                    metadata,
                    s_path,
                    bench_entry=bench_methods.get(fallback_id),
                    fallback_info={"is_champion": True},
                )
            if not models_registry:
                return False

            default_model_id = fallback_id if fallback_id in models_registry else next(iter(models_registry))
            champ = models_registry[default_model_id]
            model = champ["model"]
            metadata = champ["metadata"]
            resolved_model_path = champ["model_path"]
            resolved_metadata_path = m_path
            active_algorithm = metadata.get("champion_family", default_model_id)

            if "cause_model" in latest and (v3_dir / latest["cause_model"]).is_file():
                cause_model = joblib.load(v3_dir / latest["cause_model"])
                _force_single_thread(cause_model)
                cause_metadata = json.loads((v3_dir / latest["cause_metadata"]).read_text(encoding="utf-8"))
            return True
        except Exception as err:
            model = None
            metadata = {}
            models_registry.clear()
            default_model_id = None
            load_error = str(err)
            return False

    if resolved_model_path is not None:
        try:
            model = joblib.load(resolved_model_path)
            metadata = json.loads(resolved_metadata_path.read_text(encoding="utf-8"))
            expected_feats = list(metadata.get("feature_names", FEATURE_NAMES))
            if hasattr(model, "n_features_in_") and model.n_features_in_ != len(expected_feats):
                raise ValueError("saved model feature count does not match metadata features")
            if hasattr(model, "coef_") and model.coef_.shape[1] != len(expected_feats):
                raise ValueError("saved model feature count does not match metadata features")
            active_algorithm = "logistic_regression" if hasattr(model, "coef_") else metadata.get("champion_family", "hist_gradient_boosting")
        except Exception as error:
            model = None
            metadata = {}
            load_error = str(error)
    elif chosen_art_dir is not None:
        if not _try_load_v3_dir(chosen_art_dir):
            # Try v1 directory layout inside chosen_art_dir
            v1_meta = chosen_art_dir / "logistic_regression_metadata.json"
            v1_hgb = chosen_art_dir / "hist_gradient_boosting.joblib"
            v1_lr = chosen_art_dir / "logistic_regression.joblib"
            try:
                if v1_meta.is_file():
                    metadata = json.loads(v1_meta.read_text(encoding="utf-8"))
                    resolved_metadata_path = v1_meta
                if v1_hgb.is_file():
                    model = joblib.load(v1_hgb)
                    resolved_model_path = v1_hgb
                    active_algorithm = "hist_gradient_boosting"
                elif v1_lr.is_file():
                    model = joblib.load(v1_lr)
                    resolved_model_path = v1_lr
                    active_algorithm = "logistic_regression"
                else:
                    load_error = f"no v1 or v3 model artifacts found in {chosen_art_dir}"
            except Exception as err:
                model = None
                load_error = str(err)
    else:
        # Default v3-first loading (champion + all 3 selectable models), falling back to m08 if v3 artifacts do not exist.
        loaded_default_v3 = False
        if DEFAULT_V3_ARTIFACT_DIR.is_dir():
            loaded_default_v3 = _try_load_v3_dir(DEFAULT_V3_ARTIFACT_DIR.resolve())
        if not loaded_default_v3:
            resolved_model_path = DEFAULT_GRADIENT_MODEL.resolve()
            m08_available = resolved_model_path.is_file() or DEFAULT_MODEL.resolve().is_file()
            if m08_available:
                try:
                    metadata = json.loads(resolved_metadata_path.read_text(encoding="utf-8"))
                except Exception:
                    metadata = {}
                try:
                    surrogate_model = joblib.load(DEFAULT_MODEL.resolve())
                except Exception:
                    surrogate_model = None
                try:
                    model = joblib.load(resolved_model_path)
                    if hasattr(model, "n_features_in_") and model.n_features_in_ != len(FEATURE_NAMES):
                        raise ValueError("saved HistGradientBoosting model feature count mismatch")
                    active_algorithm = "hist_gradient_boosting"
                except Exception as hgb_error:
                    if surrogate_model is not None:
                        model = surrogate_model
                        resolved_model_path = DEFAULT_MODEL.resolve()
                        active_algorithm = "logistic_regression"
                        load_error = f"HGB unavailable ({hgb_error}); fell back to LogisticRegression"
                    else:
                        model = None
                        load_error = str(hgb_error)

    # Load cause classifier if explicitly requested or available in v3 dir when serving v1
    if cause_model_path is not None:
        try:
            cause_model = joblib.load(Path(cause_model_path).resolve())
            if cause_metadata_path is not None:
                cause_metadata = json.loads(Path(cause_metadata_path).resolve().read_text(encoding="utf-8"))
        except Exception:
            cause_model = None
    elif cause_model is None and (DEFAULT_V3_ARTIFACT_DIR / "latest.json").is_file():
        try:
            latest_v3 = json.loads((DEFAULT_V3_ARTIFACT_DIR / "latest.json").read_text(encoding="utf-8"))
            cm_path = DEFAULT_V3_ARTIFACT_DIR / latest_v3["cause_model"]
            cmeta_path = DEFAULT_V3_ARTIFACT_DIR / latest_v3["cause_metadata"]
            if cm_path.is_file():
                cause_model = joblib.load(cm_path)
                cause_metadata = json.loads(cmeta_path.read_text(encoding="utf-8")) if cmeta_path.is_file() else {}
        except Exception:
            cause_model = None

    try:
        if resolved_test_metrics_path.is_file():
            test_metrics_raw = json.loads(resolved_test_metrics_path.read_text(encoding="utf-8"))
    except Exception:
        test_metrics_raw = None

    feature_names = list(metadata.get("feature_names", FEATURE_NAMES))
    feature_set_version = str(
        metadata.get("feature_set_version")
        or ("v3" if tuple(feature_names) == tuple(FEATURE_NAMES_V3) else "v1")
    )

    hgb_meta = metadata.get("optional_gradient_boosting") or {}
    if feature_set_version == "v3" and model is not None:
        model_version = metadata.get("model_version", "scorer-v3")
        model_type = metadata.get("algorithm", f"scikit-learn {active_algorithm}")
    elif active_algorithm == "hist_gradient_boosting" and model is not None and hgb_meta:
        model_version = hgb_meta.get("model_version", "M09-hist-gradient-boosting-v1")
        model_type = f"scikit-learn {hgb_meta.get('algorithm', 'HistGradientBoostingClassifier')}"
    elif model is not None:
        model_version = metadata.get("model_version", "M08-logistic-v1")
        model_type = metadata.get("algorithm", "scikit-learn LogisticRegression")
    else:
        model_version = "unavailable"
        model_type = "unavailable"

    feature_importances: dict[str, float] = {}
    if isinstance(metadata.get("feature_importances"), dict) and metadata["feature_importances"]:
        feature_importances = {str(k): round(float(v), 6) for k, v in metadata["feature_importances"].items()}
    elif active_algorithm == "hist_gradient_boosting" and isinstance(hgb_meta.get("feature_importances"), dict):
        feature_importances = {str(k): round(float(v), 6) for k, v in hgb_meta["feature_importances"].items()}
    elif isinstance(metadata.get("coefficients"), dict) and metadata["coefficients"]:
        abs_vals = {k: abs(float(v)) for k, v in metadata["coefficients"].items()}
        total = sum(abs_vals.values()) or 1.0
        feature_importances = {k: round(v / total, 6) for k, v in abs_vals.items()}
    elif hasattr(model, "coef_") and model is not None:
        abs_vals = {n: abs(float(v)) for n, v in zip(feature_names, model.coef_[0])}
        total = sum(abs_vals.values()) or 1.0
        feature_importances = {k: round(v / total, 6) for k, v in abs_vals.items()}

    if feature_set_version == "v1":
        feature_weights = _extract_feature_weights(model, surrogate_model, feature_importances) if model is not None else np.zeros(len(FEATURE_NAMES))
    else:
        feature_weights = np.zeros(len(feature_names), dtype=np.float64)

    bg_dict = metadata.get("background_medians") or {}
    background_vec = np.asarray([float(bg_dict.get(n, 0.0)) for n in feature_names], dtype=np.float64)

    policy = metadata.get("decision_policy") or {}
    default_accept = float(policy.get("accept_threshold", ACCEPT_THRESHOLD))
    default_reject = float(policy.get("reject_threshold", REJECT_THRESHOLD))

    app.state.model = model
    app.state.surrogate_model = surrogate_model
    app.state.metadata = metadata
    app.state.test_metrics = _enrich_test_metrics(test_metrics_raw)
    app.state.benchmarks_v3 = benchmarks_v3
    app.state.models = models_registry
    app.state.default_model_id = default_model_id
    app.state.model_version = model_version
    app.state.model_type = model_type
    app.state.active_algorithm = active_algorithm
    app.state.feature_names = feature_names
    app.state.feature_set_version = feature_set_version
    app.state.feature_importances = feature_importances
    app.state.importance_vec = np.asarray([float(feature_importances.get(n, 0.0)) for n in feature_names], dtype=np.float64)
    app.state.feature_weights = feature_weights
    app.state.background_vec = background_vec
    app.state.default_zone_accept = default_accept
    app.state.default_zone_reject = default_reject
    app.state.model_path = resolved_model_path
    app.state.load_error = load_error
    app.state.cause_model = cause_model
    app.state.cause_metadata = cause_metadata

    MODEL_ALIASES = {
        "hgb": "hist_gradient_boosting",
        "hist_gradient_boosting": "hist_gradient_boosting",
        "histgradientboosting": "hist_gradient_boosting",
        "rf": "random_forest",
        "random_forest": "random_forest",
        "randomforest": "random_forest",
        "logreg": "logistic_regression",
        "lr": "logistic_regression",
        "logistic_regression": "logistic_regression",
        "logisticregression": "logistic_regression",
    }

    def _resolve_model_entry(choice: str | None) -> dict[str, Any] | None:
        if choice is None or not str(choice).strip():
            if app.state.models and app.state.default_model_id in app.state.models:
                return app.state.models[app.state.default_model_id]
            return None
        raw_key = str(choice).strip().lower()
        canonical = MODEL_ALIASES.get(raw_key, raw_key)
        if app.state.models:
            if canonical in app.state.models:
                return app.state.models[canonical]
            for entry in app.state.models.values():
                if entry["model_version"].lower() == raw_key or entry["model_id"].lower() == raw_key:
                    return entry
            available = ", ".join(app.state.models.keys())
            raise HTTPException(
                status_code=422,
                detail=f"Unknown modelChoice '{choice}'. Available models: {available}",
            )
        if raw_key in (str(app.state.model_version).lower(), str(app.state.active_algorithm).lower(), canonical):
            return None
        raise HTTPException(
            status_code=422,
            detail=f"Unknown modelChoice '{choice}'. Active model: {app.state.model_version}",
        )

    @app.get("/health")
    def health():
        model_loaded = app.state.model is not None
        metadata_loaded = bool(app.state.metadata)
        return {
            "status": "ok" if model_loaded else "degraded",
            "modelLoaded": model_loaded,
            "modelVersion": app.state.model_version,
            "model_version": app.state.model_version,
            "modelType": app.state.model_type,
            "artifactsReady": model_loaded and metadata_loaded,
            "artifacts": {
                "modelPath": str(app.state.model_path),
                "metadataLoaded": metadata_loaded,
                "testMetricsLoaded": app.state.test_metrics is not None,
            },
        }

    @app.get("/model-info", response_model=ModelInfo)
    def model_info():
        validation_metrics = _enrich_validation_metrics(app.state.metadata)
        test_metrics = app.state.test_metrics

        if app.state.feature_set_version == "v3":
            tuning_metrics = (app.state.metadata.get("decision_policy") or {}).get("tuning_slice_metrics") or {}
            champ_entry = app.state.models.get(app.state.default_model_id) if app.state.models else None
            champ_summary = champ_entry["summary"] if champ_entry else {}
            zone_accept = app.state.default_zone_accept
            zone_reject = app.state.default_zone_reject
            prec = champ_summary.get("precision", tuning_metrics.get("precision"))
            rec = champ_summary.get("recall", tuning_metrics.get("recall_1to1"))
            f1_v = champ_summary.get("f1", _compute_f1(prec, rec))
            far_v = champ_summary.get(
                "falseAcceptRate",
                _compute_false_accept_rate(tuning_metrics.get("fp_accept"), tuning_metrics.get("tp_accept"), prec),
            )
            avail_list = [entry["summary"] for entry in app.state.models.values()]
            v3_test_payload = app.state.benchmarks_v3 if app.state.benchmarks_v3 is not None else test_metrics
            return ModelInfo(
                modelVersion=app.state.model_version,
                modelType=app.state.model_type,
                defaultModelId=app.state.default_model_id,
                availableModels=avail_list,
                scikitLearnVersion=app.state.metadata.get("scikit_learn_version"),
                features=app.state.feature_names,
                trainedDate=app.state.metadata.get("training_date"),
                trainedOn=app.state.metadata.get("trained_on"),
                evaluatedOn=app.state.metadata.get("evaluated_on"),
                syntheticData=True,
                modelLoaded=app.state.model is not None,
                zoneAccept=zone_accept,
                zoneReject=zone_reject,
                activeThresholds={"zoneAccept": zone_accept, "zoneReject": zone_reject},
                precision=prec,
                recall=rec,
                f1=f1_v,
                falseAcceptRate=far_v,
                validationMetrics=app.state.metadata.get("validation_model_comparison") or validation_metrics,
                testMetrics=v3_test_payload,
                coefficients=dict(app.state.metadata.get("linear_coefficients") or app.state.metadata.get("coefficients", {})),
                featureImportances=dict(app.state.feature_importances),
                featureSetVersion="v3",
                thresholds={"zoneAccept": zone_accept, "zoneReject": zone_reject},
            )

        primary = None
        if app.state.active_algorithm == "hist_gradient_boosting":
            if test_metrics and "hist_gradient_boosting" in test_metrics.get("methods", {}):
                primary = test_metrics["methods"]["hist_gradient_boosting"]
            elif isinstance(validation_metrics.get("optional_gradient_boosting"), dict):
                primary = validation_metrics["optional_gradient_boosting"].get("metrics")

        if primary is None:
            if test_metrics and "logistic_regression" in test_metrics.get("methods", {}):
                primary = test_metrics["methods"]["logistic_regression"]
            elif validation_metrics.get("logistic_regression"):
                primary = validation_metrics["logistic_regression"]

        provisional = validation_metrics.get("model_provisional_zones") or {}
        zone_accept = float(
            (test_metrics or {}).get("accept_threshold")
            or provisional.get("accept_threshold")
            or ACCEPT_THRESHOLD
        )
        zone_reject = float(
            (test_metrics or {}).get("reject_threshold")
            or provisional.get("reject_threshold")
            or REJECT_THRESHOLD
        )

        return ModelInfo(
            modelVersion=app.state.model_version,
            modelType=app.state.model_type,
            scikitLearnVersion=app.state.metadata.get("scikit_learn_version"),
            features=list(app.state.metadata.get("feature_names", FEATURE_NAMES)),
            trainedDate=app.state.metadata.get("training_date"),
            trainedOn=app.state.metadata.get("trained_on"),
            evaluatedOn=app.state.metadata.get("evaluated_on"),
            syntheticData=True,
            modelLoaded=app.state.model is not None,
            zoneAccept=zone_accept,
            zoneReject=zone_reject,
            activeThresholds={"zoneAccept": zone_accept, "zoneReject": zone_reject},
            precision=primary.get("precision") if primary else None,
            recall=primary.get("recall") if primary else None,
            f1=primary.get("f1") if primary else None,
            falseAcceptRate=primary.get("false_accept_rate") if primary else None,
            validationMetrics=validation_metrics,
            testMetrics=test_metrics,
            coefficients=dict(app.state.metadata.get("coefficients", {})),
            featureImportances=dict(app.state.feature_importances),
            featureSetVersion="v1",
            thresholds={"zoneAccept": zone_accept, "zoneReject": zone_reject},
        )

    @app.post("/score-and-assign")
    def score_and_assign(request: ScoreRequest):
        if app.state.model is None:
            raise HTTPException(
                status_code=503,
                detail="scoring model is unavailable; use the rule fallback",
            )

        total_records = sum(len(b.books) + len(b.suppliers) for b in request.blocks)
        if total_records > MAX_TOTAL_RECORDS_PER_REQUEST:
            raise HTTPException(
                status_code=413,
                detail=f"request exceeds maximum total records ({MAX_TOTAL_RECORDS_PER_REQUEST})",
            )
        for b in request.blocks:
            if len(b.books) > MAX_BOOKS_PER_BLOCK or len(b.suppliers) > MAX_SUPPLIERS_PER_BLOCK:
                raise HTTPException(
                    status_code=413,
                    detail=f"block '{b.block_id}' exceeds size cap ({MAX_BOOKS_PER_BLOCK} books / {MAX_SUPPLIERS_PER_BLOCK} suppliers)",
                )

        requested_choice = (
            request.model_choice
            if request.model_choice is not None and str(request.model_choice).strip()
            else request.model_id
        )
        selected_entry = _resolve_model_entry(requested_choice)
        active_model = selected_entry["model"] if selected_entry is not None else app.state.model
        active_version = selected_entry["model_version"] if selected_entry is not None else app.state.model_version
        active_model_id = selected_entry["model_id"] if selected_entry is not None else (app.state.default_model_id or app.state.active_algorithm)
        active_feats = selected_entry["feature_names"] if selected_entry is not None else app.state.feature_names
        active_bg = selected_entry["background_vec"] if selected_entry is not None else app.state.background_vec
        active_imp_vec = selected_entry["importance_vec"] if selected_entry is not None else app.state.importance_vec
        entry_accept = selected_entry["accept_threshold"] if selected_entry is not None else app.state.default_zone_accept
        entry_reject = selected_entry["reject_threshold"] if selected_entry is not None else app.state.default_zone_reject

        accept_threshold = (
            entry_accept if request.zone_accept is None else float(request.zone_accept)
        )
        reject_threshold = (
            entry_reject if request.zone_reject is None else float(request.zone_reject)
        )
        if not 0.0 <= reject_threshold < accept_threshold <= 1.0:
            raise HTTPException(
                status_code=422,
                detail="zoneAccept and zoneReject must satisfy 0 <= zoneReject < zoneAccept <= 1",
            )

        results: list[dict[str, Any]] = []
        try:
            for block in request.blocks:
                books, suppliers = _validate_block(block)
                if app.state.feature_set_version == "v3":
                    results.extend(
                        _score_block_v3(
                            block.block_id,
                            books,
                            suppliers,
                            active_model,
                            active_version,
                            active_feats,
                            active_bg,
                            accept_threshold=accept_threshold,
                            reject_threshold=reject_threshold,
                            importance_vec=active_imp_vec,
                        )
                    )
                else:
                    results.extend(
                        _score_block(
                            block.block_id,
                            books,
                            suppliers,
                            active_model,
                            active_version,
                            accept_threshold=accept_threshold,
                            reject_threshold=reject_threshold,
                            feature_weights=app.state.feature_weights,
                        )
                    )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return JSONResponse(
            content={
                "modelVersion": active_version,
                "modelId": active_model_id,
                "zoneAccept": accept_threshold,
                "zoneReject": reject_threshold,
                "results": results,
            }
        )

    @app.post("/classify-causes", response_model=ClassifyCausesResponse)
    def classify_causes(request: ClassifyCausesRequest):
        if app.state.cause_model is None:
            raise HTTPException(
                status_code=503,
                detail="root-cause classifier model is unavailable",
            )
        if len(request.items) > MAX_BOOKS_PER_BLOCK:
            raise HTTPException(
                status_code=413,
                detail=f"request exceeds maximum items ({MAX_BOOKS_PER_BLOCK})",
            )
        if not request.items:
            return ClassifyCausesResponse(
                modelVersion=app.state.cause_metadata.get("model_version", "cause-v3"),
                results=[],
            )

        feat_dicts: list[dict[str, float]] = []
        X_rows: list[list[float]] = []
        try:
            for item in request.items:
                rec = item.record.model_dump()
                cand = item.best_candidate.model_dump() if item.best_candidate is not None else None
                fd = build_cause_features(
                    rec,
                    cand,
                    side=item.side,
                    score=item.score,
                    context=item.context,
                )
                feat_dicts.append(fd)
                X_rows.append([float(fd[name]) for name in CAUSE_FEATURE_NAMES])
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from err

        X_mat = np.asarray(X_rows, dtype=np.float64)
        raw_probs = app.state.cause_model.predict_proba(X_mat)
        classes = getattr(app.state.cause_model, "classes_", list(range(len(ALLOWED_CAUSES))))
        out_results: list[CausePrediction] = []
        for item, p_row, fd in zip(request.items, raw_probs, feat_dicts):
            prob_map = {c: 0.0 for c in ALLOWED_CAUSES}
            for col_i, cls_idx in enumerate(classes):
                cause_name = ALLOWED_CAUSES[int(cls_idx)]
                prob_map[cause_name] = round(float(p_row[col_i]), 6)
            best_cause = max(prob_map, key=lambda k: prob_map[k])
            best_prob = prob_map[best_cause]
            if best_prob < CAUSE_CONFIDENCE_THRESHOLD:
                best_cause = "UNKNOWN"
            out_results.append(
                CausePrediction(
                    recordId=item.record_id,
                    cause=best_cause,
                    probability=round(float(best_prob), 4),
                    probabilities=prob_map,
                    reason=format_cause_reason(best_cause, fd),
                )
            )

        return ClassifyCausesResponse(
            modelVersion=app.state.cause_metadata.get("model_version", "cause-v3"),
            results=out_results,
        )

    @app.post("/ai-assist/analyze", response_model=AiAnalyzeResponse)
    def ai_assist_analyze(request: AiAnalyzeRequest):
        baseline = _analyze_case_or_pair(request)
        try:
            from .gemini_copilot import enhance_with_gemini
        except ImportError:
            from gemini_copilot import enhance_with_gemini
        enriched = enhance_with_gemini(request.model_dump(by_alias=True), baseline.model_dump())
        return AiAnalyzeResponse(**enriched)


    return app


app = create_app()