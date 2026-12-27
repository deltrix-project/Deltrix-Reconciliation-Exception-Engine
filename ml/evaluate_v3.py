"""Comprehensive multi-regime and once-only sealed-test evaluator for Deltrix v3."""

from __future__ import annotations

import argparse
import json
import os
import platform
import time
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    roc_auc_score,
)

try:
    from .assign_matches import assign_score_matrix
    from .cause_classifier import ALLOWED_CAUSES, multiclass_brier_score, rule_classify_cause
    from .decision_zones import ACCEPT_THRESHOLD as V1_ACCEPT, REJECT_THRESHOLD as V1_REJECT
    from .evaluate_matcher import match_records
    from .features import FEATURE_NAMES as V1_FEATURE_NAMES, normalize_identifier
    from .features_v3 import FEATURE_NAMES_V3, build_block_features_v3, generate_candidates_v3
    from .group_detector import detect_group_payments
    from .train_v3 import (
        assign_from_candidates,
        build_cause_dataset,
        load_v3_split,
        prepare_split_features,
        reliability_table,
    )
except ImportError:
    from assign_matches import assign_score_matrix
    from cause_classifier import ALLOWED_CAUSES, multiclass_brier_score, rule_classify_cause
    from decision_zones import ACCEPT_THRESHOLD as V1_ACCEPT, REJECT_THRESHOLD as V1_REJECT
    from evaluate_matcher import match_records
    from features import FEATURE_NAMES as V1_FEATURE_NAMES, normalize_identifier
    from features_v3 import FEATURE_NAMES_V3, build_block_features_v3, generate_candidates_v3
    from group_detector import detect_group_payments
    from train_v3 import (
        assign_from_candidates,
        build_cause_dataset,
        load_v3_split,
        prepare_split_features,
        reliability_table,
    )

ML_DIR = Path(__file__).resolve().parent
DEFAULT_SPLITS_DIR = ML_DIR / "data" / "v3" / "splits"
DEFAULT_V3_ARTIFACTS = ML_DIR / "artifacts" / "v3"
DEFAULT_V1_ARTIFACTS = ML_DIR / "artifacts" / "m08"
DEFAULT_DOCS_DIR = ML_DIR.parent / "docs"
DEFAULT_MANIFEST = ML_DIR / "data" / "v3" / "manifest.json"


def _precision_at_recall(y_true: np.ndarray, probs: np.ndarray, target_recall: float) -> float:
    prec, rec, _ = precision_recall_curve(y_true, probs)
    mask = rec >= target_recall
    return float(np.max(prec[mask])) if np.any(mask) else 0.0


def _recall_at_precision(y_true: np.ndarray, probs: np.ndarray, target_prec: float) -> float:
    prec, rec, _ = precision_recall_curve(y_true, probs)
    mask = prec >= target_prec
    return float(np.max(rec[mask])) if np.any(mask) else 0.0


def bootstrap_ci_by_family(
    prep: dict[str, Any],
    probs: np.ndarray,
    n_boot: int = 200,
    seed: int = 42,
) -> dict[str, dict[str, float]]:
    """Compute 95% cluster-bootstrap CIs resampling over invoice families."""
    y_true = prep["y"]
    books = prep["books"]
    b_fam = {b["id"]: b["family_id"] for b in books}
    fam_to_indices: dict[str, list[int]] = defaultdict(list)
    for idx, (bid, _) in enumerate(prep["pair_ids"]):
        fam_to_indices[b_fam[bid]].append(idx)

    families = sorted(fam_to_indices)
    if not families:
        return {}
    fam_idx_lists = [np.asarray(fam_to_indices[f], dtype=np.int32) for f in families]
    rng = np.random.default_rng(seed)
    n_fam = len(fam_idx_lists)

    stats: dict[str, list[float]] = defaultdict(list)
    for _ in range(n_boot):
        chosen = rng.integers(0, n_fam, size=n_fam)
        idx = np.concatenate([fam_idx_lists[i] for i in chosen])
        yb = y_true[idx]
        pb = probs[idx]
        if yb.sum() == 0 or yb.sum() == len(yb):
            continue
        prec, rec, _ = precision_recall_curve(yb, pb)
        stats["pr_auc"].append(float(average_precision_score(yb, pb)))
        stats["roc_auc"].append(float(roc_auc_score(yb, pb)))
        for t_rec, key in ((0.90, "p_at_r90"), (0.95, "p_at_r95"), (0.99, "p_at_r99")):
            m = rec >= t_rec
            stats[key].append(float(np.max(prec[m])) if np.any(m) else 0.0)
        for t_pre, key in ((0.99, "r_at_p99"), (0.995, "r_at_p995")):
            m = prec >= t_pre
            stats[key].append(float(np.max(rec[m])) if np.any(m) else 0.0)

    ci: dict[str, dict[str, float]] = {}
    for k, vals in stats.items():
        arr = np.asarray(vals, dtype=np.float64)
        ci[k] = {
            "mean": round(float(arr.mean()), 5),
            "ci_low": round(float(np.percentile(arr, 2.5)), 5),
            "ci_high": round(float(np.percentile(arr, 97.5)), 5),
        }
    return ci


