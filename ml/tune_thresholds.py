"""Show validation tradeoffs for provisional accept and reject thresholds."""

import argparse
from pathlib import Path

import joblib

try:
    from .decision_zones import REJECT_THRESHOLD
    from .evaluate_matcher import match_records
    from .train_model import build_candidate_pairs, build_matrix, load_split, truth_pairs
    from .assign_matches import assign_one_to_one
except ImportError:
    from decision_zones import REJECT_THRESHOLD
    from evaluate_matcher import match_records
    from train_model import build_candidate_pairs, build_matrix, load_split, truth_pairs
    from assign_matches import assign_one_to_one

DEFAULT_SPLITS_DIR = Path(__file__).resolve().parent / "data" / "splits"
DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts" / "m08"
ACCEPT_THRESHOLDS = (0.50, 0.70, 0.80, 0.90, 0.95, 0.99, 1.00)


def summarize(assigned, pairs, scores, validation, accept_threshold, reject_threshold):
    truth = truth_pairs(validation["answer_key"])
    accepted = {
        (book_id, supplier_id)
        for book_id, (supplier_id, score) in assigned.items()
        if score >= accept_threshold
    }
    true_positives = len(accepted & truth)
    false_positives = len(accepted) - true_positives
    unmatched = len(validation["books"]) - len(assigned)
    assigned_review = len(assigned) - len(accepted)
    best_score_by_book = {}
    for (book_id, _), score in zip(pairs, scores):
        best_score_by_book[book_id] = max(
            best_score_by_book.get(book_id, 0.0), float(score)
        )
    unmatched_review = sum(
        book["id"] not in assigned
        and best_score_by_book.get(book["id"], 0.0) > reject_threshold
        for book in validation["books"]
    )
    review = assigned_review + unmatched_review
    rejected = len(validation["books"]) - len(accepted) - review
    return {
        "accepted": len(accepted),
        "unmatched": unmatched,
        "review": review,
        "false_positives": false_positives,
        "precision": true_positives / len(accepted) if accepted else 0.0,
        "recall": true_positives / len(truth) if truth else 0.0,
        "coverage": (len(accepted) + rejected) / len(validation["books"]),
        "review_rate": review / len(validation["books"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--negatives-per-book", type=int, default=3)
    parser.add_argument("--reject-threshold", type=float, default=REJECT_THRESHOLD)
    args = parser.parse_args()

    validation = load_split(args.splits_dir.resolve() / "validation")
    baseline_matches, _, _ = match_records(validation["books"], validation["suppliers"])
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
    matrix, _ = build_matrix(pairs, validation)
    models = {
        "logistic_regression": joblib.load(
            args.artifact_dir.resolve() / "logistic_regression.joblib"
        ),
        "hist_gradient_boosting": joblib.load(
            args.artifact_dir.resolve() / "hist_gradient_boosting.joblib"
        ),
    }
    print("M12 validation threshold profile (synthetic data)")
    print(
        f"candidate_pairs={len(pairs)}, books={len(validation['books'])}, "
        f"reject_threshold={args.reject_threshold:.2f} (selected)"
    )
    print("accept  precision  recall  auto_accept  review  unmatched  coverage  review_rate  FP")
    for name, model in models.items():
        scores = [row[1] for row in model.predict_proba(matrix)]
        assignments = assign_one_to_one(
            pairs,
            scores,
            validation["books"],
            validation["suppliers"],
            reject_threshold=args.reject_threshold,
        )
        print(f"{name}:")
        for accept_threshold in ACCEPT_THRESHOLDS:
            metrics = summarize(
                assignments,
                pairs,
                scores,
                validation,
                accept_threshold,
                args.reject_threshold,
            )
            print(
                f"  {accept_threshold:.2f}    {metrics['precision']:.4f}     "
                f"{metrics['recall']:.4f}  {metrics['accepted']:>10}  "
                f"{metrics['review']:>6}  {metrics['unmatched']:>9}  "
                f"{metrics['coverage']:.4f}    {metrics['review_rate']:.4f}  "
                f"{metrics['false_positives']}"
            )
    print("Test split loaded: no")


if __name__ == "__main__":
    main()
