"""Train a logistic pair scorer on train data and compare on validation only."""

import argparse
import json
import random
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import joblib
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression

try:
    from .decision_zones import (
        ACCEPT_THRESHOLD as ZONE_ACCEPT,
        REJECT_THRESHOLD as ZONE_REJECT,
        MIN_AUTO_ACCEPT_PRECISION_TARGET,
    )
    from .evaluate_matcher import match_records
    from .features import FEATURE_NAMES, build_pair_features, normalize_identifier
except ImportError:
    from decision_zones import (
        ACCEPT_THRESHOLD as ZONE_ACCEPT,
        REJECT_THRESHOLD as ZONE_REJECT,
        MIN_AUTO_ACCEPT_PRECISION_TARGET,
    )
    from evaluate_matcher import match_records
    from features import FEATURE_NAMES, build_pair_features, normalize_identifier

DEFAULT_SPLITS_DIR = Path(__file__).resolve().parent / "data" / "splits"
DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
BINARY_THRESHOLD = 0.50


def read_csv(path):
    import csv

    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_split(split_dir):
    return {
        "books": read_csv(split_dir / "books.csv"),
        "suppliers": read_csv(split_dir / "supplier.csv"),
        "answer_key": read_csv(split_dir / "answer_key.csv"),
    }


def truth_pairs(answer_key):
    return {
        (row["books_id"], row["supplier_id"])
        for row in answer_key
        if row["truth"] == "match" and row["books_id"] and row["supplier_id"]
    }


def build_candidate_pairs(data, seed, negatives_per_book, extra_pairs=()):
    """Keep all labeled positives/hard negatives plus sampled same-vendor negatives."""
    books = data["books"]
    suppliers = data["suppliers"]
    answer_key = data["answer_key"]
    books_by_id = {row["id"]: row for row in books}
    suppliers_by_id = {row["id"]: row for row in suppliers}
    if len(books_by_id) != len(books) or len(suppliers_by_id) != len(suppliers):
        raise ValueError("source record IDs must be unique")

    positive_pairs = truth_pairs(answer_key)
    candidates = set(positive_pairs)
    for row in answer_key:
        if row["truth"] == "no_partner" and row["books_id"] and row["supplier_id"]:
            candidates.add((row["books_id"], row["supplier_id"]))

    # Duplicate suppliers have no books_id in the answer key. Their M06 family ID
    # links them to the books record, so keep each duplicate as a hard negative.
    books_by_family = defaultdict(list)
    for book in books:
        books_by_family[book["family_id"]].append(book)
    for row in answer_key:
        if row["scenario"] == "duplicate_supplier" and row["supplier_id"]:
            for book in books_by_family[row["family_id"]]:
                candidates.add((book["id"], row["supplier_id"]))

    candidates.update(extra_pairs)

    suppliers_by_vendor = defaultdict(list)
    for supplier in suppliers:
        vendor_norm = normalize_identifier(supplier["vendor"])
        suppliers_by_vendor[vendor_norm].append(supplier)

    rng = random.Random(seed)
    for book in books:
        book_id = book["id"]
        book_family = book["family_id"]
        vendor_norm = normalize_identifier(book["vendor"])
        pool = suppliers_by_vendor.get(vendor_norm, [])
        if not pool:
            continue

        added = 0
        attempts = 0
        maximum_attempts = max(50, negatives_per_book * 50)
        while added < negatives_per_book and attempts < maximum_attempts:
            attempts += 1
            supplier = rng.choice(pool)
            pair = (book_id, supplier["id"])
            if supplier["family_id"] == book_family or pair in candidates:
                continue
            candidates.add(pair)
            added += 1

    for book_id, supplier_id in candidates:
        if book_id not in books_by_id or supplier_id not in suppliers_by_id:
            raise ValueError(
                f"candidate pair references missing records: {book_id}, {supplier_id}"
            )
    return sorted(candidates)


