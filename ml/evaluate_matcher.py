"""Evaluate the three-pass Deltrix rule matcher on synthetic CSV data."""

import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

TOLERANCE = Decimal("1.00")
DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"


def load_rows(path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def normalize_invoice(value):
    return "".join(char for char in value.upper() if char.isalnum())


def invoice_distance_one(left, right):
    """Return whether two strings have Levenshtein edit distance exactly one."""
    if left == right or abs(len(left) - len(right)) > 1:
        return False
    if len(left) > len(right):
        left, right = right, left
    i = j = edits = 0
    while i < len(left) and j < len(right):
        if left[i] == right[j]:
            i += 1
            j += 1
        else:
            edits += 1
            if edits > 1:
                return False
            if len(left) == len(right):
                i += 1
                j += 1
            else:
                j += 1
    edits += (len(left) - i) + (len(right) - j)
    return edits == 1


def candidate_for(book, supplier, pass_number):
    if book["vendor"] != supplier["vendor"]:
        return False
    book_invoice = normalize_invoice(book["invoice"])
    supplier_invoice = normalize_invoice(supplier["invoice"])
    if not book_invoice:
        return False
    amount_difference = abs(Decimal(book["amount"]) - Decimal(supplier["amount"]))
    if pass_number == 1:
        return book_invoice == supplier_invoice and amount_difference == 0
    if pass_number == 2:
        return book_invoice == supplier_invoice and amount_difference <= TOLERANCE
    return (
        invoice_distance_one(book_invoice, supplier_invoice)
        and amount_difference <= TOLERANCE
    )


def match_records(books, suppliers):
    """Return automatic matches and explicit ambiguous review cases."""
    remaining_books = {row["id"]: row for row in books}
    remaining_suppliers = {row["id"]: row for row in suppliers}
    matched = {}
    reviews = {}
    pass_counts = Counter()

    for pass_number in (1, 2, 3):
        edges_by_book = defaultdict(list)
        edges_by_supplier = defaultdict(list)

        # Index only supplier records that are still available in this pass.
        # Exact-key passes use a direct lookup instead of scanning every row.
        exact_by_key = defaultdict(list)
        wildcard_by_key = defaultdict(list)
        longer_by_deletion = defaultdict(list)
        for supplier_id, supplier in remaining_suppliers.items():
            invoice = normalize_invoice(supplier["invoice"])
            if not invoice:
                continue
            vendor = supplier["vendor"]
            exact_by_key[(vendor, invoice)].append((supplier_id, supplier))
            if pass_number == 3:
                for position in range(len(invoice)):
                    shortened = invoice[:position] + invoice[position + 1:]
                    wildcard = invoice[:position] + "\0" + invoice[position + 1:]
                    wildcard_by_key[(vendor, len(invoice), wildcard)].append(
                        (supplier_id, supplier)
                    )
                    longer_by_deletion[(vendor, shortened)].append(
                        (supplier_id, supplier)
                    )

        for book_id, book in remaining_books.items():
            invoice = normalize_invoice(book["invoice"])
            if not invoice:
                continue
            vendor = book["vendor"]
            if pass_number in (1, 2):
                candidate_rows = exact_by_key.get((vendor, invoice), [])
            else:
                possible_suppliers = {}
                # Same-length one-character substitutions share a wildcard key.
                for position in range(len(invoice)):
                    wildcard = invoice[:position] + "\0" + invoice[position + 1:]
                    for supplier_id, supplier in wildcard_by_key.get(
                        (vendor, len(invoice), wildcard), []
                    ):
                        possible_suppliers[supplier_id] = supplier
                # A shorter supplier invoice is formed by deleting one book character.
                for position in range(len(invoice)):
                    shortened = invoice[:position] + invoice[position + 1:]
                    for supplier_id, supplier in exact_by_key.get(
                        (vendor, shortened), []
                    ):
                        possible_suppliers[supplier_id] = supplier
                # A longer supplier invoice contains the full book invoice after one deletion.
                for supplier_id, supplier in longer_by_deletion.get(
                    (vendor, invoice), []
                ):
                    possible_suppliers[supplier_id] = supplier
                candidate_rows = [
                    (supplier_id, supplier)
                    for supplier_id, supplier in possible_suppliers.items()
                ]

            for supplier_id, supplier in candidate_rows:
                if candidate_for(book, supplier, pass_number):
                    edges_by_book[book_id].append(supplier_id)
                    edges_by_supplier[supplier_id].append(book_id)

        ambiguous_books = set()
        implicated_suppliers = set()
        for book_id, supplier_ids in edges_by_book.items():
            if len(supplier_ids) > 1:
                ambiguous_books.add(book_id)
                implicated_suppliers.update(supplier_ids)
        for supplier_id, book_ids in edges_by_supplier.items():
            if len(book_ids) > 1:
                ambiguous_books.update(book_ids)
                implicated_suppliers.add(supplier_id)

        # Reserve conflicts and every Pass 3 candidate for human review.
        # A lower-priority pass must not silently resolve an earlier conflict.
        review_books = set(ambiguous_books)
        if pass_number == 3:
            review_books.update(edges_by_book)

        for book_id in review_books:
            related = edges_by_book.get(book_id, [])
            if not related:
                related = [
                    supplier_id
                    for supplier_id, book_ids in edges_by_supplier.items()
                    if book_id in book_ids
                ]
            implicated_suppliers.update(related)
            if book_id in ambiguous_books:
                reason = "multiple eligible candidates; manual choice required"
            else:
                reason = "one-edit invoice candidate; manual review required"
            reviews[book_id] = {
                "status": "REVIEW",
                "pass": pass_number,
                "supplier_ids": sorted(related, key=int),
                "reason": reason,
            }

        for book_id in review_books:
            remaining_books.pop(book_id, None)
        for supplier_id in implicated_suppliers:
            remaining_suppliers.pop(supplier_id, None)

        # Only pairs with exactly one candidate on both sides are assigned.
        for book_id, supplier_ids in edges_by_book.items():
            if book_id in review_books or len(supplier_ids) != 1:
                continue
            supplier_id = supplier_ids[0]
            if len(edges_by_supplier[supplier_id]) != 1:
                continue
            matched[book_id] = {
                "supplier_id": supplier_id,
                "pass": pass_number,
            }
            pass_counts[pass_number] += 1
            remaining_books.pop(book_id, None)
            remaining_suppliers.pop(supplier_id, None)

    return matched, reviews, pass_counts


def evaluate(data_dir):
    books = load_rows(data_dir / "books.csv")
    suppliers = load_rows(data_dir / "supplier.csv")
    answer_key = load_rows(data_dir / "answer_key.csv")

    matches, reviews, pass_counts = match_records(books, suppliers)
    truth_by_book = {}
    scenario_by_book = {}
    scenario_truth = Counter()
    for row in answer_key:
        if row["books_id"]:
            scenario_by_book[row["books_id"]] = row["scenario"]
        if row["truth"] == "match" and row["books_id"] and row["supplier_id"]:
            truth_by_book[row["books_id"]] = row["supplier_id"]
            scenario_truth[row["scenario"]] += 1

    true_positives = sum(
        1 for book_id, result in matches.items()
        if truth_by_book.get(book_id) == result["supplier_id"]
    )
    false_positives = len(matches) - true_positives
    false_negatives = len(truth_by_book) - true_positives
    precision = true_positives / len(matches) if matches else 0.0
    recall = true_positives / len(truth_by_book) if truth_by_book else 0.0

    scenario_hits = Counter()
    scenario_false_positives = Counter()
    for book_id, result in matches.items():
        scenario = scenario_by_book.get(book_id)
        if truth_by_book.get(book_id) == result["supplier_id"]:
            scenario_hits[scenario] += 1
        elif scenario is not None:
            scenario_false_positives[scenario] += 1

    print("Deltrix three-pass rule matcher (synthetic data)")
    print(f"Data folder: {data_dir}")
    print(f"Automatic matches: {len(matches)}; REVIEW cases: {len(reviews)}")
    print(f"True matches: {len(truth_by_book)}; TP: {true_positives}; FP: {false_positives}; FN: {false_negatives}")
    print(f"Precision: {precision:.3f}  Recall: {recall:.3f}")
    print("Matches by pass: " + ", ".join(
        f"Pass {number}={pass_counts[number]}" for number in (1, 2, 3)
    ))
    print("Precision and recall by scenario:")
    scenarios = sorted({row["scenario"] for row in answer_key})
    for scenario in scenarios:
        true_positives_for_scenario = scenario_hits[scenario]
        predicted_for_scenario = (
            true_positives_for_scenario + scenario_false_positives[scenario]
        )
        true_matches_for_scenario = scenario_truth[scenario]
        scenario_precision = (
            f"{true_positives_for_scenario / predicted_for_scenario:.3f}"
            if predicted_for_scenario else "n/a"
        )
        scenario_recall = (
            f"{true_positives_for_scenario / true_matches_for_scenario:.3f}"
            if true_matches_for_scenario else "n/a"
        )
        print(
            f"  {scenario}: precision={scenario_precision} "
            f"({true_positives_for_scenario}/{predicted_for_scenario}), "
            f"recall={scenario_recall} "
            f"({true_positives_for_scenario}/{true_matches_for_scenario})"
        )

    print("Interpretation:")
    print("- Rules accept exact and normalized invoice matches, then allow a $1.00 amount tolerance.")
    print("- One-edit invoice candidates within tolerance go to REVIEW; ambiguous candidates are never auto-selected.")
    if false_negatives:
        missed_scenarios = sorted(
            scenario for scenario, count in scenario_truth.items()
            if scenario_hits[scenario] < count
        )
        print("- Some true matches remain unmatched or in REVIEW (" + ", ".join(missed_scenarios) + ").")
    else:
        print("- All answer-key true matches were found; results are limited to this small synthetic fixture.")

    if reviews:
        print("REVIEW examples (up to 10):")
        review_items = sorted(reviews.items(), key=lambda item: int(item[0]))
        for book_id, review in review_items[:10]:
            print(
                f"  books {book_id}: {review['reason']} in Pass {review['pass']}; "
                f"supplier candidates={','.join(review['supplier_ids'])}"
            )
        if len(review_items) > 10:
            print(f"  ... {len(review_items) - 10} additional REVIEW cases omitted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="folder containing books.csv, supplier.csv and answer_key.csv (default: ml/data)",
    )
    args = parser.parse_args()
    evaluate(args.data_dir.resolve())


if __name__ == "__main__":
    main()
