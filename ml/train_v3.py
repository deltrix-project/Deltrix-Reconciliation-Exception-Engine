"""Train, cross-validate, calibrate, and tune Deltrix v3 scorer and root-cause models."""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

import joblib
import numpy as np
import sklearn
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

try:
    from .assign_matches import assign_score_matrix
    from .cause_classifier import (
        ALLOWED_CAUSES,
        CAUSE_FEATURE_NAMES,
        compute_record_context,
        cause_feature_vector,
        build_cause_features,
        map_scenario_to_cause,
        multiclass_brier_score,
        rule_classify_cause,
    )
    from .evaluate_matcher import match_records
    from .features_v3 import (
        FEATURE_NAMES_V3,
        FEATURE_SET_VERSION,
        build_block_features_v3,
        generate_candidates_v3,
    )
    from .group_detector import detect_group_payments
except ImportError:
    from assign_matches import assign_score_matrix
    from cause_classifier import (
        ALLOWED_CAUSES,
        CAUSE_FEATURE_NAMES,
        compute_record_context,
        cause_feature_vector,
        build_cause_features,
        map_scenario_to_cause,
        multiclass_brier_score,
        rule_classify_cause,
    )
    from evaluate_matcher import match_records
    from features_v3 import (
        FEATURE_NAMES_V3,
        FEATURE_SET_VERSION,
        build_block_features_v3,
        generate_candidates_v3,
    )
    from group_detector import detect_group_payments

ML_DIR = Path(__file__).resolve().parent
DEFAULT_SPLITS_DIR = ML_DIR / "data" / "v3" / "splits"
DEFAULT_MANIFEST = ML_DIR / "data" / "v3" / "manifest.json"
DEFAULT_ARTIFACT_DIR = ML_DIR / "artifacts" / "v3"
DEFAULT_COST_MATRIX = ML_DIR / "config" / "cost_matrix.json"


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_v3_split(split_dir: Path) -> dict[str, list[dict[str, str]]]:
    return {
        "books": _read_csv(split_dir / "books.csv"),
        "suppliers": _read_csv(split_dir / "supplier.csv"),
        "answer_key": _read_csv(split_dir / "answer_key.csv"),
        "answer_key_extra": _read_csv(split_dir / "answer_key_extra.csv"),
    }


def _truth_pairs_and_scenarios(data: dict[str, list[dict[str, str]]]) -> tuple[set[tuple[str, str]], dict[str, str], dict[str, str]]:
    truth = {
        (r["books_id"], r["supplier_id"])
        for r in data["answer_key"]
        if r["truth"] == "match" and r["books_id"] and r["supplier_id"]
    }
    scenario_by_book = {}
    for r in data["answer_key"]:
        if r["books_id"]:
            scenario_by_book[r["books_id"]] = r["scenario"]
    primary_by_book = {}
    for r in data["answer_key_extra"]:
        if r["books_id"]:
            primary_by_book[r["books_id"]] = r["primary_scenario"]
    return truth, scenario_by_book, primary_by_book


def prepare_split_features(
    data: dict[str, list[dict[str, str]]],
    inject_train_positives: bool = False,
) -> dict[str, Any]:
    books = data["books"]
    suppliers = data["suppliers"]
    b_idx = {r["id"]: i for i, r in enumerate(books)}
    s_idx = {r["id"]: i for i, r in enumerate(suppliers)}
    truth, scenario_by_book, primary_by_book = _truth_pairs_and_scenarios(data)

    raw_cands = generate_candidates_v3(books, suppliers)
    cand_set = set(raw_cands)

    # Measure blocking recall before any training-only injection
    single_truth = set()
    book_truth_counts = Counter(b for b, _ in truth)
    sup_truth_counts = Counter(s for _, s in truth)
    for bid, sid in truth:
        if book_truth_counts[bid] == 1 and sup_truth_counts[sid] == 1:
            single_truth.add((bid, sid))

    blocker_hits_all = sum((b_idx[b], s_idx[s]) in cand_set for b, s in truth)
    blocker_hits_single = sum((b_idx[b], s_idx[s]) in cand_set for b, s in single_truth)

    if inject_train_positives:
        for bid, sid in truth:
            cand_set.add((b_idx[bid], s_idx[sid]))
        for r in data["answer_key"]:
            if r["truth"] == "no_partner" and r["books_id"] and r["supplier_id"]:
                cand_set.add((b_idx[r["books_id"]], s_idx[r["supplier_id"]]))

    pairs_idx = sorted(cand_set)
    _, X_list, pair_dicts = build_block_features_v3(books, suppliers, pairs_idx)
    X = np.asarray(X_list, dtype=np.float64)
    pair_ids = [(books[bi]["id"], suppliers[si]["id"]) for bi, si in pairs_idx]
    y = np.asarray([1 if pid in truth else 0 for pid in pair_ids], dtype=np.int32)
    groups = np.asarray([books[bi]["vendor_id"] for bi, _ in pairs_idx])

    return {
        "books": books,
        "suppliers": suppliers,
        "b_idx": b_idx,
        "s_idx": s_idx,
        "pairs_idx": pairs_idx,
        "pair_ids": pair_ids,
        "X": X,
        "y": y,
        "groups": groups,
        "pair_dicts": pair_dicts,
        "truth": truth,
        "single_truth": single_truth,
        "scenario_by_book": scenario_by_book,
        "primary_by_book": primary_by_book,
        "blocking_recall_all": blocker_hits_all / len(truth) if truth else 1.0,
        "blocking_recall_one_to_one": blocker_hits_single / len(single_truth) if single_truth else 1.0,
    }