def build_matrix(pairs, data):
    books_by_id = {row["id"]: row for row in data["books"]}
    suppliers_by_id = {row["id"]: row for row in data["suppliers"]}
    labels_positive = truth_pairs(data["answer_key"])
    matrix = []
    labels = []
    for book_id, supplier_id in pairs:
        features = build_pair_features(
            books_by_id[book_id],
            suppliers_by_id[supplier_id],
        )
        # Decimal arithmetic stays exact in feature construction. Convert only
        # at the scikit-learn numeric-matrix boundary.
        matrix.append([float(features[name]) for name in FEATURE_NAMES])
        labels.append(int((book_id, supplier_id) in labels_positive))
    return matrix, labels


def pair_metrics(labels, predictions):
    true_positives = sum(
        actual == 1 and predicted == 1
        for actual, predicted in zip(labels, predictions)
    )
    false_positives = sum(
        actual == 0 and predicted == 1
        for actual, predicted in zip(labels, predictions)
    )
    false_negatives = sum(
        actual == 1 and predicted == 0
        for actual, predicted in zip(labels, predictions)
    )
    precision = (
        true_positives / (true_positives + false_positives)
        if true_positives + false_positives else 0.0
    )
    recall = (
        true_positives / (true_positives + false_negatives)
        if true_positives + false_negatives else 0.0
    )
    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": precision,
        "recall": recall,
    }


