"""Vendor-, family-, and time-aware dataset splitter for Deltrix v3."""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

try:
    from .features import normalize_identifier
    from .split_dataset import UnionFind, read_csv, write_csv
except ImportError:
    from features import normalize_identifier
    from split_dataset import UnionFind, read_csv, write_csv

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data" / "v3"
DEFAULT_OUTPUT_DIR = DEFAULT_DATA_DIR / "splits"
CUTOFF_DATE = date(2026, 10, 1)


def _extract_distractor_vendor(notes: str) -> str | None:
    if not notes:
        return None
    for part in notes.split(";"):
        part = part.strip()
        if part.startswith("distractor_vendor="):
            return part.split("=", 1)[1].strip()
    return None


def build_v3_splits(
    data_dir: Path,
    output_dir: Path,
    seed: int = 42,
    cutoff_date: date = CUTOFF_DATE,
) -> dict:
    data_dir = Path(data_dir).resolve()
    output_dir = Path(output_dir).resolve()

    books = read_csv(data_dir / "books.csv")
    suppliers = read_csv(data_dir / "supplier.csv")
    answer_key = read_csv(data_dir / "answer_key.csv")
    answer_extra = read_csv(data_dir / "answer_key_extra.csv")
    vendors = read_csv(data_dir / "vendors.csv")

    books_by_id = {row["id"]: row for row in books}
    suppliers_by_id = {row["id"]: row for row in suppliers}
    if len(books_by_id) != len(books):
        raise ValueError("books IDs must be unique")
    if len(suppliers_by_id) != len(suppliers):
        raise ValueError("supplier IDs must be unique")

    uf = UnionFind()
    for row in books:
        uf.add(("books", row["id"]))
    for row in suppliers:
        uf.add(("supplier", row["id"]))

    # Group duplicate fingerprints on both sides
    for side, rows in (("books", books), ("supplier", suppliers)):
        by_fp = defaultdict(list)
        for row in rows:
            fp = (
                normalize_identifier(row["vendor"]),
                normalize_identifier(row["invoice"]),
                row["date"],
                row["amount"],
            )
            by_fp[fp].append(row["id"])
        for ids in by_fp.values():
            for rid in ids[1:]:
                uf.union((side, ids[0]), (side, rid))

    # Group via answer_key links
    for row in answer_key:
        bid, sid = row["books_id"], row["supplier_id"]
        if bid and sid:
            uf.union(("books", bid), ("supplier", sid))

    # Group via answer_key_extra group_id
    by_group = defaultdict(list)
    book_vendor_id: dict[str, str] = {}
    sup_vendor_id: dict[str, str] = {}
    family_extra_vendors: dict[tuple[str, str], set[str]] = defaultdict(set)

    for row in answer_extra:
        gid = row["group_id"]
        bid = row["books_id"]
        sid = row["supplier_id"]
        vid = row["vendor_id"]
        d_vid = _extract_distractor_vendor(row.get("notes", ""))
        if bid:
            by_group[gid].append(("books", bid))
            book_vendor_id[bid] = vid
            family_extra_vendors[("books", bid)].add(vid)
            if d_vid:
                family_extra_vendors[("books", bid)].add(d_vid)
        if sid:
            by_group[gid].append(("supplier", sid))
            sup_vendor_id[sid] = d_vid or vid
            family_extra_vendors[("supplier", sid)].add(vid)
            if d_vid:
                family_extra_vendors[("supplier", sid)].add(d_vid)
    for items in by_group.values():
        for item in items[1:]:
            uf.union(items[0], item)

    roots = sorted({uf.find(item) for item in uf.parent})
    root_to_family = {root: f"FAM3-{idx:06d}" for idx, root in enumerate(roots, start=1)}
    record_to_family = {item: root_to_family[uf.find(item)] for item in uf.parent}

    # Build vendor connected components so cross-vendor lookalike pairs stay in the same vendor pool
    v_uf = UnionFind()
    for v in vendors:
        v_uf.add(v["vendor_id"])
    family_vendors: dict[str, set[str]] = defaultdict(set)
    for item, fid in record_to_family.items():
        for vid in family_extra_vendors.get(item, ()):
            v_uf.add(vid)
            family_vendors[fid].add(vid)
    for vids in family_vendors.values():
        vlist = sorted(vids)
        for vid in vlist[1:]:
            v_uf.union(vlist[0], vid)

    vendor_activity = Counter()
    for vid in book_vendor_id.values():
        vendor_activity[vid] += 1

    comp_vendors: dict[str, list[str]] = defaultdict(list)
    for v in vendors:
        vid = v["vendor_id"]
        comp_vendors[v_uf.find(vid)].append(vid)

    # Sort components by total activity descending, break ties deterministically with seed
    rng = random.Random(seed)
    comp_items = []
    for root, vids in comp_vendors.items():
        act = sum(vendor_activity[v] for v in vids)
        comp_items.append((act, rng.random(), root, sorted(vids)))
    comp_items.sort(key=lambda x: (-x[0], x[1]))

    # Greedy balanced allocation: ~64% train, ~18% val_vendor, ~18% test_vendor
    targets = {"train": 0.64, "val": 0.18, "test": 0.18}
    pool_loads = {"train": 0.0, "val": 0.0, "test": 0.0}
    total_act = max(1, sum(x[0] for x in comp_items))
    vendor_pool: dict[str, str] = {}

    for act, _, _, vids in comp_items:
        # Choose pool most under its target share
        best_pool = min(
            ("train", "val", "test"),
            key=lambda p: (pool_loads[p] / total_act) / targets[p],
        )
        pool_loads[best_pool] += act
        for vid in vids:
            vendor_pool[vid] = best_pool

    # Sub-split val_vendors and train_vendors with serpentine pairing so both
    # calibration and tuning slices get balanced vendor counts and activity loads.
    cal_vendors: set[str] = set()
    tune_vendors: set[str] = set()
    for pool_name in ("val", "train"):
        pool_comps = [vids for _, _, _, vids in comp_items if vendor_pool[vids[0]] == pool_name]
        for idx, vids in enumerate(pool_comps):
            if (idx % 4) in (0, 3):
                cal_vendors.update(vids)
            else:
                tune_vendors.update(vids)

    # Compute min/max dates per family
    family_dates: dict[str, list[date]] = defaultdict(list)
    for row in books:
        fid = record_to_family[("books", row["id"])]
        family_dates[fid].append(date.fromisoformat(row["date"]))
    for row in suppliers:
        fid = record_to_family[("supplier", row["id"])]
        family_dates[fid].append(date.fromisoformat(row["date"]))

    split_by_family: dict[str, str] = {}
    for fid, dates in family_dates.items():
        vids = family_vendors[fid]
        pools = {vendor_pool[v] for v in vids}
        if len(pools) != 1:
            raise RuntimeError(f"family {fid} spans vendor pools {pools}")
        pool = next(iter(pools))
        min_d, max_d = min(dates), max(dates)
        if pool == "train":
            split_by_family[fid] = "train" if max_d < cutoff_date else "val_temporal"
        elif pool == "val":
            split_by_family[fid] = "val_vendor"
        else:
            split_by_family[fid] = "test" if min_d >= cutoff_date else "test_vendor_early"

    # Determine validation slice (calibration vs tuning) per family in val_temporal / val_vendor
    val_slice_by_family: dict[str, str] = {}
    for fid, sp in split_by_family.items():
        if sp in ("val_temporal", "val_vendor"):
            vids = family_vendors[fid]
            if all(v in cal_vendors for v in vids):
                val_slice_by_family[fid] = "val_calibration"
            elif all(v in tune_vendors for v in vids):
                val_slice_by_family[fid] = "val_tuning"
            else:
                val_slice_by_family[fid] = "val_calibration"

    # Prepare enriched rows
    books_out_fields = [*books[0].keys(), "family_id", "vendor_id"]
    sup_out_fields = [*suppliers[0].keys(), "family_id", "vendor_id"]
    ak_out_fields = [*answer_key[0].keys(), "family_id"]
    ake_out_fields = [*answer_extra[0].keys(), "family_id"]

    extra_by_pair: dict[tuple[str, str], dict] = {}
    for row in answer_extra:
        extra_by_pair[(row["books_id"], row["supplier_id"])] = row

    all_splits = (
        "train",
        "val_temporal",
        "val_vendor",
        "validation",
        "val_calibration",
        "val_tuning",
        "test",
        "test_vendor_early",
    )
    split_buffers: dict[str, dict[str, list[dict]]] = {
        sp: {"books": [], "supplier": [], "answer_key": [], "answer_key_extra": []}
        for sp in all_splits
    }

    def target_folders_for_family(fid: str) -> list[str]:
        base = split_by_family[fid]
        targets_list = [base]
        if base in ("val_temporal", "val_vendor"):
            targets_list.append("validation")
            targets_list.append(val_slice_by_family[fid])
        return targets_list

    for row in books:
        fid = record_to_family[("books", row["id"])]
        enriched = {**row, "family_id": fid, "vendor_id": book_vendor_id[row["id"]]}
        for folder in target_folders_for_family(fid):
            split_buffers[folder]["books"].append(enriched)

    for row in suppliers:
        fid = record_to_family[("supplier", row["id"])]
        enriched = {**row, "family_id": fid, "vendor_id": sup_vendor_id[row["id"]]}
        for folder in target_folders_for_family(fid):
            split_buffers[folder]["supplier"].append(enriched)

    for row in answer_key:
        if row["books_id"]:
            fid = record_to_family[("books", row["books_id"])]
        else:
            fid = record_to_family[("supplier", row["supplier_id"])]
        enriched = {**row, "family_id": fid}
        for folder in target_folders_for_family(fid):
            split_buffers[folder]["answer_key"].append(enriched)

    for row in answer_extra:
        if row["books_id"]:
            fid = record_to_family[("books", row["books_id"])]
        else:
            fid = record_to_family[("supplier", row["supplier_id"])]
        enriched = {**row, "family_id": fid}
        for folder in target_folders_for_family(fid):
            split_buffers[folder]["answer_key_extra"].append(enriched)

    output_dir.mkdir(parents=True, exist_ok=True)
    summary = {}
    for sp in all_splits:
        sp_dir = output_dir / sp
        sp_dir.mkdir(parents=True, exist_ok=True)
        write_csv(sp_dir / "books.csv", split_buffers[sp]["books"], books_out_fields)
        write_csv(sp_dir / "supplier.csv", split_buffers[sp]["supplier"], sup_out_fields)
        write_csv(sp_dir / "answer_key.csv", split_buffers[sp]["answer_key"], ak_out_fields)
        write_csv(sp_dir / "answer_key_extra.csv", split_buffers[sp]["answer_key_extra"], ake_out_fields)
        summary[sp] = {
            "books": len(split_buffers[sp]["books"]),
            "suppliers": len(split_buffers[sp]["supplier"]),
            "answer_key": len(split_buffers[sp]["answer_key"]),
            "families": len({r["family_id"] for r in split_buffers[sp]["answer_key"]}),
            "vendors": len({r["vendor_id"] for r in split_buffers[sp]["books"]}),
        }

    manifest = {
        "seed": seed,
        "cutoff_date": cutoff_date.isoformat(),
        "total_families": len(family_dates),
        "vendor_pools": {
            "train": sorted(v for v, p in vendor_pool.items() if p == "train"),
            "val": sorted(v for v, p in vendor_pool.items() if p == "val"),
            "test": sorted(v for v, p in vendor_pool.items() if p == "test"),
            "val_calibration": sorted(cal_vendors),
            "val_tuning": sorted(tune_vendors),
        },
        "splits": summary,
    }
    (output_dir / "split_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest = build_v3_splits(args.data_dir, args.output_dir, seed=args.seed)
    print(f"Created v3 splits in {args.output_dir.resolve()} (cutoff={manifest['cutoff_date']}, seed={manifest['seed']}):")
    for sp, info in manifest["splits"].items():
        print(f"  {sp:<18} books={info['books']:>6}  suppliers={info['suppliers']:>6}  families={info['families']:>6}  vendors={info['vendors']:>3}")


if __name__ == "__main__":
    main()
