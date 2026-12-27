"""Final synthetic evaluation on validation or, once, the sealed test split."""

import argparse
import csv
import json
import os
import platform
import time
from collections import Counter, defaultdict
from pathlib import Path

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

try:
    from .assign_matches import assign_score_matrix
    from .decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD
    from .evaluate_matcher import match_records
    from .features import FEATURE_NAMES, build_pair_features, normalize_identifier
except ImportError:
    from assign_matches import assign_score_matrix
    from decision_zones import ACCEPT_THRESHOLD, REJECT_THRESHOLD
    from evaluate_matcher import match_records
    from features import FEATURE_NAMES, build_pair_features, normalize_identifier

ML_DIR = Path(__file__).resolve().parent
DEFAULT_SPLITS_DIR = ML_DIR / "data" / "50k" / "splits"
DEFAULT_ARTIFACT_DIR = ML_DIR / "artifacts" / "m08"
DEFAULT_DOCS_DIR = ML_DIR.parent / "docs"
CSV_FIELDS = ("id", "vendor", "invoice", "date", "amount")
BATCH_SIZE = 20000


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_split(path):
    return {
        "books": read_csv(path / "books.csv"),
        "suppliers": read_csv(path / "supplier.csv"),
        "answer_key": read_csv(path / "answer_key.csv"),
    }


def score_block(block_books, block_suppliers, models, prediction_timings):
    book_ids = [row["id"] for row in block_books]
    supplier_ids = [row["id"] for row in block_suppliers]
    book_count = len(block_books)
    supplier_count = len(block_suppliers)
    pair_count = book_count * supplier_count
    score_matrices = {
        name: np.empty((book_count, supplier_count), dtype=float)
        for name in models
    }
    feature_seconds = 0.0

    for start in range(0, pair_count, BATCH_SIZE):
        flat_indices = np.arange(start, min(start + BATCH_SIZE, pair_count))
        book_indices, supplier_indices = np.divmod(flat_indices, supplier_count)
        feature_start = time.perf_counter()
        matrix = []
        for book_index, supplier_index in zip(book_indices, supplier_indices):
            features = build_pair_features(
                block_books[int(book_index)],
                block_suppliers[int(supplier_index)],
            )
            matrix.append([float(features[name]) for name in FEATURE_NAMES])
        feature_seconds += time.perf_counter() - feature_start

        for name, model in models.items():
            prediction_start = time.perf_counter()
            probabilities = model.predict_proba(matrix)[:, 1]
            prediction_timings[name] += time.perf_counter() - prediction_start
            score_matrices[name][book_indices, supplier_indices] = probabilities
    return book_ids, supplier_ids, score_matrices, pair_count, feature_seconds


def model_metrics(name, assigned, zones, truth, scenario_by_book, total_books):
    auto_matches = {
        book_id: supplier_id
        for book_id, (supplier_id, score) in assigned.items()
        if score >= ACCEPT_THRESHOLD
    }
    true_positives = sum(
        (book_id, supplier_id) in truth
        for book_id, supplier_id in auto_matches.items()
    )
    false_positives = len(auto_matches) - true_positives
    false_negatives = len(truth) - true_positives
    precision = true_positives / len(auto_matches) if auto_matches else 0.0
    recall = true_positives / len(truth) if truth else 0.0
    coverage = (
        (zones["ACCEPT"] + zones["REJECT"]) / total_books
        if total_books else 0.0
    )
    review_rate = zones["REVIEW"] / total_books if total_books else 0.0

    scenario_counts = defaultdict(Counter)
    for book_id, supplier_id in truth:
        scenario = scenario_by_book.get(book_id, "unclassified")
        scenario_counts[scenario]["truth"] += 1
        if auto_matches.get(book_id) == supplier_id:
            scenario_counts[scenario]["matched"] += 1
    scenario_recall = {
        scenario: values["matched"] / values["truth"]
        for scenario, values in sorted(scenario_counts.items())
    }
    return {
        "method": name,
        "auto_accepted": len(auto_matches),
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": precision,
        "recall": recall,
        "coverage": coverage,
        "review_rate": review_rate,
        "zone_counts": dict(zones),
        "scenario_recall": scenario_recall,
    }


def build_rule_result(data, truth, scenario_by_book):
    start = time.perf_counter()
    matches, reviews, pass_counts = match_records(data["books"], data["suppliers"])
    elapsed = time.perf_counter() - start
    assigned = {
        book_id: (result["supplier_id"], 1.0)
        for book_id, result in matches.items()
    }
    zones = Counter()
    zones["ACCEPT"] = len(matches)
    zones["REVIEW"] = len(reviews)
    zones["REJECT"] = len(data["books"]) - len(matches) - len(reviews)
    metrics = model_metrics(
        "rules",
        assigned,
        zones,
        truth,
        scenario_by_book,
        len(data["books"]),
    )
    return metrics, elapsed, pass_counts


