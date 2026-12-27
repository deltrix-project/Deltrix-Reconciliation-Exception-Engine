"""Apply one-to-one, unmatched-allowed assignment to scored candidate pairs."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import joblib
import numpy as np
from scipy.optimize import linear_sum_assignment

try:
    from .decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD, classify_score
    from .evaluate_matcher import match_records
    from .features import normalize_identifier
    from .train_model import (
        build_candidate_pairs,
        build_matrix,
        load_split,
        truth_pairs,
    )
except ImportError:
    from decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD, classify_score
    from evaluate_matcher import match_records
    from features import normalize_identifier
    from train_model import (
        build_candidate_pairs,
        build_matrix,
        load_split,
        truth_pairs,
    )

DEFAULT_SPLITS_DIR = Path(__file__).resolve().parent / "data" / "splits"
DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts" / "m08"


def find_ambiguous_books(pairs, scores, reject_threshold=REJECT_THRESHOLD):
    """Map books IDs to their equally ranked, above-reject supplier candidates."""
    if len(pairs) != len(scores):
        raise ValueError("pairs and scores must have equal lengths")
    candidates_by_book = defaultdict(list)
    for (book_id, supplier_id), score in zip(pairs, scores):
        candidates_by_book[book_id].append((supplier_id, float(score)))
    ambiguous = {}
    for book_id, candidates in candidates_by_book.items():
        best_score = max(score for _, score in candidates)
        best_supplier_ids = sorted(
            supplier_id
            for supplier_id, score in candidates
            if score > reject_threshold and abs(score - best_score) <= 1e-12
        )
        if len(best_supplier_ids) > 1:
            ambiguous[book_id] = (best_score, best_supplier_ids)
    return ambiguous


def assign_score_matrix(book_ids, supplier_ids, score_matrix, reject_threshold=REJECT_THRESHOLD):
    """Assign a complete normalized-vendor score matrix, preserving top ties."""
    scores = np.asarray(score_matrix, dtype=float)
    if scores.shape != (len(book_ids), len(supplier_ids)):
        raise ValueError("score matrix dimensions do not match the supplied IDs")
    if not np.isfinite(scores).all() or (scores < 0).any() or (scores > 1).any():
        raise ValueError("all candidate scores must be finite probabilities")

    ambiguous = {}
    eligible = scores > reject_threshold
    for row, book_id in enumerate(book_ids):
        best_score = float(scores[row].max()) if len(supplier_ids) else 0.0
        tied_columns = np.flatnonzero(
            eligible[row] & (np.abs(scores[row] - best_score) <= 1e-12)
        )
        if len(tied_columns) > 1:
            ambiguous[book_id] = (
                best_score,
                [supplier_ids[column] for column in tied_columns],
            )

    # Subtracting the reject threshold makes unmatched (zero) preferable to
    # every score at or below threshold. Equal-top rows are also reserved for
    # review by making all their real supplier edges unavailable.
    weights = scores - reject_threshold
    for row, book_id in enumerate(book_ids):
        if book_id in ambiguous:
            weights[row, :] = -1.0
    weights = np.concatenate(
        [weights, np.zeros((len(book_ids), len(book_ids)), dtype=float)], axis=1
    )
    rows, columns = linear_sum_assignment(weights, maximize=True)
    assignments = {}
    for row, column in zip(rows, columns):
        if column < len(supplier_ids) and scores[row, column] > reject_threshold:
            assignments[book_ids[row]] = (
                supplier_ids[column],
                float(scores[row, column]),
            )
    return assignments, ambiguous


def assign_one_to_one(pairs, scores, books, suppliers, reject_threshold=REJECT_THRESHOLD):
    """Maximize total candidate score per normalized-vendor block.

    A private dummy column for every books row allows it to remain unmatched.
    Candidate scores at or below the reject threshold are not assigned. Pairs
    absent from the candidate list are forbidden edges, never guessed matches.
    """
    if len(pairs) != len(scores):
        raise ValueError("pairs and scores must have equal lengths")
    if not 0 <= reject_threshold <= 1:
        raise ValueError("reject_threshold must be between 0 and 1")

    books_by_id = {row["id"]: row for row in books}
    suppliers_by_id = {row["id"]: row for row in suppliers}
    if len(books_by_id) != len(books) or len(suppliers_by_id) != len(suppliers):
        raise ValueError("books and supplier IDs must each be unique")

    grouped = defaultdict(list)
    for pair, score in zip(pairs, scores):
        book_id, supplier_id = pair
        if book_id not in books_by_id or supplier_id not in suppliers_by_id:
            raise ValueError(f"candidate pair references missing IDs: {pair}")
        if not 0 <= float(score) <= 1:
            raise ValueError(f"candidate score must be between 0 and 1: {score}")
        vendor_key = normalize_identifier(books_by_id[book_id]["vendor"])
        supplier_vendor = normalize_identifier(suppliers_by_id[supplier_id]["vendor"])
        if vendor_key != supplier_vendor:
            raise ValueError(f"candidate crosses normalized vendor blocks: {pair}")
        grouped[vendor_key].append((book_id, supplier_id, float(score)))

    # Identical or equally ranked suppliers provide no evidence to select one.
    # Keep these books out of the optimizer so its arbitrary tie-break cannot
    # turn an ambiguous duplicate into an automatic match.
    ambiguous_books = set(
        find_ambiguous_books(pairs, scores, reject_threshold)
    )

    assignments = {}
    for edges in grouped.values():
        edges = [edge for edge in edges if edge[0] not in ambiguous_books]
        if not edges:
            continue
        book_ids = sorted({edge[0] for edge in edges})
        supplier_ids = sorted({edge[1] for edge in edges})
        book_index = {record_id: index for index, record_id in enumerate(book_ids)}
        supplier_index = {
            record_id: index for index, record_id in enumerate(supplier_ids)
        }
        row_count = len(book_ids)
        # Real edges use score - threshold; each books row also gets its own
        # zero-valued dummy edge, so unmatched is always available.
        weights = [[-1.0] * (len(supplier_ids) + row_count) for _ in book_ids]
        candidate_scores = {}
        for book_id, supplier_id, score in edges:
            row = book_index[book_id]
            column = supplier_index[supplier_id]
            weights[row][column] = score - reject_threshold
            candidate_scores[(book_id, supplier_id)] = score
        for row in range(row_count):
            weights[row][len(supplier_ids) + row] = 0.0

        rows, columns = linear_sum_assignment(weights, maximize=True)
        for row, column in zip(rows, columns):
            if column >= len(supplier_ids):
                continue
            book_id = book_ids[row]
            supplier_id = supplier_ids[column]
            score = candidate_scores.get((book_id, supplier_id))
            if score is not None and score > reject_threshold:
                assignments[book_id] = (supplier_id, score)

    assigned_suppliers = [supplier_id for supplier_id, _ in assignments.values()]
    if len(assignments) != len(set(assignments)):
        raise AssertionError("a books record was assigned more than once")
    if len(assigned_suppliers) != len(set(assigned_suppliers)):
        raise AssertionError("a supplier record was assigned more than once")
    return assignments


def assignment_metrics(assignments, data):
    truth = truth_pairs(data["answer_key"])
    scenario_by_book = {
        row["books_id"]: row["scenario"]
        for row in data["answer_key"]
        if row["books_id"]
    }
    true_positives = sum(
        (book_id, supplier_id) in truth
        for book_id, (supplier_id, _) in assignments.items()
    )
    false_positives = len(assignments) - true_positives
    false_negatives = len(truth) - true_positives
    by_scenario = defaultdict(Counter)
    for book_id, supplier_id in truth:
        scenario = scenario_by_book.get(book_id, "unclassified")
        if assignments.get(book_id, (None,))[0] == supplier_id:
            by_scenario[scenario]["matched"] += 1
        else:
            by_scenario[scenario]["missed"] += 1
    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": true_positives / len(assignments) if assignments else 0.0,
        "recall": true_positives / len(truth) if truth else 0.0,
        "unmatched_books": len(data["books"]) - len(assignments),
        "by_scenario": by_scenario,
    }


def print_metrics(name, metrics):
    print(
        f"{name}: assigned={metrics['true_positives'] + metrics['false_positives']}, "
        f"unmatched_books={metrics['unmatched_books']}, "
        f"TP={metrics['true_positives']}, FP={metrics['false_positives']}, "
        f"FN={metrics['false_negatives']}, "
        f"precision={metrics['precision']:.4f}, recall={metrics['recall']:.4f}"
    )
    for scenario in sorted(metrics["by_scenario"]):
        counts = metrics["by_scenario"][scenario]
        total = counts["matched"] + counts["missed"]
        recall = counts["matched"] / total if total else 0.0
        print(
            f"  {scenario}: matched={counts['matched']}, missed={counts['missed']}, "
            f"recall={recall:.4f}"
        )


def zone_counts(
    assignments,
    pairs,
    scores,
    books,
    reject_threshold,
    force_review_books=(),
):
    counts = Counter()
    force_review_books = set(force_review_books)
    best_score_by_book = defaultdict(float)
    for (book_id, _), score in zip(pairs, scores):
        best_score_by_book[book_id] = max(best_score_by_book[book_id], float(score))
    for book in books:
        assignment = assignments.get(book["id"])
        if assignment is None:
            counts["unmatched"] += 1
            if (
                book["id"] in force_review_books
                or best_score_by_book[book["id"]] > reject_threshold
            ):
                counts["review"] += 1
            else:
                counts["reject"] += 1
        else:
            counts[classify_score(assignment[1])] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--negatives-per-book", type=int, default=3)
    parser.add_argument(
        "--reject-threshold",
        type=float,
        default=REJECT_THRESHOLD,
        help="reject threshold selected by M12 validation analysis",
    )
    args = parser.parse_args()

    validation = load_split(args.splits_dir.resolve() / "validation")
    baseline_matches, baseline_reviews, _ = match_records(
        validation["books"], validation["suppliers"]
    )
    baseline_pairs = {
        (book_id, result["supplier_id"])
        for book_id, result in baseline_matches.items()
    }
    pairs = build_candidate_pairs(
        validation,
        args.seed,
        args.negatives_per_book,
        extra_pairs=baseline_pairs,
    )
    matrix, labels = build_matrix(pairs, validation)
    true_positive_pairs = {
        pair for pair, label in zip(pairs, labels) if label
    }
    baseline_scores = [float(pair in baseline_pairs) for pair in pairs]
    models = {
        "rules": (None, baseline_scores),
        "logistic_regression": (
            joblib.load(args.artifact_dir.resolve() / "logistic_regression.joblib"),
            None,
        ),
        "hist_gradient_boosting": (
            joblib.load(args.artifact_dir.resolve() / "hist_gradient_boosting.joblib"),
            None,
        ),
    }

    print("M12 one-to-one assignment decision zones (synthetic validation data)")
    print(f"Candidate pairs: {len(pairs)}; true pairs: {len(true_positive_pairs)}")
    print(
        f"Decision thresholds: accept={ACCEPT_THRESHOLD:.2f}, "
        f"reject={args.reject_threshold:.2f}"
    )
    for name, (model, scores) in models.items():
        if scores is None:
            scores = [row[1] for row in model.predict_proba(matrix)]
        assignments = assign_one_to_one(
            pairs,
            scores,
            validation["books"],
            validation["suppliers"],
            reject_threshold=args.reject_threshold,
        )
        print_metrics(name, assignment_metrics(assignments, validation))
        zones = zone_counts(
            assignments,
            pairs,
            scores,
            validation["books"],
            args.reject_threshold,
            force_review_books=baseline_reviews,
        )
        auto_accepts = [
            (book_id, supplier_id)
            for book_id, (supplier_id, score) in assignments.items()
            if classify_score(score) == "accept"
        ]
        truth = truth_pairs(validation["answer_key"])
        auto_accept_tp = sum(pair in truth for pair in auto_accepts)
        auto_accept_precision = (
            auto_accept_tp / len(auto_accepts) if auto_accepts else 0.0
        )
        coverage = (zones["accept"] + zones["reject"]) / len(validation["books"])
        review_rate = zones["review"] / len(validation["books"])
        print(
            f"  zones: accept={zones['accept']}, review={zones['review']}, "
            f"reject={zones['reject']}, unmatched={zones['unmatched']}; "
            f"auto-accept precision={auto_accept_precision:.4f}, "
            f"coverage={coverage:.4f}, review_rate={review_rate:.4f}"
        )
        print(
            f"  unique books={len(assignments) == len(set(assignments))}; "
            "unique suppliers="
            f"{len(assignments.values()) == len({supplier_id for supplier_id, _ in assignments.values()})}"
        )
    print("Test split loaded: no")


if __name__ == "__main__":
    main()
