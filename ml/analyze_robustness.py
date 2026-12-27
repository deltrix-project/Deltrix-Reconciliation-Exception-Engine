"""Measure validation robustness to invoice transpositions absent from training."""

import argparse
import os
import platform
import time
from collections import Counter, defaultdict
from pathlib import Path

import joblib

try:
    from .assign_matches import assign_one_to_one
    from .decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD
    from .evaluate_matcher import match_records
    from .features import normalize_identifier
    from .train_model import build_candidate_pairs, build_matrix, load_split, truth_pairs
except ImportError:
    from assign_matches import assign_one_to_one
    from decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD
    from evaluate_matcher import match_records
    from features import normalize_identifier
    from train_model import build_candidate_pairs, build_matrix, load_split, truth_pairs

DEFAULT_SPLITS_DIR = Path(__file__).resolve().parent / "data" / "50k" / "splits"
DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts" / "m08"


def transpose_invoice(invoice):
    """Swap the first adjacent pair of different digits; return None if absent."""
    cleaned = normalize_identifier(invoice)
    for position in range(len(cleaned) - 1):
        left, right = cleaned[position], cleaned[position + 1]
        if left.isdigit() and right.isdigit() and left != right:
            return cleaned[:position] + right + left + cleaned[position + 2:]
    return None


def is_transposition(left, right):
    left = normalize_identifier(left)
    right = normalize_identifier(right)
    if len(left) != len(right):
        return False
    differences = [index for index, (a, b) in enumerate(zip(left, right)) if a != b]
    return (
        len(differences) == 2
        and differences[1] == differences[0] + 1
        and left[differences[0]] == right[differences[1]]
        and left[differences[1]] == right[differences[0]]
    )


def heldout_transposition_target(train, validation):
    train_books = {row["id"]: row for row in train["books"]}
    train_suppliers = {row["id"]: row for row in train["suppliers"]}
    train_transpositions = sum(
        is_transposition(
            train_books[book_id]["invoice"],
            train_suppliers[supplier_id]["invoice"],
        )
        for book_id, supplier_id in truth_pairs(train["answer_key"])
    )

    corrupted = {
        **validation,
        "books": [dict(row) for row in validation["books"]],
        "suppliers": [dict(row) for row in validation["suppliers"]],
    }
    books_by_id = {row["id"]: row for row in corrupted["books"]}
    suppliers_by_id = {row["id"]: row for row in corrupted["suppliers"]}
    supplier_rows_by_vendor_invoice = defaultdict(set)
    for supplier in corrupted["suppliers"]:
        supplier_rows_by_vendor_invoice[
            (normalize_identifier(supplier["vendor"]), normalize_identifier(supplier["invoice"]))
        ].add(supplier["id"])

    duplicate_families = {
        row["family_id"]
        for row in validation["answer_key"]
        if row["scenario"] == "duplicate_supplier" and row.get("family_id")
    }
    transposed_books = {}
    skipped = Counter()
    used_transpositions = set()
    for book_id, supplier_id in sorted(truth_pairs(validation["answer_key"])):
        book = books_by_id[book_id]
        supplier = suppliers_by_id[supplier_id]
        if book.get("family_id") in duplicate_families:
            skipped["duplicate_family"] += 1
            continue
        if normalize_identifier(book["invoice"]) != normalize_identifier(supplier["invoice"]):
            skipped["invoice_not_exact_before_noise"] += 1
            continue
        changed_invoice = transpose_invoice(supplier["invoice"])
        if changed_invoice is None:
            skipped["no_adjacent_distinct_digits"] += 1
            continue
        vendor_key = normalize_identifier(supplier["vendor"])
        collision_key = (vendor_key, changed_invoice)
        existing_ids = supplier_rows_by_vendor_invoice.get(collision_key, set())
        if existing_ids - {supplier_id} or collision_key in used_transpositions:
            skipped["transposition_collision"] += 1
            continue
        supplier["invoice"] = changed_invoice
        used_transpositions.add(collision_key)
        transposed_books[book_id] = supplier_id

    if train_transpositions:
        raise ValueError(
            f"adjacent digit transposition already occurs in {train_transpositions} "
            "training positive pairs; noise is not held out"
        )
    return corrupted, transposed_books, skipped, train_transpositions


