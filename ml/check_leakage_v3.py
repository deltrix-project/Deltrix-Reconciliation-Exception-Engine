"""Verify zero vendor, family, composite-key, and temporal leakage across v3 splits."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from pathlib import Path

try:
    from .features import normalize_identifier
except ImportError:
    from features import normalize_identifier

DEFAULT_SPLITS_DIR = Path(__file__).resolve().parent / "data" / "v3" / "splits"
PARTITION_SPLITS = ("train", "val_temporal", "val_vendor", "test", "test_vendor_early")


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def verify_splits(splits_dir: Path) -> dict[str, object]:
    splits_dir = Path(splits_dir).resolve()
    manifest = json.loads((splits_dir / "split_manifest.json").read_text(encoding="utf-8"))
    cutoff = date.fromisoformat(manifest["cutoff_date"])

    families_by_split: dict[str, set[str]] = {}
    vendors_by_split: dict[str, set[str]] = {}
    keys_by_split: dict[str, set[tuple[str, str, str, str]]] = {}

    for sp in (*PARTITION_SPLITS, "val_calibration", "val_tuning"):
        sp_dir = splits_dir / sp
        books = _read_csv(sp_dir / "books.csv")
        suppliers = _read_csv(sp_dir / "supplier.csv")
        ak = _read_csv(sp_dir / "answer_key.csv")

        fams = {r["family_id"] for r in books} | {r["family_id"] for r in suppliers} | {r["family_id"] for r in ak}
        vends = {r["vendor_id"] for r in books} | {r["vendor_id"] for r in suppliers}
        keys = {
            (
                normalize_identifier(r["vendor"]),
                normalize_identifier(r["invoice"]),
                r["amount"],
                r["date"],
            )
            for r in (*books, *suppliers)
        }
        families_by_split[sp] = fams
        vendors_by_split[sp] = vends
        keys_by_split[sp] = keys

        if sp == "train":
            for r in (*books, *suppliers):
                d = date.fromisoformat(r["date"])
                if d >= cutoff:
                    raise AssertionError(f"train record {r['id']} has date {d} >= {cutoff}")
        elif sp == "test":
            for r in (*books, *suppliers):
                d = date.fromisoformat(r["date"])
                if d < cutoff:
                    raise AssertionError(f"test record {r['id']} has date {d} < {cutoff}")
        elif sp == "val_temporal":
            fam_max: dict[str, date] = {}
            for r in (*books, *suppliers):
                d = date.fromisoformat(r["date"])
                fid = r["family_id"]
                if fid not in fam_max or d > fam_max[fid]:
                    fam_max[fid] = d
            for fid, max_d in fam_max.items():
                if max_d < cutoff:
                    raise AssertionError(f"val_temporal family {fid} has max_date {max_d} < {cutoff}")

    # 1. Family isolation across the disjoint partition
    for i, left in enumerate(PARTITION_SPLITS):
        for right in PARTITION_SPLITS[i + 1:]:
            fam_overlap = families_by_split[left] & families_by_split[right]
            if fam_overlap:
                raise AssertionError(f"family leakage between {left} and {right}: {len(fam_overlap)}")
            key_overlap = keys_by_split[left] & keys_by_split[right]
            if key_overlap:
                raise AssertionError(f"composite key leakage between {left} and {right}: {len(key_overlap)}")

    # 2. Vendor isolation between train/val_temporal, val_vendor, and test
    train_pool_vendors = vendors_by_split["train"] | vendors_by_split["val_temporal"]
    test_pool_vendors = vendors_by_split["test"] | vendors_by_split["test_vendor_early"]

    if train_pool_vendors & vendors_by_split["val_vendor"]:
        raise AssertionError("vendor leakage between train and val_vendor")
    if train_pool_vendors & test_pool_vendors:
        raise AssertionError("vendor leakage between train and test")
    if vendors_by_split["val_vendor"] & test_pool_vendors:
        raise AssertionError("vendor leakage between val_vendor and test")

    # 3. Calibration vs tuning slice isolation
    if families_by_split["val_calibration"] & families_by_split["val_tuning"]:
        raise AssertionError("family leakage between val_calibration and val_tuning")
    if vendors_by_split["val_calibration"] & vendors_by_split["val_tuning"]:
        raise AssertionError("vendor leakage between val_calibration and val_tuning")

    total_families = sum(len(families_by_split[sp]) for sp in PARTITION_SPLITS)
    if total_families != manifest["total_families"]:
        raise AssertionError(f"family coverage mismatch: {total_families} != {manifest['total_families']}")

    return {
        "status": "PASS",
        "total_families": total_families,
        "cutoff_date": cutoff.isoformat(),
        "train_vendors": len(train_pool_vendors),
        "val_vendor_heldout": len(vendors_by_split["val_vendor"]),
        "test_vendors": len(test_pool_vendors),
        "family_overlap": 0,
        "vendor_overlap": 0,
        "composite_key_overlap": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    args = parser.parse_args()
    report = verify_splits(args.splits_dir)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
