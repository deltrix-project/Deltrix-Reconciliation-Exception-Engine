"""Score same-vendor candidates and write the M13 offline scores CSV."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import joblib
import numpy as np

try:
    from .assign_matches import assign_score_matrix
    from .decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD, classify_score
    from .features import FEATURE_NAMES, build_pair_features, normalize_identifier
    from .features_v3 import FEATURE_NAMES_V3, build_block_features_v3, build_pair_features_v3
except ImportError:
    from assign_matches import assign_score_matrix
    from decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD, classify_score
    from features import FEATURE_NAMES, build_pair_features, normalize_identifier
    from features_v3 import FEATURE_NAMES_V3, build_block_features_v3, build_pair_features_v3

ML_DIR = Path(__file__).resolve().parent
REPO_ROOT = ML_DIR.parent
V3_DIR = ML_DIR / "artifacts" / "v3"
DEFAULT_BOOKS = (
    ML_DIR / "data" / "50k" / "books.csv"
    if (ML_DIR / "data" / "50k" / "books.csv").is_file()
    else REPO_ROOT / "sample-data" / "synthetic" / "books.csv"
)
DEFAULT_SUPPLIERS = (
    ML_DIR / "data" / "50k" / "supplier.csv"
    if (ML_DIR / "data" / "50k" / "supplier.csv").is_file()
    else REPO_ROOT / "sample-data" / "synthetic" / "supplier.csv"
)
DEFAULT_MODEL = (
    ML_DIR / "artifacts" / "m08" / "logistic_regression.joblib"
    if (ML_DIR / "artifacts" / "m08" / "logistic_regression.joblib").is_file()
    else V3_DIR / "scorer-v3-hgb-20261213.joblib"
)
DEFAULT_METADATA = (
    ML_DIR / "artifacts" / "m08" / "logistic_regression_metadata.json"
    if (ML_DIR / "artifacts" / "m08" / "logistic_regression.joblib").is_file()
    else V3_DIR / "scorer-v3-hgb-20261213_metadata.json"
)
DEFAULT_OUTPUT = ML_DIR / "data" / "offline_scores.csv"
REQUIRED_FIELDS = ("id", "vendor", "invoice", "date", "amount")
OUTPUT_FIELDS = (
    "books_id",
    "supplier_id",
    "score",
    "zone",
    "reasons",
    "model_version",
)


def load_csv(path, label):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not set(REQUIRED_FIELDS).issubset(reader.fieldnames):
            raise ValueError(
                f"{label} CSV must include these columns: {', '.join(REQUIRED_FIELDS)}"
            )
        records = list(reader)
    ids = [record["id"] for record in records]
    if any(not value for value in ids) or len(ids) != len(set(ids)):
        raise ValueError(f"{label} record IDs must be present and unique")
    return records


def explain_pair(
    book,
    supplier,
    model,
    feature_names,
    feature_set_version="v1",
    feature_importances=None,
    v3_vector=None,
):
    if feature_set_version == "v3" and v3_vector is not None:
        importances = feature_importances or {}
        contributions = [
            (
                name,
                float(importances.get(name, 0.0)) * float(v3_vector[index]),
            )
            for index, name in enumerate(feature_names)
        ]
    else:
        features = build_pair_features(book, supplier)
        weights = model.coef_[0] if hasattr(model, "coef_") else [0.0] * len(feature_names)
        contributions = [
            (
                name,
                float(weights[index]) * float(features[name]),
            )
            for index, name in enumerate(feature_names)
        ]
    strongest = sorted(contributions, key=lambda item: abs(item[1]), reverse=True)[:2]
    return "; ".join(f"{name} ({value:+.3f})" for name, value in strongest)


def score_vendor_block(books, suppliers, model, feature_names, batch_size, feature_set_version="v1"):
    book_ids = [book["id"] for book in books]
    supplier_ids = [supplier["id"] for supplier in suppliers]
    v3_vectors = {}
    if feature_set_version == "v3":
        cands, X_list, _ = build_block_features_v3(books, suppliers, return_pair_dicts=False)
        scores = np.zeros((len(books), len(suppliers)), dtype=float)
        if X_list:
            probs = np.clip(model.predict_proba(np.asarray(X_list, dtype=np.float64))[:, 1], 0.0, 1.0)
            for (bi, si), p_val, x_vec in zip(cands, probs, X_list):
                scores[bi, si] = float(p_val)
                v3_vectors[(book_ids[bi], supplier_ids[si])] = x_vec
        total_pairs = len(cands)
    else:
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
                feature_rows.append([float(features[name]) for name in feature_names])
            probabilities = model.predict_proba(feature_rows)[:, 1]
            scores[book_indices, supplier_indices] = probabilities

    assignments, ambiguous = assign_score_matrix(
        book_ids,
        supplier_ids,
        scores,
        reject_threshold=REJECT_THRESHOLD,
    )
    best_by_book = {}
    for row, book in enumerate(books):
        best_column = int(np.argmax(scores[row]))
        best_by_book[book["id"]] = (
            supplier_ids[best_column],
            float(scores[row, best_column]),
        )
    return assignments, ambiguous, best_by_book, total_pairs, v3_vectors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--books", type=Path, default=DEFAULT_BOOKS)
    parser.add_argument("--suppliers", type=Path, default=DEFAULT_SUPPLIERS)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--batch-size", type=int, default=20000)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be at least 1")

    books = load_csv(args.books, "books")
    suppliers = load_csv(args.suppliers, "supplier")
    model = joblib.load(args.model)
    metadata = json.loads(args.metadata.read_text(encoding="utf-8"))
    model_version = metadata.get("model_version", "scorer-v3")
    feature_set_version = metadata.get(
        "feature_set_version",
        "v3" if tuple(metadata.get("feature_names", ())) == tuple(FEATURE_NAMES_V3) else "v1",
    )
    expected_features = FEATURE_NAMES_V3 if feature_set_version == "v3" else FEATURE_NAMES
    feature_names = metadata.get("feature_names", list(expected_features))
    if tuple(feature_names) != tuple(expected_features):
        raise ValueError("model metadata feature order does not match shared features")
    if hasattr(model, "coef_") and model.coef_.shape[1] != len(feature_names):
        raise ValueError("model coefficient count does not match metadata features")
    if hasattr(model, "n_features_in_") and model.n_features_in_ != len(feature_names):
        raise ValueError("model feature count does not match metadata features")
    feature_importances = metadata.get("feature_importances") or {}

    suppliers_by_vendor = defaultdict(list)
    books_by_vendor = defaultdict(list)
    for supplier in suppliers:
        suppliers_by_vendor[normalize_identifier(supplier["vendor"])].append(supplier)
    for book in books:
        books_by_vendor[normalize_identifier(book["vendor"])].append(book)

    suppliers_by_id = {supplier["id"]: supplier for supplier in suppliers}
    results = {}
    zone_counts = Counter()
    total_candidates = 0
    ambiguous_count = 0
    for vendor_key, block_books in books_by_vendor.items():
        block_suppliers = suppliers_by_vendor.get(vendor_key, [])
        if not block_suppliers:
            for book in block_books:
                results[book["id"]] = {
                    "books_id": book["id"],
                    "supplier_id": "",
                    "score": 0.0,
                    "zone": "REJECT",
                    "reasons": "no same-vendor supplier candidate",
                    "model_version": model_version,
                }
                zone_counts["REJECT"] += 1
            continue

        assignments, ambiguous, best_by_book, block_candidate_count, v3_vectors = score_vendor_block(
            block_books,
            block_suppliers,
            model,
            feature_names,
            args.batch_size,
            feature_set_version=feature_set_version,
        )
        total_candidates += block_candidate_count
        ambiguous_count += len(ambiguous)
        books_by_id = {book["id"]: book for book in block_books}
        for book in block_books:
            book_id = book["id"]
            assigned = assignments.get(book_id)
            if assigned is not None:
                supplier_id, score = assigned
                supplier = suppliers_by_id[supplier_id]
                zone = classify_score(score).upper()
                reasons = explain_pair(
                    book,
                    supplier,
                    model,
                    feature_names,
                    feature_set_version=feature_set_version,
                    feature_importances=feature_importances,
                    v3_vector=v3_vectors.get((book_id, supplier_id)),
                )
            else:
                supplier_id, score = best_by_book[book_id]
                supplier = suppliers_by_id[supplier_id]
                zone = (
                    "REVIEW"
                    if score > REJECT_THRESHOLD
                    else "REJECT"
                )
                reasons = explain_pair(
                    book,
                    supplier,
                    model,
                    feature_names,
                    feature_set_version=feature_set_version,
                    feature_importances=feature_importances,
                    v3_vector=v3_vectors.get((book_id, supplier_id)),
                )
                if book_id in ambiguous:
                    candidate_ids = ambiguous[book_id][1]
                    reasons = (
                        f"ambiguous equal-score candidates ({len(candidate_ids)}); "
                        f"{reasons}"
                    )
                elif zone == "REVIEW":
                    reasons = f"unmatched after one-to-one assignment; {reasons}"
                else:
                    reasons = f"best candidate below reject threshold; {reasons}"

            results[book_id] = {
                "books_id": book_id,
                "supplier_id": supplier_id if assigned is not None else "",
                "score": float(score),
                "zone": zone,
                "reasons": reasons,
                "model_version": model_version,
            }
            zone_counts[zone] += 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(results[book["id"]] for book in books)

    print("M13 offline scoring (synthetic input unless caller supplies otherwise)")
    print(f"Books: {len(books)}; suppliers: {len(suppliers)}")
    print(f"Same-vendor candidate pairs scored: {total_candidates}")
    print(f"Zones: ACCEPT={zone_counts['ACCEPT']}, REVIEW={zone_counts['REVIEW']}, REJECT={zone_counts['REJECT']}")
    print(f"Ambiguous books routed to review: {ambiguous_count}")
    print(f"Output: {args.output.resolve()}")
    print(f"Model version: {model_version}")


if __name__ == "__main__":
    main()
