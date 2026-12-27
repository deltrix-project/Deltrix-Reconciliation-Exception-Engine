"""Realistic v3 synthetic reconciliation dataset generator."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "data" / "v3"
START_DATE = date(2025, 1, 1)
END_DATE = date(2026, 12, 31)
GST_RATES = (Decimal("1.05"), Decimal("1.12"), Decimal("1.18"), Decimal("1.28"))
OCR_SWAPS = {"0": "O", "O": "0", "1": "l", "l": "1", "5": "S", "S": "5", "8": "B", "B": "8", "2": "Z", "Z": "2"}

SYLLABLES_A = (
    "Anand", "Aarav", "Bharat", "Bhatia", "Chandra", "Deccan", "Desai", "Ganga",
    "Gupta", "Hari", "Indus", "Jain", "Joshi", "Kaveri", "Kapoor", "Kiran",
    "Krishna", "Kulkarni", "Lakshmi", "Mahadev", "Malhotra", "Mehta", "Mitra",
    "Mohan", "Nagar", "Narmada", "Navratna", "Nilgiri", "Omkar", "Patel",
    "Prakash", "Raghav", "Rao", "Sagar", "Sahyadri", "Sankalp", "Saraswati",
    "Sharma", "Shakti", "Shree", "Siddharth", "Singhal", "Surya", "Triveni",
    "Uday", "Varma", "Vikas", "Vindhya", "Yamuna", "Zaveri",
)
INDUSTRY_WORDS = (
    "Traders", "Logistics", "Textiles", "Pharma", "Electronics", "Packaging",
    "Systems", "Auto Parts", "Agro", "Engineering", "Chemicals", "Supply",
    "Distributors", "Industries", "Metals", "Foods", "Polymers", "Hardware",
)
LEGAL_SUFFIXES = ("Pvt Ltd", "LLP", "Enterprises", "Corp", "Industries", "Co")
INDUSTRIES = (
    "Trading", "Logistics", "Textiles", "Pharma", "Electronics", "Packaging",
    "Software", "Auto Parts", "Agro", "Engineering", "Chemicals", "Retail",
)
INVOICE_STYLES = (
    "FY_SLASH",      # 2025-26/0153
    "FY_TAG_INV",    # FY26/INV/00153
    "CODE_FY_NUM",   # ST/25-26/1042
    "INV_DASH",      # INV-00412
    "BILL_SLASH",    # BILL/8832
    "SHORT_PREFIX",  # TX-2026-0091
)

DIFFICULTY_PROFILES = {
    "easy": {
        "clean": 0.56,
        "format_variant": 0.08,
        "date_shift": 0.06,
        "rounding": 0.05,
        "amount_gap": 0.03,
        "typo_invoice": 0.03,
        "vendor_alias": 0.04,
        "ocr_confusion": 0.01,
        "digit_transposition": 0.01,
        "truncated_invoice": 0.01,
        "date_swap": 0.01,
        "month_boundary": 0.01,
        "tax_variant": 0.02,
        "credit_note": 0.01,
        "split_payment": 0.01,
        "many_to_one": 0.01,
        "lookalike": 0.01,
        "cross_vendor_lookalike": 0.01,
        "missing_supplier": 0.01,
        "combined": 0.02,
    },
    "realistic": {
        "clean": 0.30,
        "format_variant": 0.08,
        "date_shift": 0.05,
        "rounding": 0.05,
        "amount_gap": 0.04,
        "typo_invoice": 0.03,
        "vendor_alias": 0.09,
        "ocr_confusion": 0.03,
        "digit_transposition": 0.03,
        "truncated_invoice": 0.03,
        "date_swap": 0.02,
        "month_boundary": 0.03,
        "tax_variant": 0.04,
        "credit_note": 0.02,
        "split_payment": 0.02,
        "many_to_one": 0.02,
        "lookalike": 0.02,
        "cross_vendor_lookalike": 0.02,
        "missing_supplier": 0.02,
        "combined": 0.06,
    },
    "hard": {
        "clean": 0.16,
        "format_variant": 0.07,
        "date_shift": 0.05,
        "rounding": 0.05,
        "amount_gap": 0.05,
        "typo_invoice": 0.04,
        "vendor_alias": 0.11,
        "ocr_confusion": 0.04,
        "digit_transposition": 0.04,
        "truncated_invoice": 0.04,
        "date_swap": 0.03,
        "month_boundary": 0.03,
        "tax_variant": 0.05,
        "credit_note": 0.03,
        "split_payment": 0.03,
        "many_to_one": 0.03,
        "lookalike": 0.03,
        "cross_vendor_lookalike": 0.03,
        "missing_supplier": 0.02,
        "combined": 0.07,
    },
}

# Order used to pick primary_scenario when perturbations are combined.
SCENARIO_PRIORITY = (
    "ocr_confusion",
    "digit_transposition",
    "typo_invoice",
    "tax_variant",
    "amount_gap",
    "credit_note",
    "date_swap",
    "month_boundary",
    "date_shift",
    "truncated_invoice",
    "format_variant",
    "vendor_alias",
    "rounding",
)


@dataclass
class VendorProfile:
    vendor_id: str
    canonical_name: str
    industry: str
    size_tier: str
    activity_weight: float
    invoice_style: str
    code_prefix: str
    aliases: list[str]
    log_mean: float
    log_sigma: float
    recurring_amounts: list[Decimal]
    next_seq: int
    lookalike_partner: str | None = None


def _norm(val: str) -> str:
    return "".join(ch for ch in val.upper() if ch.isalnum())


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _make_aliases(base_name: str, industry_word: str, suffix: str, rng: random.Random) -> list[str]:
    candidates: list[str] = []
    if suffix == "Pvt Ltd":
        candidates.append(f"{base_name} {industry_word} Private Limited")
        candidates.append(f"{base_name} {industry_word} P. Ltd.")
    elif suffix == "LLP":
        candidates.append(f"{base_name} {industry_word} Limited Liability Partnership")
    else:
        candidates.append(f"{base_name} {industry_word} Pvt Ltd")

    candidates.append(f"{base_name} {industry_word}")
    candidates.append(f"{base_name} & Co {suffix}".replace("Co Co", "Co"))
    candidates.append(f"{base_name} and {industry_word} {suffix}")
    candidates.append(f"{base_name.upper()} {industry_word[:4].upper()} {suffix.upper()}")

    # Add a single-char vendor typo alias
    if len(base_name) > 4:
        pos = rng.randint(1, len(base_name) - 2)
        typo_base = base_name[:pos] + base_name[pos + 1:]
        candidates.append(f"{typo_base} {industry_word} {suffix}")

    deduped: list[str] = []
    seen = {_norm(f"{base_name} {industry_word} {suffix}")}
    for alias in candidates:
        key = _norm(alias)
        if key and key not in seen:
            seen.add(key)
            deduped.append(alias)
    rng.shuffle(deduped)
    count = rng.randint(1, min(4, len(deduped)))
    return deduped[:count]


def build_vendors(rng: random.Random, vendor_count: int = 165) -> list[VendorProfile]:
    """Build 165+ synthetic Indian-style vendors with heavy-tailed activity and aliases."""
    vendors: list[VendorProfile] = []
    used_names: set[str] = set()

    # Deterministic pairing of syllables + industries to guarantee >= 165 unique names.
    combos = [(a, w, s) for a in SYLLABLES_A for w in INDUSTRY_WORDS for s in LEGAL_SUFFIXES]
    rng.shuffle(combos)

    for idx in range(1, vendor_count + 1):
        base, word, suffix = combos[idx - 1]
        canonical = f"{base} {word} {suffix}"
        while _norm(canonical) in used_names:
            base, word, suffix = combos[idx + vendor_count]
            canonical = f"{base} {word} {suffix}"
        used_names.add(_norm(canonical))

        # Heavy-tailed Zipf-like activity: top few vendors generate thousands, tail generates handfuls.
        rank_weight = 1.0 / ((idx + 1.5) ** 1.35)
        if idx <= 12:
            tier = "enterprise"
            rank_weight *= 2.2
        elif idx <= 50:
            tier = "midmarket"
        else:
            tier = "smb"

        style = INVOICE_STYLES[(idx - 1) % len(INVOICE_STYLES)]
        code_prefix = (base[:2] + word[:1]).upper()
        aliases = _make_aliases(base, word, suffix, rng)
        log_mean = rng.uniform(7.2, 10.6)
        log_sigma = rng.uniform(0.55, 1.05)
        recurring = [
            _q2(Decimal(str(round(math.exp(log_mean) * mult, -1))))
            for mult in (0.6, 1.2)
        ]
        recurring = [max(Decimal("500.00"), amt) for amt in recurring]

        vendors.append(
            VendorProfile(
                vendor_id=f"VND-{idx:03d}",
                canonical_name=canonical,
                industry=INDUSTRIES[(idx - 1) % len(INDUSTRIES)],
                size_tier=tier,
                activity_weight=rank_weight,
                invoice_style=style,
                code_prefix=code_prefix,
                aliases=aliases,
                log_mean=log_mean,
                log_sigma=log_sigma,
                recurring_amounts=recurring,
                next_seq=rng.randint(100, 900),
            )
        )

    # Create 6 pairs of vendors that share similar invoice numbering style and sequence ranges
    # to produce natural cross-vendor lookalikes.
    for pair_idx in range(6):
        left = vendors[pair_idx * 2 + 10]
        right = vendors[pair_idx * 2 + 11]
        left.invoice_style = "INV_DASH"
        right.invoice_style = "INV_DASH"
        shared_start = 1000 + pair_idx * 1000
        left.next_seq = shared_start
        right.next_seq = shared_start
        left.lookalike_partner = right.vendor_id
        right.lookalike_partner = left.vendor_id

    return vendors


def _build_date_pool() -> tuple[list[date], list[float]]:
    """Build 24 months of dates with weekday, month-end, and quarter-end weights."""
    dates: list[date] = []
    weights: list[float] = []
    cur = START_DATE
    while cur <= END_DATE:
        w = 1.0
        wd = cur.weekday()
        if wd == 5:
            w *= 0.12
        elif wd == 6:
            w *= 0.03
        # Month-end spike
        if cur.day >= 26:
            w *= 2.8
        elif cur.day <= 3:
            w *= 1.4
        # Quarter-end spike (Mar, Jun, Sep, Dec)
        if cur.month in (3, 6, 9, 12) and cur.day >= 20:
            w *= 1.7
        dates.append(cur)
        weights.append(w)
        cur += timedelta(days=1)
    return dates, weights


def _sample_posting_lag(rng: random.Random) -> int:
    """Long-tailed posting lag distribution between books and supplier."""
    r = rng.random()
    if r < 0.42:
        return 0
    if r < 0.74:
        return rng.randint(1, 3)
    if r < 0.90:
        return rng.randint(4, 10)
    if r < 0.97:
        return rng.randint(11, 28)
    return rng.randint(-3, -1)


def _fy_label(d: date) -> tuple[str, str]:
    # Indian FY Apr-Mar
    start_yr = d.year if d.month >= 4 else d.year - 1
    end_yr = (start_yr + 1) % 100
    return f"{start_yr}-{end_yr:02d}", f"FY{end_yr:02d}"


def _next_invoice(vendor: VendorProfile, tx_date: date, rng: random.Random, is_credit: bool = False) -> str:
    # Gaps in sequence + occasional reused numbers across years.
    vendor.next_seq += rng.choices([1, 2, 3, 7], weights=[0.78, 0.14, 0.05, 0.03])[0]
    seq = vendor.next_seq
    if not is_credit and rng.random() < 0.04:
        # Reused number from an earlier sequence range across years
        seq = rng.randint(101, 220)
    fy_long, fy_short = _fy_label(tx_date)
    if is_credit:
        return f"CN-{vendor.code_prefix}-{seq:04d}"
    style = vendor.invoice_style
    if style == "FY_SLASH":
        return f"{fy_long}/{seq:04d}"
    if style == "FY_TAG_INV":
        return f"{fy_short}/INV/{seq:05d}"
    if style == "CODE_FY_NUM":
        return f"{vendor.code_prefix}/{fy_long[2:]}/{seq:04d}"
    if style == "INV_DASH":
        return f"INV-{seq:04d}"
    if style == "BILL_SLASH":
        return f"BILL/{seq:04d}"
    return f"{vendor.code_prefix[:2]}-{tx_date.year}-{seq:04d}"


def _sample_amount(vendor: VendorProfile, rng: random.Random, is_credit: bool = False) -> Decimal:
    r = rng.random()
    if r < 0.12:
        amt = rng.choice(vendor.recurring_amounts)
    elif r < 0.27:
        raw = math.exp(rng.gauss(vendor.log_mean, vendor.log_sigma))
        step = rng.choice((100, 500, 1000))
        amt = _q2(Decimal(str(max(step, round(raw / step) * step))))
    elif r < 0.35:
        # Multi-line sum of 2-4 line items
        lines = rng.randint(2, 4)
        total = Decimal("0.00")
        for _ in range(lines):
            val = max(120.0, math.exp(rng.gauss(vendor.log_mean - 0.8, vendor.log_sigma * 0.8)))
            total += _q2(Decimal(str(round(val, 2))))
        amt = total
    else:
        raw = max(150.0, min(450000.0, math.exp(rng.gauss(vendor.log_mean, vendor.log_sigma))))
        amt = _q2(Decimal(str(round(raw, 2))))
    if is_credit:
        amt = -abs(amt)
    return amt


def _perturb_format(invoice: str, rng: random.Random) -> str:
    choices = [
        invoice.replace("-", "/").replace("/", "-"),
        invoice.lower(),
        invoice.replace("-", "").replace("/", ""),
        invoice.replace("/", " "),
    ]
    # Strip or add leading zeros in trailing digits
    i = len(invoice) - 1
    while i >= 0 and invoice[i].isdigit():
        i -= 1
    prefix, digits = invoice[:i + 1], invoice[i + 1:]
    if digits:
        stripped = digits.lstrip("0") or "0"
        if stripped != digits:
            choices.append(prefix + stripped)
        else:
            choices.append(prefix + digits.zfill(len(digits) + 1))
    valid = [c for c in choices if c != invoice]
    return rng.choice(valid) if valid else invoice.lower()


def _perturb_truncate(invoice: str, rng: random.Random) -> str:
    if "/" in invoice:
        parts = invoice.split("/")
        return parts[-1] if len(parts[-1]) >= 3 else "/".join(parts[-2:])
    if "-" in invoice:
        parts = invoice.split("-")
        return parts[-1] if len(parts[-1]) >= 3 else "-".join(parts[-2:])
    return invoice[2:] if len(invoice) > 4 else invoice


def _perturb_typo(invoice: str, rng: random.Random) -> str:
    digit_pos = [idx for idx, ch in enumerate(invoice) if ch.isdigit()]
    if not digit_pos:
        return invoice + "1"
    pos = rng.choice(digit_pos)
    old_d = int(invoice[pos])
    new_d = (old_d + rng.randint(1, 9)) % 10
    return invoice[:pos] + str(new_d) + invoice[pos + 1:]


def _perturb_ocr(invoice: str, rng: random.Random) -> str:
    candidates = [idx for idx, ch in enumerate(invoice) if ch in OCR_SWAPS]
    if candidates:
        pos = rng.choice(candidates)
        return invoice[:pos] + OCR_SWAPS[invoice[pos]] + invoice[pos + 1:]
    return _perturb_typo(invoice, rng)


def _perturb_transposition(invoice: str, rng: random.Random) -> str:
    pairs = [
        idx for idx in range(len(invoice) - 1)
        if invoice[idx].isdigit() and invoice[idx + 1].isdigit() and invoice[idx] != invoice[idx + 1]
    ]
    if pairs:
        pos = rng.choice(pairs)
        return invoice[:pos] + invoice[pos + 1] + invoice[pos] + invoice[pos + 2:]
    return _perturb_typo(invoice, rng)


def _perturb_date_swap(d: date) -> date | None:
    if d.day <= 12 and d.month != d.day:
        try:
            return date(d.year, d.day, d.month)
        except ValueError:
            return None
    return None


def _perturb_month_boundary(d: date, rng: random.Random) -> tuple[date, date]:
    # Move books date near month-end and supplier date into next month
    if d.month == 12:
        b_date = date(d.year, 12, rng.choice((29, 30, 31)))
    else:
        next_first = date(d.year, d.month + 1, 1)
        last_day = (next_first - timedelta(days=1)).day
        b_date = date(d.year, d.month, rng.choice((last_day - 1, last_day)))
    s_date = b_date + timedelta(days=rng.randint(1, 4))
    if s_date > END_DATE:
        b_date = date(2026, 11, 30)
        s_date = date(2026, 12, rng.randint(1, 3))
    return b_date, s_date


def _apply_single_perturbation(
    kind: str,
    vendor: VendorProfile,
    b_inv: str,
    b_date: date,
    b_amt: Decimal,
    s_vendor: str,
    s_inv: str,
    s_date: date,
    s_amt: Decimal,
    rng: random.Random,
) -> tuple[str, date, Decimal, str, str, date, Decimal, bool]:
    used_alias = False
    if kind == "format_variant":
        s_inv = _perturb_format(s_inv, rng)
    elif kind == "truncated_invoice":
        s_inv = _perturb_truncate(s_inv, rng)
    elif kind == "typo_invoice":
        s_inv = _perturb_typo(s_inv, rng)
    elif kind == "ocr_confusion":
        s_inv = _perturb_ocr(s_inv, rng)
    elif kind == "digit_transposition":
        s_inv = _perturb_transposition(s_inv, rng)
    elif kind == "vendor_alias":
        s_vendor = rng.choice(vendor.aliases)
        used_alias = True
    elif kind == "date_shift":
        shift = rng.choice((-6, -5, -4, -3, 3, 4, 5, 6, 8, 12))
        s_date = min(END_DATE, max(START_DATE, b_date + timedelta(days=shift)))
    elif kind == "date_swap":
        swapped = _perturb_date_swap(b_date)
        if swapped is not None:
            s_date = swapped
        else:
            s_date = min(END_DATE, max(START_DATE, b_date + timedelta(days=rng.choice((5, 7, -5)))))
    elif kind == "month_boundary":
        b_date, s_date = _perturb_month_boundary(b_date, rng)
    elif kind == "rounding":
        delta = rng.choice((Decimal("0.40"), Decimal("-0.60"), Decimal("0.25"), Decimal("-0.35"), Decimal("0.85")))
        s_amt = _q2(s_amt + delta)
    elif kind == "amount_gap":
        pct = rng.choice((Decimal("0.97"), Decimal("1.03")))
        delta = rng.choice((Decimal("10.00"), Decimal("-10.00"), Decimal("25.00"), Decimal("-15.00")))
        s_amt = _q2(s_amt + delta) if rng.random() < 0.7 else _q2(s_amt * pct)
    elif kind == "tax_variant":
        rate = rng.choice(GST_RATES)
        s_amt = _q2(s_amt * rate) if rng.random() < 0.5 else _q2(s_amt / rate)
    return b_inv, b_date, b_amt, s_vendor, s_inv, s_date, s_amt, used_alias


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_dataset(
    books_count: int = 60000,
    seed: int = 42,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    difficulty: str = "realistic",
) -> dict:
    if books_count < 1:
        raise ValueError("books_count must be positive")
    if difficulty not in DIFFICULTY_PROFILES:
        raise ValueError(f"unknown difficulty: {difficulty}")

    rng = random.Random(seed)
    vendors = build_vendors(rng, vendor_count=165)
    vendor_by_id = {v.vendor_id: v for v in vendors}
    vendor_weights = [v.activity_weight for v in vendors]
    date_pool, date_weights = _build_date_pool()

    profile = DIFFICULTY_PROFILES[difficulty]
    scenarios_list = list(profile.keys())
    scenario_weights = [profile[s] for s in scenarios_list]

    books_rows: list[list[str | int]] = []
    supplier_rows: list[list[str | int]] = []
    answer_key_rows: list[list[str | int]] = []
    extra_rows: list[list[str | int]] = []

    seen_composite_keys: set[tuple[str, str, str, str]] = set()

    next_book_id = 1
    next_supplier_id = max(100000, books_count + 10000)
    next_group_num = 1

    matched_supplier_records: list[tuple[list[str | int], str, str]] = []
    matched_books_records: list[tuple[list[str | int], str, str]] = []

    def unique_invoice(vendor: VendorProfile, tx_date: date, amt: Decimal, is_credit: bool = False) -> str:
        inv = _next_invoice(vendor, tx_date, rng, is_credit=is_credit)
        key = (_norm(vendor.canonical_name), _norm(inv), f"{amt:.2f}", tx_date.isoformat())
        while key in seen_composite_keys:
            vendor.next_seq += 1
            inv = _next_invoice(vendor, tx_date, rng, is_credit=is_credit)
            key = (_norm(vendor.canonical_name), _norm(inv), f"{amt:.2f}", tx_date.isoformat())
        seen_composite_keys.add(key)
        return inv

    # Leave ~1.5% budget for duplicate_books if books_count >= 100
    dup_books_target = max(1, int(round(books_count * 0.015))) if books_count >= 100 else 0
    core_books_target = books_count - dup_books_target

    while len(books_rows) < core_books_target:
        remaining = core_books_target - len(books_rows)
        scenario = rng.choices(scenarios_list, weights=scenario_weights, k=1)[0]
        if scenario == "many_to_one" and remaining < 2:
            scenario = "clean"

        vendor = rng.choices(vendors, weights=vendor_weights, k=1)[0]
        b_date = rng.choices(date_pool, weights=date_weights, k=1)[0]
        lag = _sample_posting_lag(rng)
        s_date = min(END_DATE, max(START_DATE, b_date + timedelta(days=lag)))

        group_id = f"GRP-{next_group_num:06d}"
        next_group_num += 1

        if scenario == "split_payment":
            n_parts = 2 if rng.random() < 0.72 else 3
            b_amt = _sample_amount(vendor, rng)
            if b_amt < Decimal("50.00"):
                b_amt = Decimal("1500.00")
            b_inv = unique_invoice(vendor, b_date, b_amt)
            bid = next_book_id
            next_book_id += 1
            b_rec = [bid, vendor.canonical_name, b_inv, b_date.isoformat(), f"{b_amt:.2f}"]
            books_rows.append(b_rec)

            # Partition amount into n_parts positive amounts summing to b_amt
            parts: list[Decimal] = []
            rem_amt = b_amt
            for p_idx in range(n_parts - 1):
                frac = Decimal(str(round(rng.uniform(0.25, 0.55), 4)))
                part = _q2(rem_amt * frac)
                if part <= Decimal("1.00"):
                    part = Decimal("10.00")
                parts.append(part)
                rem_amt -= part
            parts.append(_q2(rem_amt))

            use_alias = rng.random() < 0.20
            s_vend_name = rng.choice(vendor.aliases) if use_alias else vendor.canonical_name
            for p_idx, part_amt in enumerate(parts, start=1):
                sid = next_supplier_id
                next_supplier_id += 1
                p_date = min(END_DATE, max(START_DATE, s_date + timedelta(days=rng.randint(0, 5))))
                s_inv = f"{b_inv}/P{p_idx}" if rng.random() < 0.7 else b_inv
                seen_composite_keys.add((_norm(s_vend_name), _norm(s_inv), f"{part_amt:.2f}", p_date.isoformat()))
                s_rec = [sid, s_vend_name, s_inv, p_date.isoformat(), f"{part_amt:.2f}"]
                supplier_rows.append(s_rec)
                answer_key_rows.append([bid, sid, "match", "split_payment"])
                extra_rows.append([group_id, bid, sid, vendor.vendor_id, int(use_alias), "split_payment", f"split_payment({n_parts})", ""])
            continue

        if scenario == "many_to_one":
            n_books = min(remaining, 2 if rng.random() < 0.75 else 3)
            use_alias = rng.random() < 0.20
            s_vend_name = rng.choice(vendor.aliases) if use_alias else vendor.canonical_name
            total_amt = Decimal("0.00")
            created_books: list[tuple[int, str, date, Decimal]] = []
            for _ in range(n_books):
                b_amt_i = _sample_amount(vendor, rng)
                b_date_i = min(END_DATE, max(START_DATE, b_date + timedelta(days=rng.randint(-4, 4))))
                b_inv_i = unique_invoice(vendor, b_date_i, b_amt_i)
                bid = next_book_id
                next_book_id += 1
                b_rec = [bid, vendor.canonical_name, b_inv_i, b_date_i.isoformat(), f"{b_amt_i:.2f}"]
                books_rows.append(b_rec)
                total_amt += b_amt_i
                created_books.append((bid, b_inv_i, b_date_i, b_amt_i))

            sid = next_supplier_id
            next_supplier_id += 1
            s_inv = f"CONSOL-{created_books[0][1]}" if rng.random() < 0.6 else created_books[0][1]
            seen_composite_keys.add((_norm(s_vend_name), _norm(s_inv), f"{total_amt:.2f}", s_date.isoformat()))
            s_rec = [sid, s_vend_name, s_inv, s_date.isoformat(), f"{total_amt:.2f}"]
            supplier_rows.append(s_rec)
            for bid, _, _, _ in created_books:
                answer_key_rows.append([bid, sid, "match", "many_to_one"])
                extra_rows.append([group_id, bid, sid, vendor.vendor_id, int(use_alias), "many_to_one", f"many_to_one({n_books})", ""])
            continue

        is_credit = scenario == "credit_note"
        b_amt = _sample_amount(vendor, rng, is_credit=is_credit)
        b_inv = unique_invoice(vendor, b_date, b_amt, is_credit=is_credit)
        bid = next_book_id
        next_book_id += 1
        b_rec = [bid, vendor.canonical_name, b_inv, b_date.isoformat(), f"{b_amt:.2f}"]

        if scenario == "missing_supplier":
            books_rows.append(b_rec)
            answer_key_rows.append([bid, "", "no_partner", "missing_supplier"])
            extra_rows.append([group_id, bid, "", vendor.vendor_id, 0, "missing_supplier", "missing_supplier", ""])
            continue

        if scenario in ("lookalike", "cross_vendor_lookalike"):
            books_rows.append(b_rec)
            sid = next_supplier_id
            next_supplier_id += 1
            if scenario == "cross_vendor_lookalike":
                if vendor.lookalike_partner:
                    other = vendor_by_id[vendor.lookalike_partner]
                else:
                    # Pick a deterministic partner from the same parity bucket to avoid giant connected components
                    idx_v = int(vendor.vendor_id.split("-")[1])
                    partner_idx = idx_v + 1 if idx_v % 2 == 1 and idx_v < len(vendors) else max(1, idx_v - 1)
                    other = vendor_by_id[f"VND-{partner_idx:03d}"]
                fake_vendor = other.canonical_name
                fake_inv = _perturb_typo(b_inv, rng)
                fake_amt = b_amt if rng.random() < 0.7 else _q2(b_amt * Decimal("1.01"))
                seen_composite_keys.add((_norm(fake_vendor), _norm(fake_inv), f"{fake_amt:.2f}", s_date.isoformat()))
                supplier_rows.append([sid, fake_vendor, fake_inv, s_date.isoformat(), f"{fake_amt:.2f}"])
                answer_key_rows.append([bid, sid, "no_partner", "cross_vendor_lookalike"])
                extra_rows.append([group_id, bid, sid, vendor.vendor_id, 0, "cross_vendor_lookalike", "cross_vendor_lookalike", f"distractor_vendor={other.vendor_id}"])
            else:
                fake_inv = _perturb_typo(b_inv, rng)
                fake_amt = _q2(b_amt * Decimal("1.01")) if rng.random() < 0.6 else b_amt
                seen_composite_keys.add((_norm(vendor.canonical_name), _norm(fake_inv), f"{fake_amt:.2f}", s_date.isoformat()))
                supplier_rows.append([sid, vendor.canonical_name, fake_inv, s_date.isoformat(), f"{fake_amt:.2f}"])
                answer_key_rows.append([bid, sid, "no_partner", "lookalike"])
                extra_rows.append([group_id, bid, sid, vendor.vendor_id, 0, "lookalike", "lookalike", ""])
            continue

        s_vendor = vendor.canonical_name
        s_inv = b_inv
        s_amt = b_amt
        used_alias = False

        if scenario == "combined":
            inv_ops = ("typo_invoice", "ocr_confusion", "digit_transposition", "format_variant", "truncated_invoice")
            time_ops = ("date_shift", "month_boundary", "date_swap")
            val_ops = ("tax_variant", "rounding", "amount_gap", "vendor_alias")
            chosen_ops = [rng.choice(inv_ops), rng.choice(time_ops)]
            if rng.random() < 0.75:
                chosen_ops.append(rng.choice(val_ops))
            for op in chosen_ops:
                b_inv, b_date, b_amt, s_vendor, s_inv, s_date, s_amt, op_alias = _apply_single_perturbation(
                    op, vendor, b_inv, b_date, b_amt, s_vendor, s_inv, s_date, s_amt, rng
                )
                used_alias = used_alias or op_alias
            b_rec = [bid, vendor.canonical_name, b_inv, b_date.isoformat(), f"{b_amt:.2f}"]
            primary = min(chosen_ops, key=lambda x: SCENARIO_PRIORITY.index(x) if x in SCENARIO_PRIORITY else 99)
            sub_str = "+".join(chosen_ops)
        elif scenario in ("clean", "credit_note"):
            primary = scenario
            sub_str = scenario
        else:
            b_inv, b_date, b_amt, s_vendor, s_inv, s_date, s_amt, used_alias = _apply_single_perturbation(
                scenario, vendor, b_inv, b_date, b_amt, s_vendor, s_inv, s_date, s_amt, rng
            )
            b_rec = [bid, vendor.canonical_name, b_inv, b_date.isoformat(), f"{b_amt:.2f}"]
            primary = scenario
            sub_str = scenario

        sid = next_supplier_id
        next_supplier_id += 1
        seen_composite_keys.add((_norm(vendor.canonical_name), _norm(b_inv), f"{b_amt:.2f}", b_date.isoformat()))
        seen_composite_keys.add((_norm(s_vendor), _norm(s_inv), f"{s_amt:.2f}", s_date.isoformat()))
        s_rec = [sid, s_vendor, s_inv, s_date.isoformat(), f"{s_amt:.2f}"]

        books_rows.append(b_rec)
        supplier_rows.append(s_rec)
        answer_key_rows.append([bid, sid, "match", scenario])
        extra_rows.append([group_id, bid, sid, vendor.vendor_id, int(used_alias), primary, sub_str, ""])
        matched_supplier_records.append((s_rec, group_id, vendor.vendor_id))
        matched_books_records.append((b_rec, group_id, vendor.vendor_id))

    # Duplicate books records (on books side, no partner)
    if dup_books_target > 0 and matched_books_records:
        dup_sources = rng.sample(matched_books_records, min(dup_books_target, len(matched_books_records)))
        for orig_b, orig_gid, vid in dup_sources:
            bid = next_book_id
            next_book_id += 1
            books_rows.append([bid, orig_b[1], orig_b[2], orig_b[3], orig_b[4]])
            answer_key_rows.append([bid, "", "no_partner", "duplicate_books"])
            extra_rows.append([orig_gid, bid, "", vid, 0, "duplicate_books", "duplicate_books", f"dup_of_book={orig_b[0]}"])

    # Duplicate supplier records (about 2% of books_count)
    dup_sup_target = max(1, int(round(books_count * 0.02))) if books_count >= 50 else 1
    if matched_supplier_records:
        dup_sup_sources = rng.sample(matched_supplier_records, min(dup_sup_target, len(matched_supplier_records)))
        for orig_s, orig_gid, vid in dup_sup_sources:
            sid = next_supplier_id
            next_supplier_id += 1
            supplier_rows.append([sid, orig_s[1], orig_s[2], orig_s[3], orig_s[4]])
            answer_key_rows.append(["", sid, "no_partner", "duplicate_supplier"])
            extra_rows.append([orig_gid, "", sid, vid, 0, "duplicate_supplier", "duplicate_supplier", f"dup_of_supplier={orig_s[0]}"])

    # Supplier-only records (about 3% of books_count)
    sup_only_target = max(1, int(round(books_count * 0.03)))
    for _ in range(sup_only_target):
        vendor = rng.choices(vendors, weights=vendor_weights, k=1)[0]
        s_date = rng.choices(date_pool, weights=date_weights, k=1)[0]
        s_amt = _sample_amount(vendor, rng)
        s_inv = unique_invoice(vendor, s_date, s_amt)
        use_alias = rng.random() < 0.25
        s_vendor = rng.choice(vendor.aliases) if use_alias else vendor.canonical_name
        sid = next_supplier_id
        next_supplier_id += 1
        gid = f"GRP-{next_group_num:06d}"
        next_group_num += 1
        supplier_rows.append([sid, s_vendor, s_inv, s_date.isoformat(), f"{s_amt:.2f}"])
        answer_key_rows.append(["", sid, "no_partner", "supplier_only"])
        extra_rows.append([gid, "", sid, vendor.vendor_id, int(use_alias), "supplier_only", "supplier_only", ""])

    # Safety uniqueness checks
    book_ids = [r[0] for r in books_rows]
    sup_ids = [r[0] for r in supplier_rows]
    if len(book_ids) != len(set(book_ids)):
        raise RuntimeError("duplicate books ID generated")
    if len(sup_ids) != len(set(sup_ids)):
        raise RuntimeError("duplicate supplier ID generated")

    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_specs = [
        ("books.csv", ["id", "vendor", "invoice", "date", "amount"], books_rows),
        ("supplier.csv", ["id", "vendor", "invoice", "date", "amount"], supplier_rows),
        ("answer_key.csv", ["books_id", "supplier_id", "truth", "scenario"], answer_key_rows),
        (
            "answer_key_extra.csv",
            ["group_id", "books_id", "supplier_id", "vendor_id", "true_vendor_alias", "primary_scenario", "sub_scenarios", "notes"],
            extra_rows,
        ),
        (
            "vendors.csv",
            ["vendor_id", "canonical_name", "industry", "size_tier", "activity_weight", "invoice_style", "aliases"],
            [
                [
                    v.vendor_id,
                    v.canonical_name,
                    v.industry,
                    v.size_tier,
                    f"{v.activity_weight:.6f}",
                    v.invoice_style,
                    "|".join(v.aliases),
                ]
                for v in vendors
            ],
        ),
    ]

    file_hashes: dict[str, dict[str, object]] = {}
    for fname, headers, rows in csv_specs:
        fpath = out_dir / fname
        with fpath.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)
        file_hashes[fname] = {"rows": len(rows), "sha256": _sha256_file(fpath)}

    scenario_counts = dict(sorted(Counter(r[3] for r in answer_key_rows).items()))
    manifest = {
        "version": "v3",
        "seed": seed,
        "difficulty": difficulty,
        "books_count": len(books_rows),
        "suppliers_count": len(supplier_rows),
        "answer_key_count": len(answer_key_rows),
        "vendors_count": len(vendors),
        "date_range": {"start": START_DATE.isoformat(), "end": END_DATE.isoformat()},
        "scenario_rates": profile,
        "scenario_counts": scenario_counts,
        "files": file_hashes,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--books-count", type=int, default=60000)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--difficulty", choices=("easy", "realistic", "hard"), default="realistic")
    args = parser.parse_args()

    manifest = generate_dataset(
        books_count=args.books_count,
        seed=args.seed,
        output_dir=args.output_dir,
        difficulty=args.difficulty,
    )
    print(f"Generated v3 dataset ({manifest['difficulty']}, seed={manifest['seed']}):")
    print(f"  Books: {manifest['books_count']}, Suppliers: {manifest['suppliers_count']}, Answer key: {manifest['answer_key_count']}, Vendors: {manifest['vendors_count']}")
    print(f"  Scenarios: {manifest['scenario_counts']}")
    print(f"  Output: {Path(args.output_dir).resolve()}")


if __name__ == "__main__":
    main()