def create_plots(results, split, docs_dir):
    figures_dir = docs_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    names = [row["method"] for row in results]
    labels = ["Rules" if name == "rules" else name.replace("_", "\n") for name in names]

    overall_path = figures_dir / f"m16-overall-{split}.png"
    fig, (metrics_ax, review_ax) = plt.subplots(1, 2, figsize=(13, 5))
    x = np.arange(len(names))
    width = 0.24
    for offset, metric, label in (
        (-width, "precision", "Precision"),
        (0, "recall", "Auto-match recall"),
        (width, "coverage", "Coverage"),
    ):
        values = [row[metric] for row in results]
        bars = metrics_ax.bar(x + offset, values, width, label=label)
        metrics_ax.bar_label(bars, fmt="%.4f", fontsize=8, padding=2)
    metrics_ax.set_ylim(0, 1.22)
    metrics_ax.set_ylabel("Rate")
    metrics_ax.set_title("Match quality and automatic coverage")
    metrics_ax.set_xticks(x, labels)
    review = [row["review_rate"] for row in results]
    bars = review_ax.bar(x, review, color="#d98b2b")
    review_ax.bar_label(bars, fmt="%.4f", fontsize=8, padding=2)
    review_ax.set_ylim(0, max(0.01, max(review, default=0) * 1.2))
    review_ax.set_ylabel("Share of books")
    review_ax.set_title("Review rate")
    review_ax.set_xticks(x, labels)
    handles, legend_labels = metrics_ax.get_legend_handles_labels()
    fig.legend(
        handles,
        legend_labels,
        loc="upper center",
        bbox_to_anchor=(0.38, 0.94),
        ncol=3,
        fontsize=8,
    )
    fig.suptitle(f"Deltrix {split} evaluation — synthetic data")
    fig.tight_layout(rect=[0, 0, 1, 0.88])
    fig.savefig(overall_path, dpi=160, bbox_inches="tight")
    plt.close(fig)

    scenario_path = figures_dir / f"m16-scenario-recall-{split}.png"
    scenarios = sorted(
        {scenario for row in results for scenario in row["scenario_recall"]}
    )
    fig, ax = plt.subplots(figsize=(max(10, len(scenarios) * 1.2), 5))
    scenario_x = np.arange(len(scenarios))
    bar_width = 0.8 / max(1, len(results))
    for model_index, (row, label) in enumerate(zip(results, labels)):
        values = [row["scenario_recall"].get(scenario, 0.0) for scenario in scenarios]
        positions = scenario_x - 0.4 + bar_width / 2 + model_index * bar_width
        bars = ax.bar(positions, values, bar_width, label=label)
        for bar, value in zip(bars, values):
            if 0 < value < 0.995:
                ax.annotate(
                    f"{value:.3f}",
                    (bar.get_x() + bar.get_width() / 2, value),
                    xytext=(0, 2),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=7,
                )
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Recall")
    ax.set_xticks(scenario_x, scenarios, rotation=25, ha="right")
    handles, legend_labels = ax.get_legend_handles_labels()
    fig.legend(
        handles,
        legend_labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.92),
        ncol=max(1, len(results)),
        fontsize=8,
    )
    fig.suptitle(f"{split.title()} auto-match recall by true scenario", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.84])
    fig.savefig(scenario_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return overall_path, scenario_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--docs-dir", type=Path, default=DEFAULT_DOCS_DIR)
    args = parser.parse_args()

    total_start = time.perf_counter()
    stage_start = time.perf_counter()
    data = load_split(args.splits_dir.resolve() / args.split)
    load_seconds = time.perf_counter() - stage_start
    books = data["books"]
    suppliers = data["suppliers"]
    if len({row["id"] for row in books}) != len(books):
        raise ValueError("books IDs must be unique in the evaluation split")
    if len({row["id"] for row in suppliers}) != len(suppliers):
        raise ValueError("supplier IDs must be unique in the evaluation split")

    truth = {
        (row["books_id"], row["supplier_id"])
        for row in data["answer_key"]
        if row["truth"] == "match" and row["books_id"] and row["supplier_id"]
    }
    scenario_by_book = {
        row["books_id"]: row["scenario"]
        for row in data["answer_key"]
        if row["truth"] == "match" and row["books_id"]
    }

    results = []
    timings = {"load_split": load_seconds}
    rules_result, rules_seconds, rule_pass_counts = build_rule_result(
        data, truth, scenario_by_book
    )
    results.append(rules_result)
    timings["rule_baseline"] = rules_seconds

    models = {
        "logistic_regression": joblib.load(
            args.artifact_dir.resolve() / "logistic_regression.joblib"
        )
    }
    gradient_path = args.artifact_dir.resolve() / "hist_gradient_boosting.joblib"
    if gradient_path.exists():
        models["hist_gradient_boosting"] = joblib.load(gradient_path)

    books_by_vendor = defaultdict(list)
    suppliers_by_vendor = defaultdict(list)
    for book in books:
        books_by_vendor[normalize_identifier(book["vendor"])].append(book)
    for supplier in suppliers:
        suppliers_by_vendor[normalize_identifier(supplier["vendor"])].append(supplier)

    assignments_by_model = {name: {} for name in models}
    zones_by_model = {name: Counter() for name in models}
    prediction_seconds = Counter()
    feature_seconds = 0.0
    assignment_seconds = Counter()
    candidate_pair_count = 0

    for vendor_key, block_books in books_by_vendor.items():
        block_suppliers = suppliers_by_vendor.get(vendor_key, [])
        if not block_suppliers:
            for name in models:
                zones_by_model[name]["REJECT"] += len(block_books)
            continue

        book_ids, supplier_ids, score_matrices, pair_count, block_feature_seconds = score_block(
            block_books,
            block_suppliers,
            models,
            prediction_seconds,
        )
        candidate_pair_count += pair_count
        feature_seconds += block_feature_seconds
        for name, score_matrix in score_matrices.items():
            assignment_start = time.perf_counter()
            assignments, _ = assign_score_matrix(
                book_ids,
                supplier_ids,
                score_matrix,
                reject_threshold=REJECT_THRESHOLD,
            )
            assignment_seconds[name] += time.perf_counter() - assignment_start
            assignments_by_model[name].update(assignments)
            for row, book_id in enumerate(book_ids):
                assigned = assignments.get(book_id)
                if assigned is not None:
                    zone = "ACCEPT" if assigned[1] >= ACCEPT_THRESHOLD else "REVIEW"
                else:
                    best_score = float(score_matrix[row].max())
                    zone = "REVIEW" if best_score > REJECT_THRESHOLD else "REJECT"
                zones_by_model[name][zone] += 1

    for name, assignments in assignments_by_model.items():
        results.append(
            model_metrics(
                name,
                assignments,
                zones_by_model[name],
                truth,
                scenario_by_book,
                len(books),
            )
        )
        timings[f"{name}_prediction"] = prediction_seconds[name]
        timings[f"{name}_assignment"] = assignment_seconds[name]
    timings["feature_generation"] = feature_seconds
    timings["total_before_plots"] = time.perf_counter() - total_start

    overall_plot, scenario_plot = create_plots(results, args.split, args.docs_dir.resolve())
    timings["plots"] = time.perf_counter() - total_start - timings["total_before_plots"]

    report = {
        "split": args.split,
        "synthetic_data": True,
        "test_split_used": args.split == "test",
        "books_count": len(books),
        "supplier_count": len(suppliers),
        "truth_match_count": len(truth),
        "same_vendor_candidate_pair_count": candidate_pair_count,
        "accept_threshold": ACCEPT_THRESHOLD,
        "reject_threshold": REJECT_THRESHOLD,
        "metrics": results,
        "rule_pass_counts": dict(rule_pass_counts),
        "timings_seconds": timings,
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
        },
        "plots": [str(overall_plot), str(scenario_plot)],
        "note": "Answer key is used only for evaluation metrics, never for candidate generation or features.",
    }
    output_path = args.output or (ML_DIR / "data" / f"m16_{args.split}_metrics.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"M16 evaluation on {args.split} split (synthetic only)")
    print(
        f"Records: books={len(books)}, suppliers={len(suppliers)}, "
        f"true_matches={len(truth)}"
    )
    print(f"Same-vendor candidate pairs: {candidate_pair_count}")
    print(f"Fixed thresholds: accept={ACCEPT_THRESHOLD:.2f}, reject={REJECT_THRESHOLD:.2f}")
    print("method precision recall coverage review_rate accepted FP FN")
    for row in results:
        print(
            f"{row['method']} {row['precision']:.4f} {row['recall']:.4f} "
            f"{row['coverage']:.4f} {row['review_rate']:.4f} "
            f"{row['auto_accepted']} {row['false_positives']} {row['false_negatives']}"
        )
        for scenario, recall in row["scenario_recall"].items():
            print(f"  {scenario}: recall={recall:.4f}")
    print("Stage timings (seconds):")
    for stage, elapsed in timings.items():
        print(f"  {stage}: {elapsed:.3f}")
    print(
        f"Hardware: {platform.platform()}; {platform.processor()}; "
        f"{os.cpu_count()} logical CPUs"
    )
    print(f"Overall plot: {overall_plot}")
    print(f"Scenario plot: {scenario_plot}")
    print(f"Metrics JSON: {output_path.resolve()}")
    print(f"Test split loaded: {'yes' if args.split == 'test' else 'no'}")


if __name__ == "__main__":
    main()