def target_metrics(
    name,
    target_books,
    truth_pairs_set,
    assignments,
    scores_by_book,
    scenario_by_book,
    reviews=None,
):
    true_positives = 0
    false_positives = 0
    review_count = 0
    by_scenario = defaultdict(Counter)
    for book_id, true_supplier_id in target_books.items():
        scenario = scenario_by_book.get(book_id, "unclassified")
        by_scenario[scenario]["total"] += 1
        assigned = assignments.get(book_id)
        if assigned is not None and assigned[1] >= ACCEPT_THRESHOLD:
            if (book_id, assigned[0]) in truth_pairs_set:
                true_positives += 1
                by_scenario[scenario]["matched"] += 1
            else:
                false_positives += 1
                by_scenario[scenario]["missed"] += 1
        elif (
            (assigned is not None and assigned[1] > REJECT_THRESHOLD)
            or scores_by_book.get(book_id, 0.0) > REJECT_THRESHOLD
            or (reviews is not None and book_id in reviews)
        ):
            review_count += 1
            by_scenario[scenario]["review"] += 1
        else:
            by_scenario[scenario]["rejected"] += 1

    total = len(target_books)
    false_negatives = total - true_positives
    accepted = true_positives + false_positives
    precision = true_positives / accepted if accepted else 0.0
    recall = true_positives / total if total else 0.0
    print(
        f"{name}: target={total}, TP={true_positives}, FP={false_positives}, "
        f"FN={false_negatives}, precision={precision:.4f}, recall={recall:.4f}, "
        f"review={review_count} ({review_count / total if total else 0:.4f})"
    )
    for scenario in sorted(by_scenario):
        counts = by_scenario[scenario]
        print(
            f"  {scenario}: auto-match recall="
            f"{counts['matched'] / counts['total'] if counts['total'] else 0:.4f}, "
            f"review={counts['review']}"
        )
    return true_positives, false_positives, false_negatives, review_count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--negatives-per-book", type=int, default=3)
    args = parser.parse_args()

    total_start = time.perf_counter()
    stage_start = time.perf_counter()
    train = load_split(args.splits_dir.resolve() / "train")
    validation = load_split(args.splits_dir.resolve() / "validation")
    split_load_seconds = time.perf_counter() - stage_start

    stage_start = time.perf_counter()
    corrupted, target_books, skipped, train_transpositions = heldout_transposition_target(
        train, validation
    )
    transform_seconds = time.perf_counter() - stage_start
    if not target_books:
        raise ValueError("no eligible validation records for the held-out transposition")

    stage_start = time.perf_counter()
    baseline_matches, baseline_reviews, _ = match_records(
        corrupted["books"], corrupted["suppliers"]
    )
    baseline_seconds = time.perf_counter() - stage_start
    baseline_assignments = {
        book_id: (result["supplier_id"], 1.0)
        for book_id, result in baseline_matches.items()
    }

    baseline_pairs = {
        (book_id, result["supplier_id"])
        for book_id, result in baseline_matches.items()
    }
    stage_start = time.perf_counter()
    pairs = build_candidate_pairs(
        corrupted,
        args.seed,
        args.negatives_per_book,
        extra_pairs=baseline_pairs,
    )
    candidate_seconds = time.perf_counter() - stage_start

    stage_start = time.perf_counter()
    matrix, labels = build_matrix(pairs, corrupted)
    feature_seconds = time.perf_counter() - stage_start
    truth = truth_pairs(corrupted["answer_key"])

    logistic = joblib.load(args.artifact_dir.resolve() / "logistic_regression.joblib")
    stage_start = time.perf_counter()
    logistic_scores = [float(row[1]) for row in logistic.predict_proba(matrix)]
    logistic_score_seconds = time.perf_counter() - stage_start
    stage_start = time.perf_counter()
    logistic_assignments = assign_one_to_one(
        pairs, logistic_scores, corrupted["books"], corrupted["suppliers"]
    )
    logistic_assignment_seconds = time.perf_counter() - stage_start
    logistic_score_by_book = defaultdict(float)
    for (book_id, _), score in zip(pairs, logistic_scores):
        logistic_score_by_book[book_id] = max(logistic_score_by_book[book_id], score)

    gradient_path = args.artifact_dir.resolve() / "hist_gradient_boosting.joblib"
    gradient = joblib.load(gradient_path) if gradient_path.exists() else None
    gradient_results = None
    if gradient is not None:
        stage_start = time.perf_counter()
        gradient_scores = [float(row[1]) for row in gradient.predict_proba(matrix)]
        gradient_score_seconds = time.perf_counter() - stage_start
        stage_start = time.perf_counter()
        gradient_assignments = assign_one_to_one(
            pairs, gradient_scores, corrupted["books"], corrupted["suppliers"]
        )
        gradient_assignment_seconds = time.perf_counter() - stage_start
        gradient_score_by_book = defaultdict(float)
        for (book_id, _), score in zip(pairs, gradient_scores):
            gradient_score_by_book[book_id] = max(gradient_score_by_book[book_id], score)
        gradient_results = (
            gradient_assignments,
            gradient_score_by_book,
            gradient_score_seconds,
            gradient_assignment_seconds,
        )

    scenarios = {
        row["books_id"]: row["scenario"]
        for row in validation["answer_key"]
        if row["books_id"] in target_books
    }
    scenario_counts = Counter(scenarios.values())
    print("M15 held-out robustness analysis (synthetic validation data)")
    print("Noise: swap one adjacent pair of distinct invoice digits")
    print(f"Held-out noise found in training positive pairs: {train_transpositions}")
    print(f"Eligible transposed books: {len(target_books)}; skipped: {dict(skipped)}")
    print(f"Target original scenarios: {dict(sorted(scenario_counts.items()))}")
    print(
        f"Validation source records: books={len(validation['books'])}, "
        f"suppliers={len(validation['suppliers'])}"
    )
    print(f"Validation candidate pairs: {len(pairs)}; labeled positives: {sum(labels)}")
    print(f"Thresholds: accept={ACCEPT_THRESHOLD:.2f}, reject={REJECT_THRESHOLD:.2f}")
    target_metrics(
        "rules",
        target_books,
        truth,
        baseline_assignments,
        {},
        scenarios,
        reviews=baseline_reviews,
    )
    target_metrics(
        "logistic_regression",
        target_books,
        truth,
        logistic_assignments,
        logistic_score_by_book,
        scenarios,
    )
    if gradient_results is not None:
        target_metrics(
            "hist_gradient_boosting",
            target_books,
            truth,
            gradient_results[0],
            gradient_results[1],
            scenarios,
        )
    print("Stage timings (seconds):")
    print(f"  load train+validation: {split_load_seconds:.3f}")
    print(f"  construct held-out noise: {transform_seconds:.3f}")
    print(f"  rules baseline: {baseline_seconds:.3f}")
    print(f"  candidate generation: {candidate_seconds:.3f}")
    print(f"  shared feature generation: {feature_seconds:.3f}")
    print(f"  logistic prediction: {logistic_score_seconds:.3f}")
    print(f"  logistic assignment: {logistic_assignment_seconds:.3f}")
    if gradient_results is not None:
        print(f"  gradient prediction: {gradient_results[2]:.3f}")
        print(f"  gradient assignment: {gradient_results[3]:.3f}")
    print(f"  total elapsed: {time.perf_counter() - total_start:.3f}")
    print(f"Hardware: {platform.platform()}; {platform.processor()}; {os.cpu_count()} logical CPUs")
    print("Test split loaded: no")


if __name__ == "__main__":
    main()
