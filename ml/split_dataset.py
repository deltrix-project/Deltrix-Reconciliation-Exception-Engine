"""Create deterministic family-based train, validation and test data splits."""

import argparse
import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_OUTPUT_DIR = DEFAULT_DATA_DIR / "splits"
SPLIT_RATIOS = (("train", 0.70), ("validation", 0.15), ("test", 0.15))
SUPPLIER_FINGERPRINT_FIELDS = ("vendor", "invoice", "date", "amount")


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class UnionFind:
    """Group source records that belong to the same invoice family."""

    def __init__(self):
        self.parent = {}

    def add(self, item):
        self.parent.setdefault(item, item)

    def find(self, item):
        parent = self.parent[item]
        if parent != item:
            self.parent[item] = self.find(parent)
        return self.parent[item]

    def union(self, left, right):
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            # A stable root makes family IDs reproducible.
            smaller, larger = sorted((left_root, right_root))
            self.parent[larger] = smaller


def assign_families(books, suppliers, answer_key):
    groups = UnionFind()
    books_by_id = {row["id"]: row for row in books}
    suppliers_by_id = {row["id"]: row for row in suppliers}
    if len(books_by_id) != len(books):
        raise ValueError("books IDs must be unique")
    if len(suppliers_by_id) != len(suppliers):
        raise ValueError("supplier IDs must be unique")

    books_key_counts = Counter(row["books_id"] for row in answer_key if row["books_id"])
    supplier_key_counts = Counter(
        row["supplier_id"] for row in answer_key if row["supplier_id"]
    )
    if books_key_counts != Counter({record_id: 1 for record_id in books_by_id}):
        raise ValueError("answer key must reference each books record exactly once")
    if supplier_key_counts != Counter({record_id: 1 for record_id in suppliers_by_id}):
        raise ValueError("answer key must reference each supplier record exactly once")

    for row in books:
        groups.add(("books", row["id"]))
    for row in suppliers:
        groups.add(("supplier", row["id"]))

    # Exact duplicate supplier rows, including generated noisy copies, share a family.
    suppliers_by_fingerprint = defaultdict(list)
    for row in suppliers:
        fingerprint = tuple(row[field] for field in SUPPLIER_FINGERPRINT_FIELDS)
        suppliers_by_fingerprint[fingerprint].append(row["id"])
    for supplier_ids in suppliers_by_fingerprint.values():
        for supplier_id in supplier_ids[1:]:
            groups.union(
                ("supplier", supplier_ids[0]),
                ("supplier", supplier_id),
            )

    # The answer key links each book record to its counterpart or hard-negative candidate.
    # It is used only as grouping metadata here, never as a feature.
    for row in answer_key:
        books_id = row["books_id"]
        supplier_id = row["supplier_id"]
        if books_id and books_id not in books_by_id:
            raise ValueError(f"answer key references missing books id {books_id}")
        if supplier_id and supplier_id not in suppliers_by_id:
            raise ValueError(f"answer key references missing supplier id {supplier_id}")
        if books_id and supplier_id:
            groups.union(("books", books_id), ("supplier", supplier_id))

    roots = sorted({groups.find(item) for item in groups.parent})
    root_to_family = {
        root: f"FAMILY-{number:06d}"
        for number, root in enumerate(roots, start=1)
    }
    record_to_family = {
        item: root_to_family[groups.find(item)]
        for item in groups.parent
    }

    key_to_family = {}
    for row_number, row in enumerate(answer_key, start=2):
        books_id = row["books_id"]
        supplier_id = row["supplier_id"]
        if books_id:
            family_id = record_to_family[("books", books_id)]
        elif supplier_id:
            family_id = record_to_family[("supplier", supplier_id)]
        else:
            raise ValueError(f"answer-key row {row_number} has no source record")
        if books_id and supplier_id:
            supplier_family = record_to_family[("supplier", supplier_id)]
            if family_id != supplier_family:
                raise ValueError(f"answer-key row {row_number} crosses invoice families")
        key_to_family[row_number] = family_id

    return record_to_family, key_to_family


