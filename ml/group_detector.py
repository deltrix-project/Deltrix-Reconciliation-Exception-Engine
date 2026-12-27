"""Bounded subset-sum detector for split and many-to-one payments (always REVIEW)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations
from typing import Any, Mapping, Sequence

try:
    from .features_v3 import vendor_cluster_key
except ImportError:
    from features_v3 import vendor_cluster_key

MAX_GROUP_SIZE = 4
MAX_POOL_PER_ANCHOR = 18
MAX_COMBOS_PER_ANCHOR = 1500
MAX_DATE_WINDOW_DAYS = 35
DEFAULT_SUM_TOLERANCE = Decimal("1.00")


@dataclass(frozen=True)
class GroupMatch:
    group_type: str  # "split_payment" or "many_to_one"
    books_ids: tuple[str, ...]
    supplier_ids: tuple[str, ...]
    total_amount: Decimal
    best_candidate_supplier_id: str
    reason: str


def _to_dec(val: Any) -> Decimal:
    return val if isinstance(val, Decimal) else Decimal(str(val))


def _to_date(val: Any) -> date:
    return val if isinstance(val, date) else date.fromisoformat(str(val))


def _subset_sum_match(
    target: Decimal,
    candidates: list[dict[str, Any]],
    min_k: int = 2,
    max_k: int = 3,
    tolerance: Decimal = DEFAULT_SUM_TOLERANCE,
) -> list[dict[str, Any]] | None:
    """Find the tightest subset of size 2..max_k summing within tolerance of target."""
    if len(candidates) < min_k:
        return None
    pool = candidates[:MAX_POOL_PER_ANCHOR]
    best_diff: Decimal | None = None
    best_combo: tuple[dict[str, Any], ...] | None = None
    checked = 0
    for k in range(min_k, min(max_k, len(pool)) + 1):
        for combo in combinations(pool, k):
            checked += 1
            if checked > MAX_COMBOS_PER_ANCHOR:
                break
            total = sum((c["amt"] for c in combo), Decimal("0.00"))
            diff = abs(total - target)
            if diff <= tolerance and (best_diff is None or diff < best_diff):
                best_diff = diff
                best_combo = combo
                if diff == Decimal("0.00"):
                    return list(best_combo)
        if checked > MAX_COMBOS_PER_ANCHOR:
            break
    return list(best_combo) if best_combo is not None else None


def detect_group_payments(
    unmatched_books: Sequence[Mapping[str, Any]],
    unmatched_suppliers: Sequence[Mapping[str, Any]],
    tolerance: Decimal = DEFAULT_SUM_TOLERANCE,
    max_group_size: int = MAX_GROUP_SIZE,
) -> dict[str, GroupMatch]:
    """Detect bounded split (1->k) and many-to-one (k->1) payments among unmatched records.

    Returns a mapping from books_id -> GroupMatch. Callers must route these to REVIEW (never ACCEPT).
    """
    if not unmatched_books or not unmatched_suppliers:
        return {}

    b_items = [
        {
            "id": str(r["id"]),
            "cluster": vendor_cluster_key(str(r["vendor"])),
            "amt": _to_dec(r["amount"]),
            "date": _to_date(r["date"]),
        }
        for r in unmatched_books
    ]
    s_items = [
        {
            "id": str(r["id"]),
            "cluster": vendor_cluster_key(str(r["vendor"])),
            "amt": _to_dec(r["amount"]),
            "date": _to_date(r["date"]),
        }
        for r in unmatched_suppliers
    ]

    s_by_cluster: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in s_items:
        s_by_cluster[s["cluster"]].append(s)

    b_by_cluster: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in b_items:
        b_by_cluster[b["cluster"]].append(b)

    results: dict[str, GroupMatch] = {}
    used_books: set[str] = set()
    used_suppliers: set[str] = set()

    # 1. Split payments: 1 book -> 2..max_group_size suppliers
    for b in b_items:
        if b["amt"] <= Decimal("0.00"):
            continue
        pool = [
            s for s in s_by_cluster.get(b["cluster"], ())
            if s["id"] not in used_suppliers
            and Decimal("0.00") < s["amt"] < b["amt"]
            and abs((s["date"] - b["date"]).days) <= MAX_DATE_WINDOW_DAYS
        ]
        if len(pool) < 2:
            continue
        pool.sort(key=lambda s: (abs((s["date"] - b["date"]).days), -s["amt"]))
        combo = _subset_sum_match(b["amt"], pool, min_k=2, max_k=min(3, max_group_size), tolerance=tolerance)
        if combo is not None:
            total = sum((c["amt"] for c in combo), Decimal("0.00"))
            s_ids = tuple(c["id"] for c in combo)
            used_books.add(b["id"])
            used_suppliers.update(s_ids)
            best_s = max(combo, key=lambda c: c["amt"])["id"]
            reason = f"possible split payment: supplier ids {', '.join(s_ids)} total {total:.2f}"
            results[b["id"]] = GroupMatch(
                group_type="split_payment",
                books_ids=(b["id"],),
                supplier_ids=s_ids,
                total_amount=total,
                best_candidate_supplier_id=best_s,
                reason=reason,
            )

    # 2. Many-to-one payments: 2..max_group_size books -> 1 supplier
    for s in s_items:
        if s["id"] in used_suppliers or s["amt"] <= Decimal("0.00"):
            continue
        pool = [
            b for b in b_by_cluster.get(s["cluster"], ())
            if b["id"] not in used_books
            and Decimal("0.00") < b["amt"] < s["amt"]
            and abs((b["date"] - s["date"]).days) <= MAX_DATE_WINDOW_DAYS
        ]
        if len(pool) < 2:
            continue
        pool.sort(key=lambda b: (abs((b["date"] - s["date"]).days), -b["amt"]))
        combo = _subset_sum_match(s["amt"], pool, min_k=2, max_k=min(max_group_size, 4), tolerance=tolerance)
        if combo is not None:
            total = sum((c["amt"] for c in combo), Decimal("0.00"))
            b_ids = tuple(c["id"] for c in combo)
            used_books.update(b_ids)
            used_suppliers.add(s["id"])
            reason = f"possible combined payment: books ids {', '.join(b_ids)} total {total:.2f}"
            gm = GroupMatch(
                group_type="many_to_one",
                books_ids=b_ids,
                supplier_ids=(s["id"],),
                total_amount=total,
                best_candidate_supplier_id=s["id"],
                reason=reason,
            )
            for bid in b_ids:
                results[bid] = gm

    return results