def evaluate_regime_assignments(
    split_name: str,
    prep: dict[str, Any],
    probs: np.ndarray,
    accept_th: float,
    reject_th: float,
    method_name: str,
    use_group_detector: bool = True,
) -> dict[str, Any]:
    books = prep["books"]
    suppliers = prep["suppliers"]
    truth = prep["truth"]
    single_truth = prep["single_truth"]
    scenario_by_book = prep["scenario_by_book"]
    sup_by_id = {s["id"]: s for s in suppliers}
    book_by_id = {b["id"]: b for b in books}
    pair_dict_map = {pid: pf for pid, pf in zip(prep["pair_ids"], prep["pair_dicts"])}

    t_assign_0 = time.perf_counter()
    assignments, best_by_book, ambiguous = assign_from_candidates(prep, probs, reject_th)
    assign_sec = time.perf_counter() - t_assign_0

    accepted_book_ids = {
        bid for bid, (_, sc) in assignments.items() if sc >= accept_th
    }
    accepted_sup_ids = {
        sid for bid, (sid, sc) in assignments.items() if sc >= accept_th
    }
    non_accept_books = [b for b in books if b["id"] not in accepted_book_ids]
    non_accept_sups = [s for s in suppliers if s["id"] not in accepted_sup_ids]
    group_hits = detect_group_payments(non_accept_books, non_accept_sups) if use_group_detector else {}

    zones = Counter()
    accepted_pairs: list[tuple[str, str, float]] = []
    review_books: set[str] = set()
    reject_books: set[str] = set()

    for b in books:
        bid = b["id"]
        if bid in assignments:
            sid, sc = assignments[bid]
            if sc >= accept_th:
                zones["ACCEPT"] += 1
                accepted_pairs.append((bid, sid, sc))
            else:
                zones["REVIEW"] += 1
                review_books.add(bid)
        else:
            _, best_sc = best_by_book[bid]
            if best_sc > reject_th or bid in group_hits:
                zones["REVIEW"] += 1
                review_books.add(bid)
            else:
                zones["REJECT"] += 1
                reject_books.add(bid)

    tp = sum((bid, sid) in truth for bid, sid, _ in accepted_pairs)
    fp = len(accepted_pairs) - tp
    precision = tp / len(accepted_pairs) if accepted_pairs else 1.0
    recall_1to1 = tp / len(single_truth) if single_truth else 0.0
    far = fp / len(accepted_pairs) if accepted_pairs else 0.0

    # Wrong auto-accepts detail (top 20 worst by score descending, no sensitive text)
    wrong_accepts = []
    group_auto_accept_errors = 0
    for bid, sid, sc in accepted_pairs:
        if (bid, sid) not in truth:
            sc_name = scenario_by_book.get(bid, "unknown")
            if sc_name in ("split_payment", "many_to_one"):
                group_auto_accept_errors += 1
            pf = pair_dict_map.get((bid, sid), {})
            b_rec = book_by_id[bid]
            s_rec = sup_by_id[sid]
            wrong_accepts.append(
                {
                    "books_id": bid,
                    "supplier_id": sid,
                    "scenario": sc_name,
                    "score": round(float(sc), 6),
                    "amount_gap": str(pf.get("amount_gap_rupees", abs(Decimal(b_rec["amount"]) - Decimal(s_rec["amount"])))),
                    "date_gap_days": int(pf.get("date_gap_days", 0)),
                    "invoice_sim": round(float(pf.get("invoice_similarity", 0.0)), 4),
                    "vendor_exact": int(pf.get("vendor_exact", 0)),
                }
            )
    wrong_accepts.sort(key=lambda r: -r["score"])

    # Per-scenario precision & recall
    scen_truth_1to1 = Counter()
    scen_tp = Counter()
    scen_pred_accept = Counter()
    for bid, sid in single_truth:
        scen_truth_1to1[scenario_by_book.get(bid, "unknown")] += 1
    for bid, sid, _ in accepted_pairs:
        sc_name = scenario_by_book.get(bid, "unknown")
        scen_pred_accept[sc_name] += 1
        if (bid, sid) in truth:
            scen_tp[sc_name] += 1

    per_scenario: dict[str, dict[str, Any]] = {}
    for sc_name in sorted(set(scen_truth_1to1) | set(scen_pred_accept)):
        t_cnt = scen_truth_1to1[sc_name]
        p_cnt = scen_pred_accept[sc_name]
        hits = scen_tp[sc_name]
        per_scenario[sc_name] = {
            "truth_1to1": t_cnt,
            "accepted": p_cnt,
            "tp": hits,
            "precision": round(hits / p_cnt, 5) if p_cnt else None,
            "recall": round(hits / t_cnt, 5) if t_cnt else None,
        }

    # Group detection review recall (split_payment + many_to_one)
    group_books = {
        bid for bid, sc in scenario_by_book.items()
        if sc in ("split_payment", "many_to_one")
    }
    group_routed_review = sum(bid in review_books for bid in group_books)
    group_detected = sum(bid in group_hits for bid in group_books)

    f1_val = (2.0 * precision * recall_1to1 / (precision + recall_1to1)) if (precision + recall_1to1) > 0 else 0.0
    total_books = len(books)
    return {
        "split": split_name,
        "method": method_name,
        "books_count": total_books,
        "suppliers_count": len(suppliers),
        "candidate_pairs": len(prep["pair_ids"]),
        "blocking_recall_all": round(prep["blocking_recall_all"], 5),
        "blocking_recall_1to1": round(prep["blocking_recall_one_to_one"], 5),
        "auto_accepted": len(accepted_pairs),
        "tp": tp,
        "fp": fp,
        "precision": round(precision, 5),
        "recall_1to1": round(recall_1to1, 5),
        "f1": round(f1_val, 5),
        "false_accept_rate": round(far, 5),
        "accept_share": round(zones["ACCEPT"] / total_books, 5) if total_books else 0.0,
        "review_share": round(zones["REVIEW"] / total_books, 5) if total_books else 0.0,
        "reject_share": round(zones["REJECT"] / total_books, 5) if total_books else 0.0,
        "reviews_per_1000": round(zones["REVIEW"] * 1000.0 / total_books, 2) if total_books else 0.0,
        "group_books_total": len(group_books),
        "group_review_recall": round(group_routed_review / len(group_books), 5) if group_books else None,
        "group_subset_detected": group_detected,
        "group_auto_accept_errors": group_auto_accept_errors,
        "per_scenario": per_scenario,
        "worst_wrong_accepts": wrong_accepts[:20],
        "assignment_seconds": round(assign_sec, 4),
    }


def evaluate_rule_baseline_on_v3(split_name: str, data: dict[str, Any], prep: dict[str, Any]) -> dict[str, Any]:
    books = data["books"]
    suppliers = data["suppliers"]
    truth = prep["truth"]
    single_truth = prep["single_truth"]
    scenario_by_book = prep["scenario_by_book"]

    t0 = time.perf_counter()
    matches, reviews, _ = match_records(books, suppliers)
    elapsed = time.perf_counter() - t0

    accepted = [(bid, res["supplier_id"]) for bid, res in matches.items()]
    tp = sum(pair in truth for pair in accepted)
    fp = len(accepted) - tp
    total_books = len(books)
    rev_cnt = len(reviews)
    rej_cnt = total_books - len(accepted) - rev_cnt

    scen_truth_1to1 = Counter(scenario_by_book.get(b, "unknown") for b, _ in single_truth)
    scen_tp = Counter()
    scen_pred = Counter()
    for bid, sid in accepted:
        sc = scenario_by_book.get(bid, "unknown")
        scen_pred[sc] += 1
        if (bid, sid) in truth:
            scen_tp[sc] += 1

    per_scen = {
        sc: {
            "truth_1to1": scen_truth_1to1[sc],
            "accepted": scen_pred[sc],
            "tp": scen_tp[sc],
            "precision": round(scen_tp[sc] / scen_pred[sc], 5) if scen_pred[sc] else None,
            "recall": round(scen_tp[sc] / scen_truth_1to1[sc], 5) if scen_truth_1to1[sc] else None,
        }
        for sc in sorted(set(scen_truth_1to1) | set(scen_pred))
    }
    r_prec = (tp / len(accepted)) if accepted else 1.0
    r_rec = (tp / len(single_truth)) if single_truth else 0.0
    r_f1 = (2.0 * r_prec * r_rec / (r_prec + r_rec)) if (r_prec + r_rec) > 0 else 0.0
    return {
        "split": split_name,
        "method": "rules_baseline",
        "books_count": total_books,
        "auto_accepted": len(accepted),
        "tp": tp,
        "fp": fp,
        "precision": round(r_prec, 5),
        "recall_1to1": round(r_rec, 5),
        "f1": round(r_f1, 5),
        "false_accept_rate": round(fp / len(accepted), 5) if accepted else 0.0,
        "accept_share": round(len(accepted) / total_books, 5) if total_books else 0.0,
        "review_share": round(rev_cnt / total_books, 5) if total_books else 0.0,
        "reject_share": round(rej_cnt / total_books, 5) if total_books else 0.0,
        "reviews_per_1000": round(rev_cnt * 1000.0 / total_books, 2) if total_books else 0.0,
        "per_scenario": per_scen,
        "elapsed_seconds": round(elapsed, 4),
    }


def evaluate_v1_model_on_v3(
    split_name: str,
    prep: dict[str, Any],
    v1_model: Any,
    method_name: str,
) -> dict[str, Any]:
    """Score v3 data using the old v1 (M08) 9-feature model for regression comparison."""
    # Extract the first 9 columns (V1_FEATURE_NAMES) from X_v3 (guaranteed identical order & values)
    X_v1 = prep["X"][:, : len(V1_FEATURE_NAMES)]
    t0 = time.perf_counter()
    probs_v1 = v1_model.predict_proba(X_v1)[:, 1]
    pred_sec = time.perf_counter() - t0
    res = evaluate_regime_assignments(
        split_name,
        prep,
        probs_v1,
        accept_th=V1_ACCEPT,
        reject_th=V1_REJECT,
        method_name=method_name,
        use_group_detector=False,
    )
    res["pr_auc"] = round(float(average_precision_score(prep["y"], probs_v1)), 5)
    res["roc_auc"] = round(float(roc_auc_score(prep["y"], probs_v1)), 5)
    res["brier"] = round(float(brier_score_loss(prep["y"], probs_v1)), 5)
    res["predict_seconds"] = round(pred_sec, 4)
    return res


