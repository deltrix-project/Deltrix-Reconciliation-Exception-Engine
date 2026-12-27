"""Analyze validation false positives and false negatives by scenario."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import joblib

try:
    from .evaluate_matcher import match_records
    from .features import build_pair_features
    from .train_model import build_candidate_pairs, build_matrix, load_split
except ImportError:
    from evaluate_matcher import match_records
    from features import build_pair_features
    from train_model import build_candidate_pairs, build_matrix, load_split

DEFAULT_SPLITS_DIR = Path(__file__).resolve().parent / "data" / "splits"
DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts" / "m08"


def analyze(labels, predictions, pairs, scenario_by_book):
    by_scenario = defaultdict(Counter)
    examples = defaultdict(list)
    for index, ((book_id, supplier_id), actual, predicted) in enumerate(
        zip(pairs, labels, predictions)
    ):
        if actual == predicted:
            continue
        error_type = "false_positive" if predicted else "false_negative"
        scenario = scenario_by_book.get(book_id, "unclassified")
        by_scenario[scenario][error_type] += 1
        examples[error_type].append((scenario, book_id, supplier_id, index))
    return by_scenario, examples


def print_examples(name, errors, pairs, data, scores=None, limit=5):
    books_by_id = {row["id"]: row for row in data["books"]}
    suppliers_by_id = {row["id"]: row for row in data["suppliers"]}
    print(f"  {name} examples (up to {limit} per error type):")
    for error_type in ("false_positive", "false_negative"):
        items = sorted(errors[error_type])[:limit]
        if not items:
            print(f"    {error_type}: none")
            continue
        for scenario, book_id, supplier_id, index in items:
            features = build_pair_features(
                books_by_id[book_id],
                suppliers_by_id[supplier_id],
            )
            score_text = (
                f", score={scores[index]:.4f}" if scores is not None else ""
            )
            print(
                f"    {error_type} scenario={scenario}, books={book_id}, "
                f"supplier={supplier_id}{score_text}, "
                f"invoice_similarity={features['invoice_similarity']}, "
                f"invoice_exact={features['invoice_exact']}, "
                f"amount_gap={features['amount_gap_rupees']}, "
                f"date_gap_days={features['date_gap_days']}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--negatives-per-book", type=int, default=3)
    args = parser.parse_args()

    # Only validation is loaded. The test split is not opened.
    validation = load_split(args.splits_dir.resolve() / "validation")
    baseline_matches, _, _ = match_records(
        validation["books"],
        validation["suppliers"],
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

    scenario_by_book = {
        row["books_id"]: row["scenario"]
        for row in validation["answer_key"]
        if row["books_id"]
    }

    rules_predictions = [int(pair in baseline_pairs) for pair in pairs]
    logistic = joblib.load(args.artifact_dir.resolve() / "logistic_regression.joblib")
    gradient = joblib.load(args.artifact_dir.resolve() / "hist_gradient_boosting.joblib")
    logistic_scores = [row[1] for row in logistic.predict_proba(matrix)]
    gradient_scores = [row[1] for row in gradient.predict_proba(matrix)]
    predictions = {
        "rules": (rules_predictions, None),
        "logistic_regression": (
            [int(score >= 0.50) for score in logistic_scores],
            logistic_scores,
        ),
        "hist_gradient_boosting": (
            [int(score >= 0.50) for score in gradient_scores],
            gradient_scores,
        ),
    }

    print("M10 validation error analysis (synthetic sampled candidate pairs)")
    print(f"Candidate pairs: {len(pairs)}; positive pairs: {sum(labels)}")
    for method, (method_predictions, scores) in predictions.items():
        by_scenario, examples = analyze(
            labels,
            method_predictions,
            pairs,
            scenario_by_book,
        )
        fp_count = sum(counts["false_positive"] for counts in by_scenario.values())
        fn_count = sum(counts["false_negative"] for counts in by_scenario.values())
        print(f"{method}: false positives={fp_count}, false negatives={fn_count}")
        for scenario in sorted(by_scenario):
            counts = by_scenario[scenario]
            if counts["false_positive"] or counts["false_negative"]:
                print(
                    f"  {scenario}: FP={counts['false_positive']}, "
                    f"FN={counts['false_negative']}"
                )
        print_examples(method, examples, pairs, validation, scores=scores)

    print("Test split loaded: no")


if __name__ == "__main__":
    main()