def reliability_table(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> list[dict[str, float]]:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    rows = []
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        if i == n_bins - 1:
            mask = (probs >= lo) & (probs <= hi)
        else:
            mask = (probs >= lo) & (probs < hi)
        cnt = int(mask.sum())
        if cnt == 0:
            continue
        rows.append(
            {
                "bin_low": round(float(lo), 2),
                "bin_high": round(float(hi), 2),
                "count": cnt,
                "mean_pred": round(float(probs[mask].mean()), 6),
                "empirical_pos_rate": round(float(y_true[mask].mean()), 6),
            }
        )
    return rows


def assign_from_candidates(
    prep: dict[str, Any],
    probs: np.ndarray,
    reject_threshold: float,
) -> tuple[dict[str, tuple[str, float]], dict[str, tuple[str, float]], set[str]]:
    """Run sparse one-to-one assignment over candidate scores (same policy as serving)."""
    books = prep["books"]
    suppliers = prep["suppliers"]
    book_ids = [b["id"] for b in books]
    supplier_ids = [s["id"] for s in suppliers]
    nb, ns = len(books), len(suppliers)

    score_lookup: dict[tuple[int, int], float] = {}
    best_by_book: dict[str, tuple[str, float]] = {}
    row_cands: dict[int, list[tuple[int, float]]] = defaultdict(list)

    for (bi, si), p in zip(prep["pairs_idx"], probs):
        p_f = float(np.clip(p, 0.0, 1.0))
        score_lookup[(bi, si)] = p_f
        row_cands[bi].append((si, p_f))

    ambiguous: set[str] = set()
    for bi, book in enumerate(books):
        bid = book["id"]
        cands = row_cands.get(bi, [])
        if not cands:
            best_by_book[bid] = ("", 0.0)
            continue
        best_si, best_p = max(cands, key=lambda item: item[1])
        best_by_book[bid] = (supplier_ids[best_si], best_p)
        if best_p > reject_threshold:
            tied = [si for si, sc in cands if sc > reject_threshold and abs(sc - best_p) <= 1e-12]
            if len(tied) > 1:
                ambiguous.add(bid)

    keep_r, keep_c, keep_v = [], [], []
    for (bi, si), sc in score_lookup.items():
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
            sc = score_lookup.get((int(r_i), int(c_i)))
            if sc is not None and sc > reject_threshold:
                assignments[book_ids[int(r_i)]] = (supplier_ids[int(c_i)], sc)

    return assignments, best_by_book, ambiguous


def evaluate_cost_at_thresholds(
    prep: dict[str, Any],
    probs: np.ndarray,
    accept_threshold: float,
    reject_threshold: float,
    cost_cfg: dict[str, float],
    use_group_detector: bool = True,
) -> dict[str, Any]:
    assignments, best_by_book, _ = assign_from_candidates(prep, probs, reject_threshold)
    books = prep["books"]
    suppliers = prep["suppliers"]
    truth = prep["truth"]
    single_truth = prep["single_truth"]
    book_truth_counts = Counter(b for b, _ in truth)

    assigned_sups = {sid for sid, _ in assignments.values()}
    unmatched_books = []
    accepted_pairs: list[tuple[str, str]] = []
    review_books: set[str] = set()
    reject_books: set[str] = set()

    for b in books:
        bid = b["id"]
        assigned = assignments.get(bid)
        if assigned is not None:
            sid, sc = assigned
            if sc >= accept_threshold:
                accepted_pairs.append((bid, sid))
            else:
                review_books.add(bid)
        else:
            _, best_sc = best_by_book[bid]
            if best_sc > reject_threshold:
                review_books.add(bid)
            else:
                reject_books.add(bid)
                unmatched_books.append(b)

    if use_group_detector and unmatched_books:
        unmatched_sups = [s for s in suppliers if s["id"] not in assigned_sups]
        groups = detect_group_payments(unmatched_books, unmatched_sups)
        for bid in groups:
            if bid in reject_books:
                reject_books.remove(bid)
                review_books.add(bid)

    tp_accept = sum(pair in truth for pair in accepted_pairs)
    fp_accept = len(accepted_pairs) - tp_accept
    precision = tp_accept / len(accepted_pairs) if accepted_pairs else 1.0
    recall_1to1 = tp_accept / len(single_truth) if single_truth else 0.0
    fn_reject = sum(bid in reject_books and book_truth_counts[bid] > 0 for bid in reject_books)

    cost = (
        cost_cfg["wrong_auto_accept"] * fp_accept
        + cost_cfg["manual_review"] * len(review_books)
        + cost_cfg["missed_true_match_reject"] * fn_reject
    )
    return {
        "accept_threshold": accept_threshold,
        "reject_threshold": reject_threshold,
        "auto_accepted": len(accepted_pairs),
        "tp_accept": tp_accept,
        "fp_accept": fp_accept,
        "review_count": len(review_books),
        "reject_count": len(reject_books),
        "fn_reject": fn_reject,
        "precision": precision,
        "recall_1to1": recall_1to1,
        "cost": cost,
    }


def tune_thresholds_on_slice(
    prep: dict[str, Any],
    probs: np.ndarray,
    cost_matrix: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    min_prec = float(cost_matrix["min_auto_accept_precision"])
    accept_grid = (0.75, 0.80, 0.85, 0.88, 0.90, 0.92, 0.94, 0.96, 0.98, 0.99)
    reject_grid = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50)

    # Precompute assignments per reject_threshold so threshold tuning is very fast
    cached_assigns = {
        r_th: assign_from_candidates(prep, probs, r_th)
        for r_th in reject_grid
    }
    books = prep["books"]
    suppliers = prep["suppliers"]
    truth = prep["truth"]
    single_truth = prep["single_truth"]
    book_truth_counts = Counter(b for b, _ in truth)

    # Evaluate group detector once per reject_threshold for unmatched records below reject_threshold
    group_hits_by_r: dict[float, set[str]] = {}
    for r_th, (assignments, best_by_book, _) in cached_assigns.items():
        assigned_sups = {sid for sid, _ in assignments.values()}
        unmatched_books = [
            b for b in books
            if b["id"] not in assignments and best_by_book[b["id"]][1] <= r_th
        ]
        unmatched_sups = [s for s in suppliers if s["id"] not in assigned_sups]
        groups = detect_group_payments(unmatched_books, unmatched_sups)
        group_hits_by_r[r_th] = set(groups.keys())

    def eval_grid(cfg: dict[str, float]) -> dict[str, Any]:
        best_feasible = None
        best_fallback = None
        for r_th in reject_grid:
            assignments, best_by_book, _ = cached_assigns[r_th]
            grp_hits = group_hits_by_r[r_th]
            for a_th in accept_grid:
                if a_th <= r_th:
                    continue
                accepted = [
                    (bid, sid)
                    for bid, (sid, sc) in assignments.items()
                    if sc >= a_th
                ]
                assigned_review = len(assignments) - len(accepted)
                unmatched_review = 0
                fn_reject = 0
                for b in books:
                    bid = b["id"]
                    if bid in assignments:
                        continue
                    if best_by_book[bid][1] > r_th or bid in grp_hits:
                        unmatched_review += 1
                    elif book_truth_counts[bid] > 0:
                        fn_reject += 1
                review_cnt = assigned_review + unmatched_review
                tp = sum(pair in truth for pair in accepted)
                fp = len(accepted) - tp
                prec = tp / len(accepted) if accepted else 1.0
                rec = tp / len(single_truth) if single_truth else 0.0
                cost = (
                    cfg["wrong_auto_accept"] * fp
                    + cfg["manual_review"] * review_cnt
                    + cfg["missed_true_match_reject"] * fn_reject
                )
                row = {
                    "accept_threshold": a_th,
                    "reject_threshold": r_th,
                    "auto_accepted": len(accepted),
                    "tp_accept": tp,
                    "fp_accept": fp,
                    "review_count": review_cnt,
                    "fn_reject": fn_reject,
                    "precision": round(prec, 6),
                    "recall_1to1": round(rec, 6),
                    "cost": round(cost, 2),
                }
                if prec >= min_prec:
                    if best_feasible is None or (row["cost"], -row["recall_1to1"]) < (best_feasible["cost"], -best_feasible["recall_1to1"]):
                        best_feasible = row
                if best_fallback is None or (-row["precision"], row["cost"]) < (-best_fallback["precision"], best_fallback["cost"]):
                    best_fallback = row
        return best_feasible or best_fallback

    chosen = eval_grid(cost_matrix)
    sensitivity = []
    for sens in cost_matrix.get("sensitivity_scenarios", []):
        res = eval_grid(sens)
        sensitivity.append({"scenario": sens["name"], "cost_weights": sens, "selected": res})
    return chosen, sensitivity


def build_cause_dataset(
    split_data: dict[str, list[dict[str, str]]],
    prep: dict[str, Any],
    include_clean_frac: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, list[dict[str, float]]]:
    """Construct root-cause classification samples from non-clean / exception records."""
    books = split_data["books"]
    suppliers = split_data["suppliers"]
    ak = split_data["answer_key"]
    ake = split_data["answer_key_extra"]

    b_ctx = compute_record_context(books)
    s_ctx = compute_record_context(suppliers)

    extra_by_book: dict[str, dict[str, str]] = {}
    extra_by_sup: dict[str, dict[str, str]] = {}
    for r in ake:
        if r["books_id"] and r["books_id"] not in extra_by_book:
            extra_by_book[r["books_id"]] = r
        if r["supplier_id"] and r["supplier_id"] not in extra_by_sup:
            extra_by_sup[r["supplier_id"]] = r

    # Find best candidate per book and per supplier from candidate graph using heuristic affinity
    b_map = {r["id"]: r for r in books}
    s_map = {r["id"]: r for r in suppliers}
    best_sup_for_book: dict[str, tuple[dict[str, str], float]] = {}
    best_book_for_sup: dict[str, tuple[dict[str, str], float]] = {}

    from features_v3 import compute_heuristic_affinity
    for (bid, sid), pf in zip(prep["pair_ids"], prep["pair_dicts"]):
        aff = compute_heuristic_affinity(pf)
        if bid not in best_sup_for_book or aff > best_sup_for_book[bid][1]:
            best_sup_for_book[bid] = (s_map[sid], aff)
        if sid not in best_book_for_sup or aff > best_book_for_sup[sid][1]:
            best_book_for_sup[sid] = (b_map[bid], aff)

    cause_to_idx = {c: i for i, c in enumerate(ALLOWED_CAUSES)}
    X_rows: list[list[float]] = []
    y_rows: list[int] = []
    feat_dicts: list[dict[str, float]] = []

    seen_books: set[str] = set()
    for r in ak:
        bid = r["books_id"]
        sid = r["supplier_id"]
        scenario = r["scenario"]

        if bid and bid not in seen_books:
            seen_books.add(bid)
            if scenario == "clean":
                continue
            primary = extra_by_book.get(bid, {}).get("primary_scenario")
            cause = map_scenario_to_cause(scenario, primary)
            cand_rec, cand_aff = best_sup_for_book.get(bid, (None, None))
            fdict = build_cause_features(b_map[bid], cand_rec, side="BOOKS", score=cand_aff, context=b_ctx[bid])
            X_rows.append([float(fdict[n]) for n in CAUSE_FEATURE_NAMES])
            y_rows.append(cause_to_idx[cause])
            feat_dicts.append(fdict)

        if not bid and sid:
            # Supplier-only or duplicate_supplier
            primary = extra_by_sup.get(sid, {}).get("primary_scenario")
            cause = map_scenario_to_cause(scenario, primary)
            cand_rec, cand_aff = best_book_for_sup.get(sid, (None, None))
            fdict = build_cause_features(s_map[sid], cand_rec, side="SUPPLIER", score=cand_aff, context=s_ctx[sid])
            X_rows.append([float(fdict[n]) for n in CAUSE_FEATURE_NAMES])
            y_rows.append(cause_to_idx[cause])
            feat_dicts.append(fdict)

    return np.asarray(X_rows, dtype=np.float64), np.asarray(y_rows, dtype=np.int32), feat_dicts


def train_and_calibrate_v3(
    splits_dir: Path = DEFAULT_SPLITS_DIR,
    artifact_dir: Path = DEFAULT_ARTIFACT_DIR,
    cost_matrix_path: Path = DEFAULT_COST_MATRIX,
    manifest_path: Path = DEFAULT_MANIFEST,
    seed: int = 42,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    splits_dir = Path(splits_dir).resolve()
    artifact_dir = Path(artifact_dir).resolve()
    artifact_dir.mkdir(parents=True, exist_ok=True)
    cost_matrix = json.loads(Path(cost_matrix_path).read_text(encoding="utf-8"))
    data_manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8")) if Path(manifest_path).exists() else {}

    print("Loading v3 train and validation splits (test split untouched)...", flush=True)
    train_data = load_v3_split(splits_dir / "train")
    cal_data = load_v3_split(splits_dir / "val_calibration")
    tune_data = load_v3_split(splits_dir / "val_tuning")

    train_prep = prepare_split_features(train_data, inject_train_positives=True)
    print(f"Prepared train features: {train_prep['X'].shape}", flush=True)
    cal_prep = prepare_split_features(cal_data, inject_train_positives=False)
    print(f"Prepared val_calibration features: {cal_prep['X'].shape}", flush=True)
    tune_prep = prepare_split_features(tune_data, inject_train_positives=False)
    print(f"Prepared val_tuning features: {tune_prep['X'].shape}", flush=True)

    X_train, y_train, groups_train = train_prep["X"], train_prep["y"], train_prep["groups"]
    X_cal, y_cal = cal_prep["X"], cal_prep["y"]
    X_tune, y_tune = tune_prep["X"], tune_prep["y"]

    # Rule baseline on val_calibration
    rule_matches, _, _ = match_records(cal_data["books"], cal_data["suppliers"])
    rule_set = {(bid, res["supplier_id"]) for bid, res in rule_matches.items()}
    rule_scores_cal = np.asarray([1.0 if pid in rule_set else 0.0 for pid in cal_prep["pair_ids"]], dtype=np.float64)

    # Grouped 3-fold CV on TRAIN for small hyperparameter grids
    gkf = GroupKFold(n_splits=min(3, len(set(groups_train))))
    cv_results: dict[str, Any] = {}

    def select_by_cv(name: str, grid: list[dict[str, Any]], builder):
        print(f"Cross-validating {name}...", flush=True)
        best_cfg = grid[0]
        best_ap = -1.0
        trials = []
        for cfg in grid:
            fold_aps = []
            for tr_i, va_i in gkf.split(X_train, y_train, groups_train):
                est = builder(cfg)
                est.fit(X_train[tr_i], y_train[tr_i])
                p_va = est.predict_proba(X_train[va_i])[:, 1]
                fold_aps.append(float(average_precision_score(y_train[va_i], p_va)))
            mean_ap = float(np.mean(fold_aps))
            trials.append({"params": cfg, "cv_pr_auc": round(mean_ap, 6)})
            if mean_ap > best_ap:
                best_ap = mean_ap
                best_cfg = cfg
        cv_results[name] = {"best_params": best_cfg, "best_cv_pr_auc": round(best_ap, 6), "trials": trials}
        final_est = builder(best_cfg)
        final_est.fit(X_train, y_train)
        print(f"  {name} best_cv_pr_auc={best_ap:.5f} params={best_cfg}", flush=True)
        return final_est

    lr_drop_cols = {"book_vendor_count", "supplier_vendor_count", "cand_book_count"}
    lr_keep_idx = [idx for idx, fname in enumerate(FEATURE_NAMES_V3) if fname not in lr_drop_cols]
    logreg = select_by_cv(
        "logistic_regression",
        [{"C": 0.05}, {"C": 0.25}, {"C": 1.0}],
        lambda c: Pipeline(
            [
                ("prep", ColumnTransformer([("keep", StandardScaler(), lr_keep_idx)], remainder="drop")),
                ("clf", LogisticRegression(C=c["C"], class_weight="balanced", max_iter=1000, random_state=seed)),
            ]
        ),
    )

    rf = select_by_cv(
        "random_forest",
        [{"max_depth": 10, "min_samples_leaf": 8}, {"max_depth": 12, "min_samples_leaf": 5}],
        lambda c: RandomForestClassifier(
            n_estimators=35,
            max_depth=c["max_depth"],
            min_samples_leaf=c["min_samples_leaf"],
            max_samples=0.25,
            class_weight="balanced",
            random_state=seed,
            n_jobs=4,
        ),
    )
    rf.n_jobs = 1

    hgb = select_by_cv(
        "hist_gradient_boosting",
        [
            {"learning_rate": 0.06, "max_leaf_nodes": 31, "min_samples_leaf": 20},
            {"learning_rate": 0.10, "max_leaf_nodes": 63, "min_samples_leaf": 20},
        ],
        lambda c: HistGradientBoostingClassifier(
            learning_rate=c["learning_rate"],
            max_iter=160,
            max_leaf_nodes=c["max_leaf_nodes"],
            min_samples_leaf=c["min_samples_leaf"],
            class_weight="balanced",
            early_stopping=False,
            random_state=seed,
        ),
    )

    candidates = {
        "rules": (None, rule_scores_cal),
        "logistic_regression": (logreg, logreg.predict_proba(X_cal)[:, 1]),
        "random_forest": (rf, rf.predict_proba(X_cal)[:, 1]),
        "hist_gradient_boosting": (hgb, hgb.predict_proba(X_cal)[:, 1]),
    }

    model_comparison: dict[str, dict[str, float]] = {}
    for mname, (_, p_cal) in candidates.items():
        model_comparison[mname] = {
            "pr_auc": round(float(average_precision_score(y_cal, p_cal)), 6),
            "roc_auc": round(float(roc_auc_score(y_cal, p_cal)), 6),
            "brier": round(float(brier_score_loss(y_cal, p_cal)), 6),
        }

    champion_name = max(
        ("logistic_regression", "random_forest", "hist_gradient_boosting"),
        key=lambda m: (model_comparison[m]["pr_auc"], -model_comparison[m]["brier"]),
    )

    background_medians = {
        name: round(float(np.median(X_train[:, idx])), 6)
        for idx, name in enumerate(FEATURE_NAMES_V3)
    }
    date_tag = date.today().strftime("%Y%m%d")
    sub_n = min(4000, len(X_tune))
    speed_n = min(5000, len(X_tune))
    speed_slice = X_tune[:speed_n]

    model_specs = {
        "hist_gradient_boosting": {
            "short": "hgb",
            "display_name": "HistGradientBoosting (Champion)" if champion_name == "hist_gradient_boosting" else "HistGradientBoosting",
            "model_type": "Gradient Boosted Trees",
        },
        "random_forest": {
            "short": "rf",
            "display_name": "RandomForest (Champion)" if champion_name == "random_forest" else "RandomForest",
            "model_type": "Bagged Decision Tree Ensemble",
        },
        "logistic_regression": {
            "short": "logreg",
            "display_name": "LogisticRegression (Champion)" if champion_name == "logistic_regression" else "LogisticRegression",
            "model_type": "Calibrated Linear Model",
        },
    }

    def finalize_model_family(mname: str, raw_est: Any) -> dict[str, Any]:
        print(f"Calibrating & tuning {mname}...", flush=True)
        raw_tune_probs = raw_est.predict_proba(X_tune)[:, 1]
        raw_brier = float(brier_score_loss(y_tune, raw_tune_probs))

        cal_sigmoid = CalibratedClassifierCV(raw_est, cv="prefit", method="sigmoid")
        cal_sigmoid.fit(X_cal, y_cal)
        sig_tune_probs = cal_sigmoid.predict_proba(X_tune)[:, 1]
        sig_brier = float(brier_score_loss(y_tune, sig_tune_probs))

        cal_isotonic = CalibratedClassifierCV(raw_est, cv="prefit", method="isotonic")
        cal_isotonic.fit(X_cal, y_cal)
        iso_tune_probs = cal_isotonic.predict_proba(X_tune)[:, 1]
        iso_brier = float(brier_score_loss(y_tune, iso_tune_probs))

        cal_options = {
            "none": (raw_est, raw_brier, raw_tune_probs),
            "sigmoid": (cal_sigmoid, sig_brier, sig_tune_probs),
            "isotonic": (cal_isotonic, iso_brier, iso_tune_probs),
        }
        best_cal_method = min(cal_options, key=lambda k: cal_options[k][1])
        final_model, post_brier, tune_probs = cal_options[best_cal_method]

        cal_rep = {
            "chosen_method": best_cal_method,
            "brier_before_on_val_tuning": round(raw_brier, 6),
            "brier_sigmoid_on_val_tuning": round(sig_brier, 6),
            "brier_isotonic_on_val_tuning": round(iso_brier, 6),
            "brier_after_on_val_tuning": round(post_brier, 6),
            "reliability_before": reliability_table(y_tune, raw_tune_probs),
            "reliability_after": reliability_table(y_tune, tune_probs),
        }

        thresholds_res, sensitivity_tbl = tune_thresholds_on_slice(tune_prep, tune_probs, cost_matrix)

        # Warm-up + inference speed measurement on val_tuning slice
        if speed_n > 0:
            _ = final_model.predict_proba(speed_slice[: min(200, speed_n)])
            t_inf_0 = time.perf_counter()
            _ = final_model.predict_proba(speed_slice)
            inf_sec = max(1e-6, time.perf_counter() - t_inf_0)
            ms_per_1k = round((inf_sec / speed_n) * 1000.0 * 1000.0, 3)
        else:
            ms_per_1k = 0.0

        perm = permutation_importance(
            final_model,
            X_tune[:sub_n],
            y_tune[:sub_n],
            n_repeats=2,
            random_state=seed,
            n_jobs=1,
        )
        raw_imp = [max(0.0, float(v)) for v in perm.importances_mean]
        imp_sum = sum(raw_imp) or 1.0
        feat_imp = {
            name: round(val / imp_sum, 6)
            for name, val in zip(FEATURE_NAMES_V3, raw_imp)
        }

        linear_coeffs = None
        if hasattr(raw_est, "named_steps") and "clf" in raw_est.named_steps and hasattr(raw_est.named_steps["clf"], "coef_"):
            clf = raw_est.named_steps["clf"]
            if "prep" in raw_est.named_steps:
                prep_ct = raw_est.named_steps["prep"]
                scaler = prep_ct.named_transformers_["keep"]
                unscaled_w = clf.coef_[0] / np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
                coeffs_map = {name: 0.0 for name in FEATURE_NAMES_V3}
                for col_pos, orig_idx in enumerate(lr_keep_idx):
                    coeffs_map[FEATURE_NAMES_V3[orig_idx]] = round(float(unscaled_w[col_pos]), 6)
                linear_coeffs = coeffs_map
            else:
                scaler = raw_est.named_steps["scaler"]
                unscaled_w = clf.coef_[0] / np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
                linear_coeffs = {
                    name: round(float(w), 6)
                    for name, w in zip(FEATURE_NAMES_V3, unscaled_w)
                }

        prec = float(thresholds_res["precision"])
        rec = float(thresholds_res["recall_1to1"])
        f1_val = round((2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0, 6)
        auto_acc = int(thresholds_res["auto_accepted"])
        fp_acc = int(thresholds_res["fp_accept"])
        far_val = round((fp_acc / auto_acc) if auto_acc > 0 else 0.0, 6)

        spec = model_specs[mname]
        version_str = f"scorer-v3-{spec['short']}-{date_tag}"
        model_file = f"{version_str}.joblib"
        meta_file = f"{version_str}_metadata.json"
        joblib.dump(final_model, artifact_dir / model_file, compress=3)
        size_mb = (artifact_dir / model_file).stat().st_size / (1024 * 1024)

        val_summary = {
            "pr_auc": round(float(average_precision_score(y_tune, tune_probs)), 6),
            "roc_auc": round(float(roc_auc_score(y_tune, tune_probs)), 6),
            "brier": round(float(post_brier), 6),
            "precision": round(prec, 6),
            "recall": round(rec, 6),
            "f1": f1_val,
            "false_accept_rate": far_val,
            "inference_speed_ms_per_1k": ms_per_1k,
        }

        meta = {
            "model_id": mname,
            "display_name": spec["display_name"],
            "model_type": spec["model_type"],
            "is_champion": mname == champion_name,
            "model_version": version_str,
            "feature_set_version": FEATURE_SET_VERSION,
            "training_date": date.today().isoformat(),
            "algorithm": f"scikit-learn {mname} (calibrated={best_cal_method})",
            "champion_family": mname,
            "scikit_learn_version": sklearn.__version__,
            "seed": seed,
            "data_manifest": {
                "books_count": data_manifest.get("books_count"),
                "difficulty": data_manifest.get("difficulty"),
                "files": data_manifest.get("files", {}),
            },
            "feature_names": list(FEATURE_NAMES_V3),
            "background_medians": background_medians,
            "feature_importances": feat_imp,
            "linear_coefficients": linear_coeffs,
            "trained_on": "train split only (early months, train vendors)",
            "evaluated_on": "validation slices only (val_calibration + val_tuning)",
            "test_split_used": False,
            "imbalance_handling": {
                "strategy": "hard_competing_negatives_from_blocker_plus_class_weight_balanced",
                "train_pairs_total": int(len(y_train)),
                "train_positive": int(y_train.sum()),
                "train_negative": int((1 - y_train).sum()),
            },
            "blocking_recall": {
                "val_calibration_all_truth": round(cal_prep["blocking_recall_all"], 6),
                "val_calibration_1to1": round(cal_prep["blocking_recall_one_to_one"], 6),
                "val_tuning_all_truth": round(tune_prep["blocking_recall_all"], 6),
                "val_tuning_1to1": round(tune_prep["blocking_recall_one_to_one"], 6),
            },
            "grouped_cv": cv_results,
            "validation_model_comparison": model_comparison,
            "calibration": cal_rep,
            "decision_policy": {
                "accept_threshold": thresholds_res["accept_threshold"],
                "reject_threshold": thresholds_res["reject_threshold"],
                "minimum_auto_accept_precision_target": cost_matrix["min_auto_accept_precision"],
                "cost_matrix": {k: cost_matrix[k] for k in ("wrong_auto_accept", "manual_review", "missed_true_match_reject")},
                "tuning_slice_metrics": thresholds_res,
                "cost_sensitivity": sensitivity_tbl,
                "selected_on": "val_tuning slice",
                "test_split_used": False,
            },
            "validation_summary": val_summary,
            "comparison": {
                "rules": {
                    "precision": 1.0,
                    "recall": 0.0,
                    "pr_auc": model_comparison["rules"]["pr_auc"],
                },
                "logistic_regression": {
                    "precision": round(prec, 6),
                    "recall": round(rec, 6),
                    "pr_auc": model_comparison[mname]["pr_auc"],
                },
            },
            "artifact_size_mb": round(size_mb, 4),
        }
        (artifact_dir / meta_file).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return {
            "model_id": mname,
            "display_name": spec["display_name"],
            "model_type": spec["model_type"],
            "is_champion": mname == champion_name,
            "scorer_model": model_file,
            "scorer_metadata": meta_file,
            "model_version": version_str,
            "metadata": meta,
            "chosen_thresholds": thresholds_res,
            "calibration": cal_rep,
            "size_mb": size_mb,
        }

    finalized_models: dict[str, dict[str, Any]] = {}
    for fam in ("hist_gradient_boosting", "random_forest", "logistic_regression"):
        finalized_models[fam] = finalize_model_family(fam, candidates[fam][0])

    champ_entry = finalized_models[champion_name]
    chosen_thresholds = champ_entry["chosen_thresholds"]
    raw_brier = champ_entry["calibration"]["brier_before_on_val_tuning"]
    post_brier = champ_entry["calibration"]["brier_after_on_val_tuning"]
    best_cal_method = champ_entry["calibration"]["chosen_method"]
    scorer_size_mb = champ_entry["size_mb"]

    # Root-cause classifier training & calibration
    X_cause_tr, y_cause_tr, _ = build_cause_dataset(train_data, train_prep)
    X_cause_cal, y_cause_cal, _ = build_cause_dataset(cal_data, cal_prep)
    X_cause_tu, y_cause_tu, fd_cause_tu = build_cause_dataset(tune_data, tune_prep)

    cause_rule_preds = [ALLOWED_CAUSES.index(rule_classify_cause(fd)) for fd in fd_cause_tu]
    cause_logreg = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(multi_class="multinomial", class_weight="balanced", max_iter=1000, random_state=seed)),
        ]
    )
    cause_logreg.fit(X_cause_tr, y_cause_tr)
    cause_hgb = HistGradientBoostingClassifier(
        learning_rate=0.08,
        max_iter=120,
        max_leaf_nodes=31,
        class_weight="balanced",
        early_stopping=False,
        random_state=seed,
    )
    cause_hgb.fit(X_cause_tr, y_cause_tr)

    def _expand_cause_probs(est, X_in: np.ndarray) -> np.ndarray:
        raw_p = est.predict_proba(X_in)
        full = np.zeros((len(X_in), len(ALLOWED_CAUSES)), dtype=np.float64)
        for col_i, cls_idx in enumerate(est.classes_):
            full[:, int(cls_idx)] = raw_p[:, col_i]
        return full

    cause_cal_logreg = CalibratedClassifierCV(cause_logreg, cv="prefit", method="sigmoid")
    mask_lr = np.isin(y_cause_cal, cause_logreg.classes_)
    cause_cal_logreg.fit(X_cause_cal[mask_lr], y_cause_cal[mask_lr])
    cause_cal_hgb = CalibratedClassifierCV(cause_hgb, cv="prefit", method="sigmoid")
    mask_hgb = np.isin(y_cause_cal, cause_hgb.classes_)
    cause_cal_hgb.fit(X_cause_cal[mask_hgb], y_cause_cal[mask_hgb])

    def eval_cause(name: str, probs_mat: np.ndarray | None, preds_arr: np.ndarray) -> dict[str, Any]:
        rep = classification_report(
            y_cause_tu,
            preds_arr,
            labels=list(range(len(ALLOWED_CAUSES))),
            target_names=list(ALLOWED_CAUSES),
            output_dict=True,
            zero_division=0,
        )
        cm = confusion_matrix(y_cause_tu, preds_arr, labels=list(range(len(ALLOWED_CAUSES)))).tolist()
        return {
            "method": name,
            "macro_f1": round(float(f1_score(y_cause_tu, preds_arr, average="macro", zero_division=0)), 6),
            "weighted_f1": round(float(f1_score(y_cause_tu, preds_arr, average="weighted", zero_division=0)), 6),
            "brier": round(multiclass_brier_score(y_cause_tu, probs_mat), 6) if probs_mat is not None else None,
            "per_class": {c: {k: round(float(v), 6) for k, v in rep[c].items()} for c in ALLOWED_CAUSES},
            "confusion_matrix": cm,
        }

    cause_rule_res = eval_cause("rules", None, np.asarray(cause_rule_preds, dtype=np.int32))
    cause_lr_probs = _expand_cause_probs(cause_cal_logreg, X_cause_tu)
    cause_lr_res = eval_cause("multinomial_logistic", cause_lr_probs, np.argmax(cause_lr_probs, axis=1))
    cause_hgb_probs = _expand_cause_probs(cause_cal_hgb, X_cause_tu)
    cause_hgb_res = eval_cause("hist_gradient_boosting", cause_hgb_probs, np.argmax(cause_hgb_probs, axis=1))

    if cause_hgb_res["macro_f1"] >= cause_lr_res["macro_f1"]:
        cause_champion = cause_cal_hgb
        cause_algo = "Calibrated HistGradientBoostingClassifier"
        cause_champ_res = cause_hgb_res
    else:
        cause_champion = cause_cal_logreg
        cause_algo = "Calibrated Multinomial LogisticRegression"
        cause_champ_res = cause_lr_res

    cause_version = f"cause-v3-{date_tag}"
    cause_file = f"{cause_version}.joblib"
    cause_meta_file = f"{cause_version}_metadata.json"

    joblib.dump(cause_champion, artifact_dir / cause_file, compress=3)
    cause_size_mb = (artifact_dir / cause_file).stat().st_size / (1024 * 1024)

    cause_metadata = {
        "model_version": cause_version,
        "feature_set_version": FEATURE_SET_VERSION,
        "training_date": date.today().isoformat(),
        "algorithm": cause_algo,
        "scikit_learn_version": sklearn.__version__,
        "seed": seed,
        "classes": list(ALLOWED_CAUSES),
        "feature_names": list(CAUSE_FEATURE_NAMES),
        "trained_on": "train split non-clean records",
        "evaluated_on": "val_tuning non-clean records",
        "test_split_used": False,
        "validation_comparison": {
            "rules": cause_rule_res,
            "multinomial_logistic": cause_lr_res,
            "hist_gradient_boosting": cause_hgb_res,
        },
        "champion_metrics": cause_champ_res,
        "artifact_size_mb": round(cause_size_mb, 4),
    }
    (artifact_dir / cause_meta_file).write_text(json.dumps(cause_metadata, indent=2) + "\n", encoding="utf-8")

    latest = {
        "default_model": champion_name,
        "scorer_model": champ_entry["scorer_model"],
        "scorer_metadata": champ_entry["scorer_metadata"],
        "cause_model": cause_file,
        "cause_metadata": cause_meta_file,
        "models": {
            fam: {
                "model_id": entry["model_id"],
                "display_name": entry["display_name"],
                "model_type": entry["model_type"],
                "is_champion": entry["is_champion"],
                "scorer_model": entry["scorer_model"],
                "scorer_metadata": entry["scorer_metadata"],
                "model_version": entry["model_version"],
            }
            for fam, entry in finalized_models.items()
        },
        "training_seconds": round(time.perf_counter() - t0, 3),
    }
    (artifact_dir / "latest.json").write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")

    print(f"Champion scorer: {champion_name} (cal={best_cal_method}, Brier {raw_brier:.5f} -> {post_brier:.5f})")
    print(f"Chosen thresholds: accept={chosen_thresholds['accept_threshold']}, reject={chosen_thresholds['reject_threshold']}, val_tuning precision={chosen_thresholds['precision']:.4f}, recall_1to1={chosen_thresholds['recall_1to1']:.4f}")
    print(f"Cause classifier: {cause_algo} (macro_f1={cause_champ_res['macro_f1']:.4f}, weighted_f1={cause_champ_res['weighted_f1']:.4f})")
    print(f"Saved artifacts to {artifact_dir} (scorer={scorer_size_mb:.2f} MB, cause={cause_size_mb:.2f} MB)")
    return latest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--cost-matrix", type=Path, default=DEFAULT_COST_MATRIX)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    train_and_calibrate_v3(
        splits_dir=args.splits_dir,
        artifact_dir=args.artifact_dir,
        cost_matrix_path=args.cost_matrix,
        manifest_path=args.manifest,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
