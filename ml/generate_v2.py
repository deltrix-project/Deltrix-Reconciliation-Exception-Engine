import argparse
import csv
import random
from decimal import Decimal
from pathlib import Path
from datetime import date, timedelta

# Keep generated data inside ml/data by default; callers may choose a subfolder.
DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
parser = argparse.ArgumentParser(description="Generate reproducible synthetic reconciliation data.")
parser.add_argument(
    "--books-count",
    type=int,
    default=500,
    help="number of books transactions to generate (default: 500)",
)
parser.add_argument(
    "--output-dir",
    type=Path,
    default=DEFAULT_DATA_DIR,
    help="output folder (default: ml/data, relative to this script)",
)
args = parser.parse_args()
if args.books_count < 1:
    parser.error("--books-count must be a positive integer")
books_count = args.books_count
DATA_DIR = args.output_dir.resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Fixed seed makes generation reproducible for every requested size.
rng = random.Random(42)


books = []
suppliers = []
answer_key = []

# Generate the requested number of book transactions with different scenarios.
for i in range(1, books_count + 1):
    books_id = i
    supplier_id = 10000 + i

    vendor = f"VND-{rng.randint(101, 130)}"
    invoice = f"INV-{1000 + i}"

    # Generate an amount with exactly two decimal places.
    amount = (
        Decimal(rng.randint(50000, 9000000)) / Decimal("100")
    ).quantize(Decimal("0.01"))

    transaction_date = date(2026, 10, rng.randint(1, 28))

    books.append([
        books_id,
        vendor,
        invoice,
        transaction_date.isoformat(),
        f"{amount:.2f}"
    ])

    # Select the scenario for this transaction.
    roll = rng.random()

    if roll < 0.06:
        # About half of missing supplier records get a look-alike.
        if rng.random() < 0.5:
            scenario = "lookalike"

            # Change the final invoice digit to create a similar invoice.
            last_digit = int(invoice[-1])
            replacement_digit = (last_digit + rng.randint(1, 9)) % 10
            supplier_invoice = invoice[:-1] + str(replacement_digit)

            # Make the amount differ by 1%, within the planned 2% range.
            supplier_amount = (
                amount * Decimal("1.01")
            ).quantize(Decimal("0.01"))

            suppliers.append([
                supplier_id,
                vendor,
                supplier_invoice,
                transaction_date.isoformat(),
                f"{supplier_amount:.2f}"
            ])

            answer_key.append([
                books_id,
                supplier_id,
                "no_partner",
                scenario
            ])

        else:
            # No supplier record exists for this book transaction.
            scenario = "missing_supplier"

            answer_key.append([
                books_id,
                "",
                "no_partner",
                scenario
            ])

    elif roll < 0.12:
        # Approximately 6%: invoice typo.
        scenario = "typo_invoice"

        last_digit = int(invoice[-1])
        replacement_digit = (last_digit + rng.randint(1, 9)) % 10
        supplier_invoice = invoice[:-1] + str(replacement_digit)

        suppliers.append([
            supplier_id,
            vendor,
            supplier_invoice,
            transaction_date.isoformat(),
            f"{amount:.2f}"
        ])

        answer_key.append([
            books_id,
            supplier_id,
            "match",
            scenario
        ])

    elif roll < 0.20:
        # About 8%: supplier date shifts by 3 to 6 days.
        scenario = "date_shift"

        shift = rng.choice([-6, -5, -4, -3, 3, 4, 5, 6])
        supplier_date = transaction_date + timedelta(days=shift)

        suppliers.append([
            supplier_id,
            vendor,
            invoice,
            supplier_date.isoformat(),
            f"{amount:.2f}"
        ])

        answer_key.append([
            books_id,
            supplier_id,
            "match",
            scenario
        ])

    elif roll < 0.30:
        # About 10%: small amount difference within tolerance.
        scenario = "rounding"

        supplier_amount = amount + rng.choice([
            Decimal("0.40"),
            Decimal("-0.60")
        ])

        suppliers.append([
            supplier_id,
            vendor,
            invoice,
            transaction_date.isoformat(),
            f"{supplier_amount:.2f}"
        ])

        answer_key.append([
            books_id,
            supplier_id,
            "match",
            scenario
        ])

    elif roll < 0.35:
        # About 5%: significant amount difference above tolerance.
        scenario = "amount_gap"

        supplier_amount = amount + rng.choice([
            Decimal("10.00"),
            Decimal("-10.00")
        ])

        suppliers.append([
            supplier_id,
            vendor,
            invoice,
            transaction_date.isoformat(),
            f"{supplier_amount:.2f}"
        ])

        answer_key.append([
            books_id,
            supplier_id,
            "match",
            scenario
        ])

    elif roll < 0.55:
        # About 20%: different invoice formatting.
        scenario = "format_variant"

        supplier_invoice = rng.choice([
            invoice.replace("-", "/"),
            invoice.lower(),
            invoice.replace("-", "")
        ])

        suppliers.append([
            supplier_id,
            vendor,
            supplier_invoice,
            transaction_date.isoformat(),
            f"{amount:.2f}"
        ])

        answer_key.append([
            books_id,
            supplier_id,
            "match",
            scenario
        ])

    else:
        # Remaining records are clean matches.
        scenario = "clean"

        suppliers.append([
            supplier_id,
            vendor,
            invoice,
            transaction_date.isoformat(),
            f"{amount:.2f}"
        ])

        answer_key.append([
            books_id,
            supplier_id,
            "match",
            scenario
        ])