def split_families(family_ids, seed):
    ordered = sorted(family_ids)
    random.Random(seed).shuffle(ordered)
    train_end = int(len(ordered) * 0.70)
    validation_end = int(len(ordered) * 0.85)
    split_by_family = {}
    for family_id in ordered[:train_end]:
        split_by_family[family_id] = "train"
    for family_id in ordered[train_end:validation_end]:
        split_by_family[family_id] = "validation"
    for family_id in ordered[validation_end:]:
        split_by_family[family_id] = "test"
    return split_by_family


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="folder containing books.csv, supplier.csv and answer_key.csv",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="folder for derived splits (default: ml/data/splits)",
    )
    parser.add_argument("--seed", type=int, default=42, help="shuffle seed (default: 42)")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    output_dir = args.output_dir.resolve()
    books = read_csv(data_dir / "books.csv")
    suppliers = read_csv(data_dir / "supplier.csv")
    answer_key = read_csv(data_dir / "answer_key.csv")

    record_to_family, key_to_family = assign_families(books, suppliers, answer_key)
    family_ids = set(record_to_family.values())
    split_by_family = split_families(family_ids, args.seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    assignment_rows = [
        {
            "family_id": family_id,
            "split": split_by_family[family_id],
        }
        for family_id in sorted(family_ids)
    ]
    write_csv(
        output_dir / "family_splits.csv",
        assignment_rows,
        ["family_id", "split"],
    )

    source_rows = {
        "books": books,
        "supplier": suppliers,
    }
    for split_name, _ratio in SPLIT_RATIOS:
        split_dir = output_dir / split_name
        split_dir.mkdir(parents=True, exist_ok=True)
        for source_name, rows in source_rows.items():
            output_rows = []
            for row in rows:
                family_id = record_to_family[(source_name, row["id"])]
                if split_by_family[family_id] == split_name:
                    output_rows.append({**row, "family_id": family_id})
            write_csv(
                split_dir / f"{source_name}.csv",
                output_rows,
                [*rows[0].keys(), "family_id"],
            )

        key_rows = []
        for row_number, row in enumerate(answer_key, start=2):
            family_id = key_to_family[row_number]
            if split_by_family[family_id] == split_name:
                key_rows.append({**row, "family_id": family_id})
        write_csv(
            split_dir / "answer_key.csv",
            key_rows,
            [*answer_key[0].keys(), "family_id"],
        )

    # Read the written files back and verify both family isolation and row coverage.
    families_by_split = defaultdict(set)
    split_names = [name for name, _ratio in SPLIT_RATIOS]
    original_counts = {
        "books": Counter(
            tuple(row[field] for field in books[0].keys())
            + (record_to_family[("books", row["id"])],)
            for row in books
        ),
        "supplier": Counter(
            tuple(row[field] for field in suppliers[0].keys())
            + (record_to_family[("supplier", row["id"])],)
            for row in suppliers
        ),
        "answer_key": Counter(
            tuple(row[field] for field in answer_key[0].keys())
            + (key_to_family[row_number],)
            for row_number, row in enumerate(answer_key, start=2)
        ),
    }
    output_counts = {
        "books": Counter(),
        "supplier": Counter(),
        "answer_key": Counter(),
    }

    for split_name in split_names:
        for source_name in ("books", "supplier", "answer_key"):
            split_rows = read_csv(
                output_dir / split_name / f"{source_name}.csv"
            )
            if source_name == "books":
                source_fields = list(books[0].keys())
            elif source_name == "supplier":
                source_fields = list(suppliers[0].keys())
            else:
                source_fields = list(answer_key[0].keys())
            for row in split_rows:
                family_id = row["family_id"]
                if split_by_family.get(family_id) != split_name:
                    raise RuntimeError(
                        f"family {family_id} was written to the wrong split"
                    )
                families_by_split[split_name].add(family_id)
                output_counts[source_name][
                    tuple(row[field] for field in source_fields) + (family_id,)
                ] += 1

    for source_name in output_counts:
        if output_counts[source_name] != original_counts[source_name]:
            raise RuntimeError(
                f"{source_name} rows were missing, duplicated or changed during splitting"
            )

    for index, left_split in enumerate(split_names):
        for right_split in split_names[index + 1:]:
            overlap = families_by_split[left_split] & families_by_split[right_split]
            if overlap:
                raise RuntimeError(
                    f"family leakage between {left_split} and {right_split}: "
                    f"{len(overlap)} overlapping families"
                )
    observed_families = set().union(*families_by_split.values())
    if observed_families != family_ids:
        raise RuntimeError("one or more invoice families are missing from the split files")

    print(f"Input books: {len(books)}; supplier: {len(suppliers)}; answer key: {len(answer_key)}")
    print(f"Invoice families: {len(family_ids)}; seed: {args.seed}")
    print("Input ID and answer-key reference checks: PASS")
    print("Family overlap check: PASS (0 families shared across splits)")
    print("Source and answer-key row coverage: PASS (all rows assigned exactly once)")
    print("Rows by split:")
    for split_name in split_names:
        family_count = len(families_by_split[split_name])
        book_count = sum(
            split_by_family[record_to_family[("books", row["id"])]] == split_name
            for row in books
        )
        supplier_count = sum(
            split_by_family[record_to_family[("supplier", row["id"])]] == split_name
            for row in suppliers
        )
        key_count = sum(
            split_by_family[key_to_family[row_number]] == split_name
            for row_number, _row in enumerate(answer_key, start=2)
        )
        print(
            f"  {split_name}: families={family_count}, books={book_count}, "
            f"supplier={supplier_count}, answer_key={key_count}"
        )
    print("Feature columns produced: none; answer key remains a separate label file.")
    print(f"Output directory: {output_dir}")


if __name__ == "__main__":
    main()