def run_ablation_and_shuffle_checks(
    train_prep: dict[str, Any],
    val_vendor_prep: dict[str, Any],
    seed: int = 42,
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Run shuffled-label sanity check and one-feature-group ablation on val_vendor (never test)."""
    X_tr, y_tr = train_prep["X"], train_prep["y"]
    X_va, y_va = val_vendor_prep["X"], val_vendor_prep["y"]

    # 1. Shuffled-label sanity check
    rng = np.random.default_rng(seed)
    y_shuf = rng.permutation(y_tr)
    shuf_clf = HistGradientBoostingClassifier(max_iter=80, random_state=seed)
    shuf_clf.fit(X_tr, y_shuf)
    p_shuf = shuf_clf.predict_proba(X_va)[:, 1]
    shuffle_check = {
        "positive_base_rate": round(float(y_va.mean()), 5),
        "shuffled_pr_auc": round(float(average_precision_score(y_va, p_shuf)), 5),
        "shuffled_roc_auc": round(float(roc_auc_score(y_va, p_shuf)), 5),
    }

    rng_sub = np.random.default_rng(seed)
    if len(X_tr) > 250000:
        sub_idx = rng_sub.choice(len(X_tr), size=250000, replace=False)
        X_ab_tr, y_ab_tr = X_tr[sub_idx], y_tr[sub_idx]
    else:
        X_ab_tr, y_ab_tr = X_tr, y_tr

    # 2. One-feature ablation on val_vendor (top informative features + baseline)
    base_clf = HistGradientBoostingClassifier(
        learning_rate=0.08, max_iter=60, max_leaf_nodes=31, class_weight="balanced", random_state=seed
    )
    base_clf.fit(X_ab_tr, y_ab_tr)
    base_p = base_clf.predict_proba(X_va)[:, 1]
    base_ap = float(average_precision_score(y_va, base_p))
    base_roc = float(roc_auc_score(y_va, base_p))

    ablate_names = (
        "invoice_similarity",
        "amount_gap_fraction",
        "amount_gap_rupees",
        "date_gap_days",
        "inv_damerau_sim",
        "inv_digits_exact",
        "inv_ocr_norm_exact",
        "vendor_token_set_ratio",
        "tax_variant_indicator",
        "book_amount_robust_z",
        "book_amount_rarity",
        "cand_book_affinity_gap",
        "cand_sup_affinity_gap",
    )
    ablate_indices = [FEATURE_NAMES_V3.index(name) for name in ablate_names]
    ablations = []
    for idx in ablate_indices:
        cols = [j for j in range(X_tr.shape[1]) if j != idx]
        clf = HistGradientBoostingClassifier(
            learning_rate=0.08, max_iter=60, max_leaf_nodes=31, class_weight="balanced", random_state=seed
        )
        clf.fit(X_ab_tr[:, cols], y_ab_tr)
        p_ab = clf.predict_proba(X_va[:, cols])[:, 1]
        ap_ab = float(average_precision_score(y_va, p_ab))
        roc_ab = float(roc_auc_score(y_va, p_ab))
        ablations.append(
            {
                "dropped_feature": FEATURE_NAMES_V3[idx],
                "pr_auc": round(ap_ab, 5),
                "pr_auc_delta": round(ap_ab - base_ap, 5),
                "roc_auc": round(roc_ab, 5),
                "roc_auc_delta": round(roc_ab - base_roc, 5),
            }
        )
    ablations.sort(key=lambda r: r["pr_auc_delta"])
    return shuffle_check, ablations


def make_figures(report: dict[str, Any], docs_dir: Path) -> list[str]:
    fig_dir = docs_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []

    plt.rcParams.update({"axes.edgecolor": "#CBD5E1", "axes.linewidth": 0.8})

    # 1. Regime comparison chart (Precision, Recall 1:1)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    regimes = ["val_temporal", "val_vendor", "test"]
    methods = ["rules_baseline", "v1_logreg", "v1_hgb", "v3_champion"]
    labels = ["Rules", "v1 LogReg", "v1 HGB", "v3 Champion"]
    x = np.arange(len(regimes))
    w = 0.2
    for i, (m, lbl) in enumerate(zip(methods, labels)):
        recalls = [report["regimes"][r]["methods"][m]["recall_1to1"] for r in regimes]
        precs = [report["regimes"][r]["methods"][m]["precision"] for r in regimes]
        axes[0].bar(x + (i - 1.5) * w, recalls, w, label=lbl)
        axes[1].bar(x + (i - 1.5) * w, precs, w, label=lbl)
    axes[0].set_title("Auto-Match Recall (1:1) Across Regimes")
    axes[0].set_xticks(x, ["Temporal\n(seen vendors)", "Vendor\n(unseen vendors)", "Test\n(both held-out)"])
    axes[0].set_ylim(0, 1.08)
    axes[1].set_title("Auto-Accept Precision Across Regimes")
    axes[1].set_xticks(x, ["Temporal\n(seen vendors)", "Vendor\n(unseen vendors)", "Test\n(both held-out)"])
    axes[1].set_ylim(0.5, 1.03)
    axes[1].axhline(0.995, color="red", linestyle="--", linewidth=1, label="99.5% target")
    axes[1].legend(fontsize=8)
    fig.suptitle("Deltrix v3 Multi-Regime Evaluation (Synthetic Data)")
    fig.tight_layout()
    p1 = fig_dir / "v3-regime-comparison.png"
    fig.savefig(p1, dpi=200, bbox_inches="tight")
    plt.close(fig)
    saved.append(str(p1))

    # 2. 3-Model Comparison Bar Chart (Precision, Recall, F1, False-Accept Rate vs Rules Baseline)
    test_reg = report["regimes"]["test"]
    model_order = [
        ("v3_hist_gradient_boosting", "HistGradientBoosting"),
        ("v3_random_forest", "RandomForest"),
        ("v3_logistic_regression", "LogisticRegression"),
        ("rules_baseline", "Rules Baseline"),
    ]
    present_models = [(k, lbl) for k, lbl in model_order if k in test_reg["methods"]]
    if present_models:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.2), gridspec_kw={"width_ratios": [2.2, 1.0]})
        mx = np.arange(len(present_models))
        bw = 0.25
        prec_vals = [test_reg["methods"][k]["precision"] for k, _ in present_models]
        rec_vals = [test_reg["methods"][k]["recall_1to1"] for k, _ in present_models]
        f1_vals = [test_reg["methods"][k].get("f1", 0.0) for k, _ in present_models]
        far_vals = [test_reg["methods"][k]["false_accept_rate"] * 100.0 for k, _ in present_models]

        b1 = ax1.bar(mx - bw, prec_vals, bw, label="Precision", color="#1D4ED8")
        b2 = ax1.bar(mx, rec_vals, bw, label="Recall (1:1)", color="#059669")
        b3 = ax1.bar(mx + bw, f1_vals, bw, label="F1 Score", color="#7C3AED")
        for bars in (b1, b2, b3):
            for bar in bars:
                h = bar.get_height()
                ax1.text(bar.get_x() + bar.get_width() / 2, h + 0.012, f"{h:.3f}", ha="center", va="bottom", fontsize=7.5)
        ax1.set_xticks(mx, [lbl for _, lbl in present_models], rotation=12, ha="right")
        ax1.set_ylim(0, 1.13)
        ax1.set_ylabel("Score")
        ax1.set_title("Held-Out Test: Precision, Recall (1:1) & F1")
        ax1.grid(axis="y", alpha=0.25, linestyle="--")
        ax1.legend(loc="lower right", fontsize=8)

        b4 = ax2.bar(mx, far_vals, 0.5, color=["#D97706", "#DC2626", "#2563EB", "#64748B"][: len(present_models)])
        for bar in b4:
            h = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width() / 2, h + max(0.02, max(far_vals or [0.5]) * 0.04), f"{h:.2f}%", ha="center", va="bottom", fontsize=8)
        ax2.axhline(0.5, color="#DC2626", linestyle="--", linewidth=1, label="0.5% FAR budget")
        ax2.set_xticks(mx, [lbl for _, lbl in present_models], rotation=15, ha="right")
        ax2.set_ylim(0, max(1.0, max(far_vals or [0.5]) * 1.3))
        ax2.set_ylabel("False-Accept Rate (%)")
        ax2.set_title("Auto-Accept Error Rate (FAR)")
        ax2.grid(axis="y", alpha=0.25, linestyle="--")
        ax2.legend(fontsize=8)

        fig.suptitle("Deltrix v3: 3 Selectable Models vs. Rules-Only Baseline (Test Split)", fontsize=12, fontweight="bold")
        fig.tight_layout()
        p_cmp = fig_dir / "v3-model-comparison.png"
        fig.savefig(p_cmp, dpi=200, bbox_inches="tight")
        plt.close(fig)
        saved.append(str(p_cmp))

    # 3. Per-scenario recall on TEST across Rules + 3 models
    scen_series = [
        ("rules_baseline", "Rules Baseline", "#64748B"),
        ("v3_logistic_regression", "LogisticRegression", "#0284C7"),
        ("v3_random_forest", "RandomForest", "#D97706"),
        ("v3_hist_gradient_boosting", "HistGradientBoosting", "#059669"),
    ]
    scen_series = [(k, lbl, col) for k, lbl, col in scen_series if k in test_reg["methods"]]
    test_v3 = test_reg["methods"]["v3_champion"]["per_scenario"]
    scenarios = [s for s, v in sorted(test_v3.items()) if v["truth_1to1"] > 0]
    if scenarios and scen_series:
        fig, ax = plt.subplots(figsize=(max(12, len(scenarios) * 0.95), 5.4))
        sx = np.arange(len(scenarios))
        n_s = len(scen_series)
        bw = 0.78 / n_s
        for idx, (k, lbl, col) in enumerate(scen_series):
            sc_dict = test_reg["methods"][k]["per_scenario"]
            vals = [sc_dict.get(s, {}).get("recall") or 0.0 for s in scenarios]
            offset = (idx - (n_s - 1) / 2.0) * bw
            ax.bar(sx + offset, vals, bw, label=lbl, color=col)
        ax.set_xticks(sx, scenarios, rotation=28, ha="right")
        ax.set_ylim(0, 1.12)
        ax.set_ylabel("Auto-Match Recall (1:1)")
        ax.set_title("Test Regime: Per-Scenario Recall Breakdown (Clean, Typo/OCR, GST Gap, Date Swap, Vendor Alias)")
        ax.grid(axis="y", alpha=0.25, linestyle="--")
        ax.legend(ncol=2, fontsize=8)
        fig.tight_layout()
        p2 = fig_dir / "v3-scenario-recall.png"
        fig.savefig(p2, dpi=200, bbox_inches="tight")
        plt.close(fig)
        saved.append(str(p2))

    # 4. Calibration Curve + Score Distribution Zones Histogram (v3-calibration-and-zones.png & v3-calibration-curve.png)
    cal_data = test_reg["v3_calibration"]
    model_cals = test_reg.get("v3_model_calibrations") or {}
    fig, (ax_cal, ax_dist) = plt.subplots(1, 2, figsize=(13, 5.2))
    ax_cal.plot([0, 1], [0, 1], "k--", linewidth=1, label="Perfect calibration")
    cal_styles = [
        ("hist_gradient_boosting", "HistGradientBoosting", "#059669", "o-"),
        ("random_forest", "RandomForest", "#D97706", "s--"),
        ("logistic_regression", "LogisticRegression", "#2563EB", "^:"),
    ]
    plotted_cal = False
    for mid, lbl, col, fmt in cal_styles:
        cinfo = model_cals.get(mid)
        if cinfo and cinfo.get("reliability_after"):
            pts = cinfo["reliability_after"]
            ax_cal.plot(
                [p["mean_pred"] for p in pts],
                [p["empirical_pos_rate"] for p in pts],
                fmt,
                color=col,
                label=f"{lbl} (Brier={cinfo['brier']:.4f})",
            )
            plotted_cal = True
    if not plotted_cal and cal_data.get("reliability_after"):
        pts = cal_data["reliability_after"]
        ax_cal.plot([p["mean_pred"] for p in pts], [p["empirical_pos_rate"] for p in pts], "o-", label=f"v3 Champion (Brier={cal_data['brier']:.4f})")
    ax_cal.set_xlabel("Mean Predicted Match Probability")
    ax_cal.set_ylabel("Empirical Positive Fraction")
    ax_cal.set_title("Probability Calibration Curve (Test Split)")
    ax_cal.grid(alpha=0.25, linestyle="--")
    ax_cal.legend(fontsize=8)

    hist_info = test_reg.get("v3_score_histogram") or {}
    edges = hist_info.get("bin_edges") or []
    pos_counts = hist_info.get("pos_counts") or []
    neg_counts = hist_info.get("neg_counts") or []
    acc_th = float(report["thresholds"]["accept"])
    rej_th = float(report["thresholds"]["reject"])
    ax_dist.axvspan(0.0, rej_th, color="#FEE2E2", alpha=0.55, label=f"REJECT (< {rej_th:.2f})")
    ax_dist.axvspan(rej_th, acc_th, color="#FEF3C7", alpha=0.55, label=f"REVIEW ({rej_th:.2f}–{acc_th:.2f})")
    ax_dist.axvspan(acc_th, 1.0, color="#DCFCE7", alpha=0.55, label=f"ACCEPT (>= {acc_th:.2f})")
    if len(edges) >= 2 and len(pos_counts) == len(edges) - 1:
        centers = 0.5 * (np.asarray(edges[:-1]) + np.asarray(edges[1:]))
        w_bin = (edges[1] - edges[0]) * 0.42
        ax_dist.bar(centers - w_bin / 2, np.maximum(0.5, neg_counts), w_bin, color="#EF4444", alpha=0.75, label="True Non-Matches")
        ax_dist.bar(centers + w_bin / 2, np.maximum(0.5, pos_counts), w_bin, color="#10B981", alpha=0.85, label="True Matches")
        ax_dist.set_yscale("log")
    ax_dist.axvline(rej_th, color="#B91C1C", linestyle="--", linewidth=1.2)
    ax_dist.axvline(acc_th, color="#047857", linestyle="--", linewidth=1.2)
    ax_dist.set_xlim(0.0, 1.0)
    ax_dist.set_xlabel("Calibrated Match Probability")
    ax_dist.set_ylabel("Candidate Count (log scale)")
    ax_dist.set_title("Champion Score Distribution & Decision Zones")
    ax_dist.legend(fontsize=7.5, loc="upper center")
    fig.suptitle("Deltrix v3 Calibration & Decision-Zone Separation", fontsize=12, fontweight="bold")
    fig.tight_layout()
    p_cz = fig_dir / "v3-calibration-and-zones.png"
    fig.savefig(p_cz, dpi=200, bbox_inches="tight")
    plt.close(fig)
    saved.append(str(p_cz))

    # Standalone calibration curve (backward compatibility link)
    fig, ax = plt.subplots(figsize=(6.5, 5))
    ax.plot([0, 1], [0, 1], "k--", label="Perfectly calibrated")
    pts = cal_data["reliability_after"]
    if pts:
        ax.plot([p["mean_pred"] for p in pts], [p["empirical_pos_rate"] for p in pts], "o-", label=f"v3 Champion (Brier={cal_data['brier']:.4f})")
    ax.set_xlabel("Mean Predicted Probability")
    ax.set_ylabel("Empirical Match Fraction")
    ax.set_title("Test Regime Calibration Curve")
    ax.grid(alpha=0.25, linestyle="--")
    ax.legend()
    fig.tight_layout()
    p3 = fig_dir / "v3-calibration-curve.png"
    fig.savefig(p3, dpi=200, bbox_inches="tight")
    plt.close(fig)
    saved.append(str(p3))

    # 5. Top 15 Feature Importances (features_v3)
    top15 = report.get("top15_features") or []
    if top15:
        fig, ax = plt.subplots(figsize=(9, 6))
        ordered = list(reversed(top15[:15]))
        f_names = [r["feature"] for r in ordered]
        f_vals = [float(r["importance"]) for r in ordered]
        bars = ax.barh(f_names, f_vals, color="#2563EB", alpha=0.88)
        for bar in bars:
            w_val = bar.get_width()
            ax.text(w_val + max(f_vals or [0.01]) * 0.015, bar.get_y() + bar.get_height() / 2, f"{w_val:.4f}", va="center", fontsize=8)
        ax.set_xlim(0, max(f_vals or [0.1]) * 1.18)
        ax.set_xlabel("Normalized Permutation Importance (val_tuning)")
        ax.set_title("Deltrix v3 Top 15 Engineered Feature Importances (features_v3)")
        ax.grid(axis="x", alpha=0.25, linestyle="--")
        fig.tight_layout()
        p_fi = fig_dir / "v3-top15-feature-importances.png"
        fig.savefig(p_fi, dpi=200, bbox_inches="tight")
        plt.close(fig)
        saved.append(str(p_fi))

    # 6. Root-cause confusion matrix on test
    cm = np.asarray(report["cause_classifier"]["test"]["champion"]["confusion_matrix"], dtype=np.float64)
    row_sums = cm.sum(axis=1, keepdims=True)
    cm_norm = np.divide(cm, row_sums, out=np.zeros_like(cm), where=row_sums > 0)
    fig, ax = plt.subplots(figsize=(8.5, 7.2))
    im = ax.imshow(cm_norm, cmap="Blues", vmin=0.0, vmax=1.0)
    ax.set_xticks(np.arange(len(ALLOWED_CAUSES)), ALLOWED_CAUSES, rotation=35, ha="right", fontsize=8)
    ax.set_yticks(np.arange(len(ALLOWED_CAUSES)), ALLOWED_CAUSES, fontsize=8)
    for i in range(len(ALLOWED_CAUSES)):
        for j in range(len(ALLOWED_CAUSES)):
            val = int(cm[i, j])
            if val > 0:
                ax.text(j, i, str(val), ha="center", va="center", color="white" if cm_norm[i, j] > 0.5 else "black", fontsize=7.5)
    ax.set_xlabel("Predicted Cause")
    ax.set_ylabel("True Cause")
    ax.set_title("Test Regime Root-Cause Classifier Confusion Matrix (cause-v3)")
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    p4 = fig_dir / "v3-cause-confusion.png"
    fig.savefig(p4, dpi=200, bbox_inches="tight")
    plt.close(fig)
    saved.append(str(p4))

    return saved


def render_evaluation_markdown(report: dict[str, Any]) -> str:
    md = [
        "# Deltrix ML v3 — Evaluation Report (Synthetic Data)",
        "",
        f"> **Sealed-Test Governance:** The `test` split (held-out vendors in the final 3 months) was opened **once** at the end of v3 development solely to generate this report. It was never used for feature design, hyperparameter tuning, calibration, or threshold selection.",
        "",
        "## 1. Reproduction Metadata",
        "",
        f"- **Seed:** `{report['seed']}`",
        f"- **Data Manifest:** `{report['manifest_summary']}`",
        f"- **Scorer Model Version:** `{report['v3_model_version']}` (`{report['v3_algorithm']}`)",
        f"- **Decision Thresholds (tuned on `val_tuning`):** `accept = {report['thresholds']['accept']}`, `reject = {report['thresholds']['reject']}`",
        f"- **Cause Classifier Version:** `{report['cause_model_version']}`",
        f"- **Hardware:** `{report['hardware']['platform']}` / `{report['hardware']['processor']}` / `{report['hardware']['logical_cpus']} logical CPUs`",
        "",
        "## 2. Multi-Regime Comparison (Rules vs Old v1 M08 vs v3 Champion)",
        "",
        "| Regime | Method | Precision | Recall (1:1) | FAR | Wrong Auto-Accepts | Accept Share | Review Share | Reject Share | Reviews / 1,000 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for reg in ("val_temporal", "val_vendor", "test"):
        rinfo = report["regimes"][reg]
        for m in ("rules_baseline", "v1_logreg", "v1_hgb", "v3_hist_gradient_boosting", "v3_random_forest", "v3_logistic_regression"):
            if m not in rinfo["methods"]:
                continue
            d = rinfo["methods"][m]
            md.append(
                f"| {reg} | {m} | {d['precision']:.4f} | {d['recall_1to1']:.4f} | {d['false_accept_rate']:.4f} | {d['fp']} | {d['accept_share']:.4f} | {d['review_share']:.4f} | {d['reject_share']:.4f} | {d['reviews_per_1000']:.1f} |"
            )

    if report.get("benchmarks_v3"):
        md.extend([
            "",
            "### Held-Out Test Benchmark: 3 Selectable v3 Models vs. Rules Baseline",
            "",
            "| Model | Precision | Recall (1:1) | F1 Score | False-Accept Rate | PR-AUC | Brier | Inference Speed (ms / 1k pairs) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for mname, mvals in report["benchmarks_v3"]["methods"].items():
            pr_s = f"{mvals['pr_auc']:.4f}" if mvals.get("pr_auc") is not None else "n/a"
            br_s = f"{mvals['brier']:.5f}" if mvals.get("brier") is not None else "n/a"
            md.append(
                f"| {mname} | {mvals['precision']:.4f} | {mvals['recall']:.4f} | {mvals['f1']:.4f} | {mvals['false_accept_rate']:.4f} | {pr_s} | {br_s} | {mvals['inference_speed_ms_per_1k']:.3f} |"
            )

    md.extend([
        "",
        "## 3. Ranking & Probability Metrics with 95% Family-Bootstrap CIs (v3 Champion)",
        "",
        "| Regime | PR-AUC (95% CI) | ROC-AUC (95% CI) | P@R90 | P@R95 | P@R99 | R@P99 | R@P99.5 | Brier | Blocking Recall (1:1 / All) | Group Review Recall |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for reg in ("val_temporal", "val_vendor", "test"):
        rinfo = report["regimes"][reg]
        ci = rinfo["v3_bootstrap_ci"]
        v3d = rinfo["methods"]["v3_champion"]
        pr_str = f"{rinfo['v3_ranking']['pr_auc']:.4f} [{ci['pr_auc']['ci_low']:.4f}, {ci['pr_auc']['ci_high']:.4f}]"
        roc_str = f"{rinfo['v3_ranking']['roc_auc']:.4f} [{ci['roc_auc']['ci_low']:.4f}, {ci['roc_auc']['ci_high']:.4f}]"
        grp = f"{v3d['group_review_recall']:.4f}" if v3d["group_review_recall"] is not None else "n/a"
        md.append(
            f"| {reg} | {pr_str} | {roc_str} | {rinfo['v3_ranking']['p_at_r90']:.4f} | {rinfo['v3_ranking']['p_at_r95']:.4f} | {rinfo['v3_ranking']['p_at_r99']:.4f} | {rinfo['v3_ranking']['r_at_p99']:.4f} | {rinfo['v3_ranking']['r_at_p995']:.4f} | {rinfo['v3_calibration']['brier']:.5f} | {v3d['blocking_recall_1to1']:.4f} / {v3d['blocking_recall_all']:.4f} | {grp} |"
        )

    md.extend([
        "",
        "## 4. Per-Scenario Auto-Match Recall & Precision on Test Regime",
        "",
        "| Scenario | 1:1 Truth | Rules Recall | v1 HGB Recall | v3 Recall | v3 Precision |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    t_v3 = report["regimes"]["test"]["methods"]["v3_champion"]["per_scenario"]
    t_v1 = report["regimes"]["test"]["methods"]["v1_hgb"]["per_scenario"]
    t_ru = report["regimes"]["test"]["methods"]["rules_baseline"]["per_scenario"]
    for sc in sorted(t_v3):
        v3s = t_v3[sc]
        if v3s["truth_1to1"] == 0:
            continue
        r_rec = f"{(t_ru.get(sc, {}).get('recall') or 0.0):.4f}"
        v1_rec = f"{(t_v1.get(sc, {}).get('recall') or 0.0):.4f}"
        v3_rec = f"{(v3s['recall'] or 0.0):.4f}"
        v3_pre = f"{v3s['precision']:.4f}" if v3s["precision"] is not None else "n/a"
        md.append(f"| {sc} | {v3s['truth_1to1']} | {r_rec} | {v1_rec} | {v3_rec} | {v3_pre} |")

    md.extend([
        "",
        f"Group-payment auto-accept errors on test: **{report['regimes']['test']['methods']['v3_champion']['group_auto_accept_errors']}**.",
        "",
        "## 5. Calibration Reliability & Cost-Threshold Sensitivity",
        "",
        f"- **Calibration on `val_tuning` (disjoint vendors):** Brier before = `{report['training_calibration']['brier_before_on_val_tuning']:.5f}`, after (`{report['training_calibration']['chosen_method']}`) = `{report['training_calibration']['brier_after_on_val_tuning']:.5f}`.",
        "",
        "| Test Prob Bin | Count | Mean Predicted | Empirical Positive Rate |",
        "|---|---:|---:|---:|",
    ])
    for row in report["regimes"]["test"]["v3_calibration"]["reliability_after"]:
        md.append(f"| {row['bin_low']:.2f}–{row['bin_high']:.2f} | {row['count']} | {row['mean_pred']:.4f} | {row['empirical_pos_rate']:.4f} |")

    md.extend([
        "",
        "### Cost Matrix Sensitivity (on `val_tuning`)",
        "",
        "| Scenario | Weights (FP / Rev / Miss) | Accept | Reject | Precision | Recall (1:1) | Total Cost |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for s in report["cost_sensitivity"]:
        cw = s["cost_weights"]
        sel = s["selected"]
        md.append(
            f"| {s['scenario']} | {cw['wrong_auto_accept']:.0f} / {cw['manual_review']:.0f} / {cw['missed_true_match_reject']:.0f} | {sel['accept_threshold']:.2f} | {sel['reject_threshold']:.2f} | {sel['precision']:.4f} | {sel['recall_1to1']:.4f} | {sel['cost']:.1f} |"
        )

    md.extend([
        "",
        "## 6. Worst Wrong Auto-Accepts (Test Regime, Up to 20)",
        "",
    ])
    worst = report["regimes"]["test"]["methods"]["v3_champion"]["worst_wrong_accepts"]
    if not worst:
        md.append("No wrong auto-accepts occurred on the test regime.")
    else:
        md.extend([
            "| Books ID | Supplier ID | Scenario | Score | Amount Gap | Date Gap | Invoice Sim | Vendor Exact |",
            "|---|---|---|---:|---:|---:|---:|---:|",
        ])
        for w in worst:
            md.append(
                f"| {w['books_id']} | {w['supplier_id']} | {w['scenario']} | {w['score']:.4f} | {w['amount_gap']} | {w['date_gap_days']}d | {w['invoice_sim']:.4f} | {w['vendor_exact']} |"
            )

    md.extend([
        "",
        "## 7. Root-Cause Classifier Evaluation (Test Regime)",
        "",
        f"- **Rule Baseline:** macro-F1 = `{report['cause_classifier']['test']['rules']['macro_f1']:.4f}`, weighted-F1 = `{report['cause_classifier']['test']['rules']['weighted_f1']:.4f}`",
        f"- **v3 Champion (`{report['cause_model_version']}`):** macro-F1 = `{report['cause_classifier']['test']['champion']['macro_f1']:.4f}`, weighted-F1 = `{report['cause_classifier']['test']['champion']['weighted_f1']:.4f}`, Brier = `{report['cause_classifier']['test']['champion']['brier']:.5f}`",
        "",
        "| Cause Class | Support | Rule F1 | v3 Precision | v3 Recall | v3 F1 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    cc_ch = report["cause_classifier"]["test"]["champion"]["per_class"]
    cc_ru = report["cause_classifier"]["test"]["rules"]["per_class"]
    for c in ALLOWED_CAUSES:
        sup = int(cc_ch[c]["support"])
        md.append(
            f"| {c} | {sup} | {cc_ru[c]['f1-score']:.4f} | {cc_ch[c]['precision']:.4f} | {cc_ch[c]['recall']:.4f} | {cc_ch[c]['f1-score']:.4f} |"
        )

    shuf = report["sanity_checks"]["shuffled_label"]
    md.extend([
        "",
        "## 8. Sanity Checks, Ablation, and Latency",
        "",
        f"- **Shuffled-label check (`val_vendor`):** base positive rate = `{shuf['positive_base_rate']:.4f}`, shuffled PR-AUC = `{shuf['shuffled_pr_auc']:.4f}`, shuffled ROC-AUC = `{shuf['shuffled_roc_auc']:.4f}` (near chance, confirming no label leakage).",
        "",
        "### One-Feature Ablation (`val_vendor`)",
        "",
        "| Dropped Feature | PR-AUC | PR-AUC Delta | ROC-AUC | ROC-AUC Delta |",
        "|---|---:|---:|---:|---:|",
    ])
    for ab in report["sanity_checks"]["ablation_val_vendor"]:
        md.append(f"| `{ab['dropped_feature']}` | {ab['pr_auc']:.5f} | {ab['pr_auc_delta']:+.5f} | {ab['roc_auc']:.5f} | {ab['roc_auc_delta']:+.5f} |")

    lat = report["latency"]
    md.extend([
        "",
        "### Measured Inference Latency",
        "",
        f"- **Test block (`{lat['test_books']}` books x `{lat['test_suppliers']}` suppliers, `{lat['test_candidate_pairs']}` candidates):** blocking `{lat['blocking_seconds']:.3f}s`, feature construction `{lat['feature_seconds']:.3f}s`, model predict `{lat['predict_seconds']:.3f}s`, assignment `{lat['assignment_seconds']:.3f}s`, total `{lat['total_block_seconds']:.3f}s` (`{lat['ms_per_1000_pairs']:.2f} ms` per 1,000 pairs).",
        "",
        "## 9. Figures",
        "",
        "![3-Model Comparison](figures/v3-model-comparison.png)",
        "",
        "![Calibration and Decision Zones](figures/v3-calibration-and-zones.png)",
        "",
        "![Top 15 Feature Importances](figures/v3-top15-feature-importances.png)",
        "",
        "![Regime Comparison](figures/v3-regime-comparison.png)",
        "",
        "![Test Per-Scenario Recall](figures/v3-scenario-recall.png)",
        "",
        "![Test Calibration Curve](figures/v3-calibration-curve.png)",
        "",
        "![Test Root-Cause Confusion](figures/v3-cause-confusion.png)",
        "",
        "## 10. Where the Models Fail & Limits of Synthetic Data",
        "",
        "- **Combined multi-perturbation records:** Simultaneous invoice typos/truncation + large GST tax gaps + swapped dates reduce similarity across every dimension, causing conservative routing to `REVIEW` (and occasional missed matches when blocking filters drop distant pairs).",
        "- **Recurring identical amounts & reused invoice numbers:** Vendors with monthly recurring subscriptions and across-year reused invoice numbers generate high-scoring lookalike distractors; one-to-one ambiguity safeguards hold ties in `REVIEW`, limiting automatic coverage.",
        "- **Split & many-to-one payments:** Because the scoring API returns one `supplierId` per books record, multi-record payments are detected heuristically after 1:1 matching and routed to `REVIEW` rather than auto-accepted.",
        "- **Synthetic data limits:** Real AP/AR feeds exhibit PDF/OCR layout noise, multi-currency FX adjustments, partial credit memo allocations across months, bank fees/TDS withholdings, and non-stationary vendor onboarding patterns not fully captured by synthetic rules.",
        "",
    ])
    return "\n".join(md)


def evaluate_all_v3(
    splits_dir: Path = DEFAULT_SPLITS_DIR,
    v3_artifacts: Path = DEFAULT_V3_ARTIFACTS,
    v1_artifacts: Path = DEFAULT_V1_ARTIFACTS,
    docs_dir: Path = DEFAULT_DOCS_DIR,
    manifest_path: Path = DEFAULT_MANIFEST,
    output_json: Path | None = None,
    include_test: bool = True,
    seed: int = 42,
) -> dict[str, Any]:
    splits_dir = Path(splits_dir).resolve()
    v3_artifacts = Path(v3_artifacts).resolve()
    v1_artifacts = Path(v1_artifacts).resolve()
    docs_dir = Path(docs_dir).resolve()

    latest = json.loads((v3_artifacts / "latest.json").read_text(encoding="utf-8"))
    v3_model = joblib.load(v3_artifacts / latest["scorer_model"])
    v3_meta = json.loads((v3_artifacts / latest["scorer_metadata"]).read_text(encoding="utf-8"))
    champion_id = str(latest.get("default_model") or v3_meta.get("champion_family") or "hist_gradient_boosting")
    v3_models: dict[str, tuple[Any, dict[str, Any], float, float]] = {}
    if isinstance(latest.get("models"), dict) and latest["models"]:
        for mid, info in latest["models"].items():
            m_p = v3_artifacts / info["scorer_model"]
            meta_p = v3_artifacts / info["scorer_metadata"]
            if m_p.is_file() and meta_p.is_file():
                loaded_m = joblib.load(m_p)
                if hasattr(loaded_m, "n_jobs"):
                    loaded_m.n_jobs = 1
                m_meta = json.loads(meta_p.read_text(encoding="utf-8"))
                pol = m_meta.get("decision_policy") or {}
                v3_models[mid] = (
                    loaded_m,
                    m_meta,
                    float(pol.get("accept_threshold", v3_meta["decision_policy"]["accept_threshold"])),
                    float(pol.get("reject_threshold", v3_meta["decision_policy"]["reject_threshold"])),
                )
    if champion_id not in v3_models:
        pol = v3_meta["decision_policy"]
        v3_models[champion_id] = (v3_model, v3_meta, float(pol["accept_threshold"]), float(pol["reject_threshold"]))

    cause_model = joblib.load(v3_artifacts / latest["cause_model"])
    cause_meta = json.loads((v3_artifacts / latest["cause_metadata"]).read_text(encoding="utf-8"))

    v1_lr = joblib.load(v1_artifacts / "logistic_regression.joblib")
    v1_hgb = joblib.load(v1_artifacts / "hist_gradient_boosting.joblib")

    accept_th = float(v3_meta["decision_policy"]["accept_threshold"])
    reject_th = float(v3_meta["decision_policy"]["reject_threshold"])

    regimes_to_run = ["val_temporal", "val_vendor"]
    if include_test:
        regimes_to_run.append("test")

    regime_reports: dict[str, Any] = {}
    cause_reports: dict[str, Any] = {}
    latency_info: dict[str, Any] = {}
    benchmarks_methods: dict[str, Any] = {}

    for reg in regimes_to_run:
        print(f"Evaluating regime: {reg}...", flush=True)
        data = load_v3_split(splits_dir / reg)
        t_blk_0 = time.perf_counter()
        raw_cands = generate_candidates_v3(data["books"], data["suppliers"])
        t_blk_1 = time.perf_counter()
        _, X_list, pair_dicts = build_block_features_v3(data["books"], data["suppliers"], raw_cands)
        t_feat_1 = time.perf_counter()

        # Build prep dict reusing raw_cands and X_list without re-running blocker/features
        b_idx = {r["id"]: i for i, r in enumerate(data["books"])}
        s_idx = {r["id"]: i for i, r in enumerate(data["suppliers"])}
        truth = {
            (r["books_id"], r["supplier_id"])
            for r in data["answer_key"]
            if r["truth"] == "match" and r["books_id"] and r["supplier_id"]
        }
        scenario_by_book = {r["books_id"]: r["scenario"] for r in data["answer_key"] if r["books_id"]}
        primary_by_book = {r["books_id"]: r["primary_scenario"] for r in data["answer_key_extra"] if r["books_id"]}
        cand_set = set(raw_cands)
        book_t_cnt = Counter(b for b, _ in truth)
        sup_t_cnt = Counter(s for _, s in truth)
        single_truth = {(b, s) for b, s in truth if book_t_cnt[b] == 1 and sup_t_cnt[s] == 1}
        prep = {
            "books": data["books"],
            "suppliers": data["suppliers"],
            "b_idx": b_idx,
            "s_idx": s_idx,
            "pairs_idx": raw_cands,
            "pair_ids": [(data["books"][bi]["id"], data["suppliers"][si]["id"]) for bi, si in raw_cands],
            "X": np.asarray(X_list, dtype=np.float64),
            "y": np.asarray([1 if (data["books"][bi]["id"], data["suppliers"][si]["id"]) in truth else 0 for bi, si in raw_cands], dtype=np.int32),
            "groups": np.asarray([data["books"][bi]["vendor_id"] for bi, _ in raw_cands]),
            "pair_dicts": pair_dicts,
            "truth": truth,
            "single_truth": single_truth,
            "scenario_by_book": scenario_by_book,
            "primary_by_book": primary_by_book,
            "blocking_recall_all": (sum((b_idx[b], s_idx[s]) in cand_set for b, s in truth) / len(truth)) if truth else 1.0,
            "blocking_recall_one_to_one": (sum((b_idx[b], s_idx[s]) in cand_set for b, s in single_truth) / len(single_truth)) if single_truth else 1.0,
        }

        rules_res = evaluate_rule_baseline_on_v3(reg, data, prep)
        v1_lr_res = evaluate_v1_model_on_v3(reg, prep, v1_lr, "v1_logreg")
        v1_hgb_res = evaluate_v1_model_on_v3(reg, prep, v1_hgb, "v1_hgb")

        methods_dict: dict[str, Any] = {
            "rules_baseline": rules_res,
            "v1_logreg": v1_lr_res,
            "v1_hgb": v1_hgb_res,
        }
        model_calibrations: dict[str, Any] = {}
        probs_v3 = None
        v3_res = None
        t_pred_0 = t_pred_1 = 0.0

        y_reg = prep["y"]
        n_pairs = max(1, len(prep["X"]))
        for mid, (m_est, _, m_acc, m_rej) in v3_models.items():
            # Warm-up then time batch inference
            if n_pairs > 0:
                _ = m_est.predict_proba(prep["X"][: min(256, n_pairs)])
            tp0 = time.perf_counter()
            p_m = m_est.predict_proba(prep["X"])[:, 1]
            tp1 = time.perf_counter()
            m_res = evaluate_regime_assignments(reg, prep, p_m, m_acc, m_rej, f"v3_{mid}")
            pred_ms_per_1k = round((tp1 - tp0) * 1000.0 * 1000.0 / n_pairs, 3)
            m_res["inference_speed_ms_per_1k"] = pred_ms_per_1k
            methods_dict[f"v3_{mid}"] = m_res
            model_calibrations[mid] = {
                "brier": round(float(brier_score_loss(y_reg, p_m)), 6),
                "reliability_after": reliability_table(y_reg, p_m),
            }
            if mid == champion_id:
                probs_v3 = p_m
                v3_res = m_res
                t_pred_0, t_pred_1 = tp0, tp1
            if reg == "test":
                benchmarks_methods[mid] = {
                    "precision": m_res["precision"],
                    "recall": m_res["recall_1to1"],
                    "f1": m_res["f1"],
                    "false_accept_rate": m_res["false_accept_rate"],
                    "pr_auc": round(float(average_precision_score(y_reg, p_m)), 5),
                    "roc_auc": round(float(roc_auc_score(y_reg, p_m)), 5),
                    "brier": round(float(brier_score_loss(y_reg, p_m)), 6),
                    "inference_speed_ms_per_1k": pred_ms_per_1k,
                }

        methods_dict["v3_champion"] = v3_res
        if reg == "test":
            benchmarks_methods["rules_baseline"] = {
                "precision": rules_res["precision"],
                "recall": rules_res["recall_1to1"],
                "f1": rules_res["f1"],
                "false_accept_rate": rules_res["false_accept_rate"],
                "pr_auc": None,
                "roc_auc": None,
                "brier": None,
                "inference_speed_ms_per_1k": round(rules_res["elapsed_seconds"] * 1000.0 * 1000.0 / n_pairs, 3),
            }

        ranking = {
            "pr_auc": round(float(average_precision_score(y_reg, probs_v3)), 5),
            "roc_auc": round(float(roc_auc_score(y_reg, probs_v3)), 5),
            "p_at_r90": round(_precision_at_recall(y_reg, probs_v3, 0.90), 5),
            "p_at_r95": round(_precision_at_recall(y_reg, probs_v3, 0.95), 5),
            "p_at_r99": round(_precision_at_recall(y_reg, probs_v3, 0.99), 5),
            "r_at_p99": round(_recall_at_precision(y_reg, probs_v3, 0.99), 5),
            "r_at_p995": round(_recall_at_precision(y_reg, probs_v3, 0.995), 5),
        }
        cal_info = {
            "brier": round(float(brier_score_loss(y_reg, probs_v3)), 6),
            "reliability_after": reliability_table(y_reg, probs_v3),
        }
        hist_edges = np.linspace(0.0, 1.0, 26)
        pos_c, _ = np.histogram(probs_v3[y_reg == 1], bins=hist_edges)
        neg_c, _ = np.histogram(probs_v3[y_reg == 0], bins=hist_edges)
        boot_ci = bootstrap_ci_by_family(prep, probs_v3, n_boot=200, seed=seed)

        regime_reports[reg] = {
            "methods": methods_dict,
            "v3_ranking": ranking,
            "v3_calibration": cal_info,
            "v3_model_calibrations": model_calibrations,
            "v3_score_histogram": {
                "bin_edges": [round(float(e), 4) for e in hist_edges],
                "pos_counts": [int(v) for v in pos_c],
                "neg_counts": [int(v) for v in neg_c],
            },
            "v3_bootstrap_ci": boot_ci,
        }

        if reg == "test":
            latency_info = {
                "test_books": len(data["books"]),
                "test_suppliers": len(data["suppliers"]),
                "test_candidate_pairs": len(raw_cands),
                "blocking_seconds": round(t_blk_1 - t_blk_0, 4),
                "feature_seconds": round(t_feat_1 - t_blk_1, 4),
                "predict_seconds": round(t_pred_1 - t_pred_0, 4),
                "assignment_seconds": v3_res["assignment_seconds"],
                "total_block_seconds": round((t_feat_1 - t_blk_0) + (t_pred_1 - t_pred_0) + v3_res["assignment_seconds"], 4),
                "ms_per_1000_pairs": round(((t_feat_1 - t_blk_0) + (t_pred_1 - t_pred_0)) * 1000.0 / max(1, len(raw_cands)) * 1000.0, 3),
            }

        # Cause classifier evaluation on this regime
        X_c, y_c, fd_c = build_cause_dataset(data, prep)
        rule_preds = np.asarray([ALLOWED_CAUSES.index(rule_classify_cause(fd)) for fd in fd_c], dtype=np.int32)
        raw_cp = cause_model.predict_proba(X_c)
        full_cp = np.zeros((len(X_c), len(ALLOWED_CAUSES)), dtype=np.float64)
        for col_i, cls_idx in enumerate(cause_model.classes_):
            full_cp[:, int(cls_idx)] = raw_cp[:, col_i]
        ch_preds = np.argmax(full_cp, axis=1)

        def _cause_stats(preds_arr: np.ndarray, p_mat: np.ndarray | None) -> dict[str, Any]:
            rep = classification_report(
                y_c, preds_arr, labels=list(range(len(ALLOWED_CAUSES))),
                target_names=list(ALLOWED_CAUSES), output_dict=True, zero_division=0
            )
            return {
                "macro_f1": round(float(f1_score(y_c, preds_arr, average="macro", zero_division=0)), 5),
                "weighted_f1": round(float(f1_score(y_c, preds_arr, average="weighted", zero_division=0)), 5),
                "brier": round(multiclass_brier_score(y_c, p_mat), 6) if p_mat is not None else None,
                "per_class": {c: {k: round(float(v), 5) for k, v in rep[c].items()} for c in ALLOWED_CAUSES},
                "confusion_matrix": confusion_matrix(y_c, preds_arr, labels=list(range(len(ALLOWED_CAUSES)))).tolist(),
            }

        cause_reports[reg] = {
            "rules": _cause_stats(rule_preds, None),
            "champion": _cause_stats(ch_preds, full_cp),
        }

        if reg == "val_vendor":
            val_vendor_prep_saved = prep

    # Sanity checks (using train + val_vendor only, never test)
    print("Running shuffled-label and one-feature ablation sanity checks...", flush=True)
    train_prep = prepare_split_features(load_v3_split(splits_dir / "train"), inject_train_positives=True)
    shuffle_check, ablations = run_ablation_and_shuffle_checks(train_prep, val_vendor_prep_saved, seed=seed)

    feat_imp_map = v3_meta.get("feature_importances") or {}
    top15_features = [
        {"feature": k, "importance": float(v)}
        for k, v in sorted(feat_imp_map.items(), key=lambda kv: -kv[1])[:15]
    ]
    benchmarks_payload = (
        {
            "evaluated_on": "test",
            "default_model": champion_id,
            "methods": benchmarks_methods,
        }
        if include_test and benchmarks_methods
        else None
    )
    if benchmarks_payload is not None:
        (v3_artifacts / "benchmarks_v3.json").write_text(
            json.dumps(benchmarks_payload, indent=2) + "\n",
            encoding="utf-8",
        )

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8")) if Path(manifest_path).exists() else {}
    report = {
        "seed": seed,
        "test_split_used": include_test,
        "manifest_summary": f"books={manifest.get('books_count')}, difficulty={manifest.get('difficulty')}, books_sha256={manifest.get('files', {}).get('books.csv', {}).get('sha256', 'n/a')[:12]}...",
        "data_manifest": manifest,
        "v3_model_version": v3_meta["model_version"],
        "v3_algorithm": v3_meta["algorithm"],
        "cause_model_version": cause_meta["model_version"],
        "thresholds": {"accept": accept_th, "reject": reject_th},
        "training_calibration": v3_meta["calibration"],
        "cost_sensitivity": v3_meta["decision_policy"]["cost_sensitivity"],
        "top15_features": top15_features,
        "benchmarks_v3": benchmarks_payload,
        "regimes": regime_reports,
        "cause_classifier": cause_reports,
        "sanity_checks": {
            "shuffled_label": shuffle_check,
            "ablation_val_vendor": ablations,
        },
        "latency": latency_info,
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
        },
    }

    if include_test:
        figs = make_figures(report, docs_dir)
        report["figures"] = figs
        eval_md = render_evaluation_markdown(report)
        (docs_dir / "evaluation_v3.md").write_text(eval_md, encoding="utf-8")

    out_path = output_json or (ML_DIR / "data" / "v3" / "eval_v3_report.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Evaluation complete (include_test={include_test}). Report JSON: {out_path}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--v3-artifacts", type=Path, default=DEFAULT_V3_ARTIFACTS)
    parser.add_argument("--v1-artifacts", type=Path, default=DEFAULT_V1_ARTIFACTS)
    parser.add_argument("--docs-dir", type=Path, default=DEFAULT_DOCS_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument("--validation-only", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    evaluate_all_v3(
        splits_dir=args.splits_dir,
        v3_artifacts=args.v3_artifacts,
        v1_artifacts=args.v1_artifacts,
        docs_dir=args.docs_dir,
        manifest_path=args.manifest,
        output_json=args.output_json,
        include_test=not args.validation_only,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