# Place auxiliary supplier IDs above the books-linked supplier ID range.
supplier_only_id_start = max(20000, 10000 + books_count)

# Add 15 supplier transactions with no corresponding books record.
for i in range(1, 16):
    supplier_id = supplier_only_id_start + i
    vendor = f"VND-{rng.randint(101, 130)}"
    invoice = f"SUP-ONLY-{i:04d}"

    amount = (
        Decimal(rng.randint(50000, 9000000)) / Decimal("100")
    ).quantize(Decimal("0.01"))

    transaction_date = date(2026, 10, rng.randint(1, 28))

    suppliers.append([
        supplier_id,
        vendor,
        invoice,
        transaction_date.isoformat(),
        f"{amount:.2f}"
    ])

    answer_key.append([
        "",
        supplier_id,
        "no_partner",
        "supplier_only"
    ])


# Keep duplicate IDs beyond both the base and supplier-only ID ranges.
duplicate_id_start = max(30000, supplier_only_id_start + 15)

# Add 10 duplicate supplier records to test duplicate detection.
matched_supplier_ids = {
    row[1] for row in answer_key if row[2] == "match"
}

matched_suppliers = [
    row for row in suppliers if row[0] in matched_supplier_ids
]

duplicate_sources = rng.sample(matched_suppliers, 10)

for i, original in enumerate(duplicate_sources, start=1):
    duplicate_id = duplicate_id_start + i

    suppliers.append([
        duplicate_id,
        original[1],  # same vendor
        original[2],  # same invoice
        original[3],  # same date
        original[4]   # same amount
    ])

    answer_key.append([
        "",
        duplicate_id,
        "no_partner",
        "duplicate_supplier"
    ])


# Reject ID collisions before writing any CSV file.
supplier_record_ids = [row[0] for row in suppliers]
if len(supplier_record_ids) != len(set(supplier_record_ids)):
    raise ValueError("supplier IDs must be unique within supplier.csv")

# Write the three CSV files.
files = [
    (
        "books.csv",
        books,
        ["id", "vendor", "invoice", "date", "amount"]
    ),
    (
        "supplier.csv",
        suppliers,
        ["id", "vendor", "invoice", "date", "amount"]
    ),
    (
        "answer_key.csv",
        answer_key,
        ["books_id", "supplier_id", "truth", "scenario"]
    )
]

for filename, rows, headers in files:
    with open(DATA_DIR / filename, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)


# Print generation summary.
print(f"Books records: {len(books)}")
print(f"Supplier records: {len(suppliers)}")
print(f"Answer-key records: {len(answer_key)}")

print("Scenario counts:")
for scenario_name in sorted(set(row[3] for row in answer_key)):
    count = sum(1 for row in answer_key if row[3] == scenario_name)
    print(f"{scenario_name}: {count}")

print(f"Output directory: {DATA_DIR}")