def decision_zone_metrics(pairs, labels, probabilities):
    accepted = [
        index for index, score in enumerate(probabilities)
        if score >= ZONE_ACCEPT
    ]
    reviewed = [
        index for index, score in enumerate(probabilities)
        if ZONE_REJECT < score < ZONE_ACCEPT
    ]
    rejected = [
        index for index, score in enumerate(probabilities)
        if score <= ZONE_REJECT
    ]
    accepted_true_positives = sum(labels[index] for index in accepted)
    total_true_positives = sum(labels)
    return {
        "accept_threshold": ZONE_ACCEPT,
        "reject_threshold": ZONE_REJECT,
        "accepted_pair_count": len(accepted),
        "reviewed_pair_count": len(reviewed),
        "rejected_pair_count": len(rejected),
        "auto_accept_precision": (
            accepted_true_positives / len(accepted) if accepted else 0.0
        ),
        "auto_accept_recall": (
            accepted_true_positives / total_true_positives
            if total_true_positives else 0.0
        ),
        "coverage": (
            (len(accepted) + len(rejected)) / len(pairs) if pairs else 0.0
        ),
        "review_rate": len(reviewed) / len(pairs) if pairs else 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--splits-dir",
        type=Path,
        default=DEFAULT_SPLITS_DIR,
        help="M06 folder containing train and validation directories",
    )
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=DEFAULT_ARTIFACT_DIR,
        help="folder for the trained model and metadata",
    )
    parser.add_argument(
        "--negatives-per-book",
        type=int,
        default=3,
        help="sampled same-vendor negatives per books record (default: 3)",
    )
    parser.add_argument("--include-gradient-boosting", action="store_true", help="also run the optional M09 comparison")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.negatives_per_book < 0:
        parser.error("--negatives-per-book cannot be negative")

    train_data = load_split(args.splits_dir.resolve() / "train")
    validation_data = load_split(args.splits_dir.resolve() / "validation")
    # Intentionally do not load or inspect the test split.

    training_pairs = build_candidate_pairs(
        train_data,
        args.seed,
        args.negatives_per_book,
    )
    validation_baseline_matches, validation_reviews, _ = match_records(
        validation_data["books"],
        validation_data["suppliers"],
    )
    baseline_pairs = {
        (book_id, result["supplier_id"])
        for book_id, result in validation_baseline_matches.items()
    }
    validation_pairs = build_candidate_pairs(
        validation_data,
        args.seed,
        args.negatives_per_book,
        extra_pairs=baseline_pairs,
    )

    x_train, y_train = build_matrix(training_pairs, train_data)
    x_validation, y_validation = build_matrix(validation_pairs, validation_data)
    if len(set(y_train)) < 2:
        raise ValueError("training split must contain positive and negative pairs")

    model = LogisticRegression(
        class_weight="balanced",
        max_iter=1000,
        random_state=args.seed,
    )
    model.fit(x_train, y_train)

    model_probabilities = [
        probability[1]
        for probability in model.predict_proba(x_validation)
    ]
    model_binary_predictions = [
        int(probability >= BINARY_THRESHOLD)
        for probability in model_probabilities
    ]
    model_metrics = pair_metrics(y_validation, model_binary_predictions)

    baseline_pair_predictions = [
        int(pair in baseline_pairs)
        for pair in validation_pairs
    ]
    baseline_metrics = pair_metrics(y_validation, baseline_pair_predictions)

    review_pairs = {
        (book_id, supplier_id)
        for book_id, review in validation_reviews.items()
        for supplier_id in review["supplier_ids"]
    }
    baseline_review_rate = (
        sum(pair in review_pairs for pair in validation_pairs) / len(validation_pairs)
        if validation_pairs else 0.0
    )
    model_review_rate = (
        sum(
            ZONE_REJECT < probability < ZONE_ACCEPT
            for probability in model_probabilities
        ) / len(validation_pairs)
        if validation_pairs else 0.0
    )
    zone_metrics = decision_zone_metrics(
        validation_pairs,
        y_validation,
        model_probabilities,
    )

    gradient_model = None
    gradient_probabilities = None
    gradient_metrics = None
    gradient_review_rate = None
    gradient_zone_metrics = None
    if args.include_gradient_boosting:
        gradient_model = HistGradientBoostingClassifier(
            class_weight="balanced",
            early_stopping=False,
            learning_rate=0.08,
            max_iter=150,
            max_leaf_nodes=31,
            random_state=args.seed,
        )
        gradient_model.fit(x_train, y_train)
        gradient_probabilities = [
            probability[1]
            for probability in gradient_model.predict_proba(x_validation)
        ]
        gradient_predictions = [
            int(probability >= BINARY_THRESHOLD)
            for probability in gradient_probabilities
        ]
        gradient_metrics = pair_metrics(y_validation, gradient_predictions)
        gradient_review_rate = (
            sum(
                ZONE_REJECT < probability < ZONE_ACCEPT
                for probability in gradient_probabilities
            ) / len(validation_pairs)
            if validation_pairs else 0.0
        )
        gradient_zone_metrics = decision_zone_metrics(
            validation_pairs,
            y_validation,
            gradient_probabilities,
        )
        perm = permutation_importance(
            gradient_model,
            x_validation,
            y_validation,
            n_repeats=3,
            random_state=args.seed,
            n_jobs=1,
        )
        raw_imp = [max(0.0, float(v)) for v in perm.importances_mean]
        imp_total = sum(raw_imp) or 1.0
        gradient_feature_importances = {
            name: round(val / imp_total, 6)
            for name, val in zip(FEATURE_NAMES, raw_imp)
        }

    artifact_dir = args.artifact_dir.resolve()
    artifact_dir.mkdir(parents=True, exist_ok=True)
    model_path = artifact_dir / "logistic_regression.joblib"
    gradient_model_path = artifact_dir / "hist_gradient_boosting.joblib"
    metadata_path = artifact_dir / "logistic_regression_metadata.json"
    joblib.dump(model, model_path)
    if gradient_model is not None:
        joblib.dump(gradient_model, gradient_model_path)

    train_class_counts = Counter(y_train)
    validation_class_counts = Counter(y_validation)
    metadata = {
        "model_version": "M08-logistic-v1",
        "training_date": date.today().isoformat(),
        "algorithm": "scikit-learn LogisticRegression",
        "scikit_learn_version": sklearn.__version__,
        "feature_names": list(FEATURE_NAMES),
        "trained_on": "train split only",
        "evaluated_on": "validation split only",
        "test_split_used": False,
        "seed": args.seed,
        "negative_sampling": {
            "same_vendor_negatives_per_book": args.negatives_per_book,
            "explicit_lookalike_negatives_included": True,
            "duplicate_supplier_negatives_included": True,
        },
        "pair_counts": {
            "training": {
                "total": len(training_pairs),
                "positive": train_class_counts[1],
                "negative": train_class_counts[0],
            },
            "validation": {
                "total": len(validation_pairs),
                "positive": validation_class_counts[1],
                "negative": validation_class_counts[0],
            },
        },
        "comparison": {
            "binary_threshold": BINARY_THRESHOLD,
            "rules": baseline_metrics,
            "logistic_regression": model_metrics,
            "rules_review_pair_rate": baseline_review_rate,
            "model_provisional_zone_review_pair_rate": model_review_rate,
            "model_provisional_zones": zone_metrics,
        },
        "decision_policy": {
            "accept_threshold": ZONE_ACCEPT,
            "reject_threshold": ZONE_REJECT,
            "minimum_auto_accept_precision_target": MIN_AUTO_ACCEPT_PRECISION_TARGET,
            "selected_on": "validation split",
            "test_split_used": False,
        },
        "optional_gradient_boosting": (
            {
                "model_version": "M09-hist-gradient-boosting-v1",
                "algorithm": "HistGradientBoostingClassifier",
                "training_parameters": {
                    "learning_rate": 0.08,
                    "max_iter": 150,
                    "max_leaf_nodes": 31,
                    "class_weight": "balanced",
                    "early_stopping": False,
                },
                "binary_threshold": BINARY_THRESHOLD,
                "metrics": gradient_metrics,
                "review_pair_rate": gradient_review_rate,
                "provisional_zones": gradient_zone_metrics,
                "feature_importances": gradient_feature_importances,
                "test_split_used": False,
            }
            if gradient_model is not None else None
        ),
        "coefficients": {
            name: float(value)
            for name, value in zip(FEATURE_NAMES, model.coef_[0])
        },
        "intercept": float(model.intercept_[0]),
        "candidate_note": (
            "Validation uses all labeled positives and explicit hard negatives, "
            "the baseline's predicted pairs, plus seeded same-vendor sampled negatives. "
            "Pair metrics apply to this candidate set; one-to-one model assignment is M11."
        ),
    }
    metadata_path.write_text(
        json.dumps(metadata, indent=2) + "\n",
        encoding="utf-8",
    )

    print("Deltrix M08 logistic regression (synthetic data)")
    print(f"Training pairs: {len(training_pairs)} ({train_class_counts[1]} positive, {train_class_counts[0]} negative)")
    print(f"Validation candidate pairs: {len(validation_pairs)} ({validation_class_counts[1]} positive, {validation_class_counts[0]} negative)")
    print("Validation comparison (same candidate pairs; binary threshold 0.50):")
    print("  method                    precision  recall   review_rate")
    comparison_rows = [
        ("rules", baseline_metrics, baseline_review_rate),
        ("logistic regression", model_metrics, model_review_rate),
    ]
    if gradient_metrics is not None:
        comparison_rows.append(
            ("hist gradient boosting", gradient_metrics, gradient_review_rate)
        )
    for method_name, metrics, review_rate in comparison_rows:
        print(
            f"  {method_name:<25} {metrics['precision']:.3f}      "
            f"{metrics['recall']:.3f}    {review_rate:.4f}"
        )
    print(
        "Selected decision zones (0.30 reject / 0.90 accept): "
        f"auto-accept precision={zone_metrics['auto_accept_precision']:.3f}, "
        f"recall={zone_metrics['auto_accept_recall']:.3f}, "
        f"coverage={zone_metrics['coverage']:.3f}, "
        f"review_rate={zone_metrics['review_rate']:.3f}"
    )
    print("Test split loaded: no")
    print(f"Model: {model_path}")
    if gradient_model is not None:
        print(f"Gradient-boosting model: {gradient_model_path}")
    print(f"Metadata: {metadata_path}")


if __name__ == "__main__":
    main()
