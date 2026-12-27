"""Extended v3 pair features, block context features, and fuzzy multi-key blocking.

Coexists with ml/features.py without altering V1 FEATURE_NAMES or build_pair_features.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from rapidfuzz import fuzz
from rapidfuzz.distance import DamerauLevenshtein, Levenshtein

try:
    from .features import (
        FEATURE_NAMES as V1_FEATURE_NAMES,
        build_pair_features as build_v1_pair_features,
        normalize_identifier,
    )
except ImportError:
    from features import (
        FEATURE_NAMES as V1_FEATURE_NAMES,
        build_pair_features as build_v1_pair_features,
        normalize_identifier,
    )

FEATURE_SET_VERSION = "v3"
MAX_CANDIDATES_PER_BOOK = 14

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
GST_RATIOS = (Decimal("1.05"), Decimal("1.12"), Decimal("1.18"), Decimal("1.28"))
TAX_TOLERANCE = Decimal("0.006")
OCR_TRANS = str.maketrans({"0": "O", "1": "I", "L": "I", "5": "S", "8": "B", "2": "Z"})

VENDOR_STOPWORDS = frozenset(
    {
        "PVT", "LTD", "PRIVATE", "LIMITED", "LLP", "PARTNERSHIP", "INC", "CORP",
        "CO", "COMPANY", "AND", "THE", "OF", "M", "S", "P",
    }
)

NEW_PAIR_FEATURE_NAMES = (
    "inv_levenshtein_sim",
    "inv_damerau_sim",
    "inv_token_set_ratio",
    "inv_digits_exact",
    "inv_digits_sim",
    "inv_prefix_match",
    "inv_suffix_match",
    "inv_lcs_ratio",
    "inv_ocr_norm_exact",
    "vendor_token_set_ratio",
    "vendor_alias_like",
    "date_signed_gap_days",
    "date_month_end_proximity",
    "date_day_month_swap",
    "tax_variant_indicator",
    "tax_variant_min_dist",
    "credit_note_sign_match",
    "is_negative_amount",
)

CONTEXT_FEATURE_NAMES = (
    "book_amount_zscore",
    "book_amount_robust_z",
    "supplier_amount_zscore",
    "book_vendor_count",
    "supplier_vendor_count",
    "book_amount_rarity",
    "supplier_amount_rarity",
    "book_inv_nearest_gap",
    "cand_book_count",
    "cand_book_affinity_gap",
    "cand_sup_affinity_gap",
)

FEATURE_NAMES_V3 = tuple(V1_FEATURE_NAMES) + NEW_PAIR_FEATURE_NAMES + CONTEXT_FEATURE_NAMES


def _parse_decimal(value: Any, side: str) -> Decimal:
    if isinstance(value, Decimal):
        amt = value
    else:
        txt = "" if value is None else str(value).strip()
        if not txt:
            raise ValueError(f"{side} record requires a non-empty amount")
        try:
            amt = Decimal(txt)
        except InvalidOperation as err:
            raise ValueError(f"{side} amount must be a decimal value") from err
    if not amt.is_finite():
        raise ValueError(f"{side} amount must be finite")
    return amt


def _parse_date(value: Any, side: str) -> date:
    if isinstance(value, date):
        return value
    txt = "" if value is None else str(value).strip()
    if not txt:
        raise ValueError(f"{side} record requires a non-empty date")
    try:
        parsed = date.fromisoformat(txt)
        if parsed.isoformat() != txt:
            raise ValueError("date is not extended ISO")
        return parsed
    except ValueError as err:
        raise ValueError(f"{side} date must use YYYY-MM-DD format") from err


def clean_vendor_tokens(vendor: str) -> str:
    """Normalize vendor text while stripping legal suffixes and punctuation."""
    tokens = re.findall(r"[A-Z0-9]+", vendor.upper().replace("&", " "))
    core = [t for t in tokens if t not in VENDOR_STOPWORDS]
    if not core:
        core = tokens
    return " ".join(core)


def vendor_cluster_key(vendor: str) -> str:
    """Deterministic coarse vendor cluster key used only for block-local stats."""
    tokens = clean_vendor_tokens(vendor).split()
    if not tokens:
        return ""
    if len(tokens) == 1:
        return tokens[0]
    return f"{tokens[0]}_{tokens[1][:3]}"


def _digits_only(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def _trailing_digits_int(value: str) -> int | None:
    m = re.search(r"(\d+)$", value)
    return int(m.group(1)) if m else None


def _ocr_canonical(norm_inv: str) -> str:
    return norm_inv.translate(OCR_TRANS)


def _lcs_length(a: str, b: str) -> int:
    if not a or not b:
        return 0
    if a == b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    if b in a:
        return len(b)
    best = 0
    lb = len(b)
    for i in range(lb):
        if lb - i <= best:
            break
        while i + best < lb and b[i : i + best + 1] in a:
            best += 1
    return best


def _common_prefix_ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    limit = min(len(a), len(b))
    k = 0
    while k < limit and a[k] == b[k]:
        k += 1
    return k / max(len(a), len(b))


def build_pair_features_v3(
    books_record: Mapping[str, Any],
    supplier_record: Mapping[str, Any],
) -> dict[str, int | float | Decimal]:
    """Compute all v1 + new v3 pair features (without block context)."""
    b_inv_raw = str(books_record.get("invoice", "") or "").strip()
    s_inv_raw = str(supplier_record.get("invoice", "") or "").strip()
    b_vend_raw = str(books_record.get("vendor", "") or "").strip()
    s_vend_raw = str(supplier_record.get("vendor", "") or "").strip()
    b_amt = _parse_decimal(books_record.get("amount"), "books")
    s_amt = _parse_decimal(supplier_record.get("amount"), "supplier")
    b_date = _parse_date(books_record.get("date"), "books")
    s_date = _parse_date(supplier_record.get("date"), "supplier")

    # Compute v1 features identically when strings are non-empty, else safe zero defaults.
    if b_inv_raw and s_inv_raw and b_vend_raw and s_vend_raw:
        v1 = build_v1_pair_features(books_record, supplier_record)
    else:
        amt_gap = abs(b_amt - s_amt)
        ref_amt = max(abs(b_amt), abs(s_amt))
        b_inv_n = normalize_identifier(b_inv_raw)
        s_inv_n = normalize_identifier(s_inv_raw)
        b_v_n = normalize_identifier(b_vend_raw)
        s_v_n = normalize_identifier(s_vend_raw)
        v_exact = int(bool(b_v_n) and b_v_n == s_v_n)
        v_one = int(bool(b_v_n and s_v_n) and not v_exact and Levenshtein.distance(b_v_n, s_v_n) == 1)
        v1 = {
            "invoice_similarity": (Decimal(str(fuzz.ratio(b_inv_n, s_inv_n))) / HUNDRED) if (b_inv_n and s_inv_n) else ZERO,
            "invoice_exact": int(bool(b_inv_n) and b_inv_n == s_inv_n),
            "amount_gap_fraction": (amt_gap / ref_amt if ref_amt else ZERO),
            "amount_gap_rupees": amt_gap,
            "date_gap_days": abs((b_date - s_date).days),
            "vendor_exact": v_exact,
            "vendor_one_char_off": v_one,
            "vendor_different": int(not v_exact and not v_one),
            "same_period": int((b_date.year, b_date.month) == (s_date.year, s_date.month)),
        }

    b_inv_n = normalize_identifier(b_inv_raw)
    s_inv_n = normalize_identifier(s_inv_raw)
    if b_inv_n and s_inv_n:
        max_len = max(len(b_inv_n), len(s_inv_n))
        inv_lev_sim = 1.0 - Levenshtein.normalized_distance(b_inv_n, s_inv_n)
        inv_dam_sim = 1.0 - DamerauLevenshtein.normalized_distance(b_inv_n, s_inv_n)
        inv_tok_sim = fuzz.token_set_ratio(b_inv_raw.upper(), s_inv_raw.upper()) / 100.0
        inv_prefix = _common_prefix_ratio(b_inv_n, s_inv_n)
        inv_suffix = int(
            b_inv_n.endswith(s_inv_n)
            or s_inv_n.endswith(b_inv_n)
            or (min(len(b_inv_n), len(s_inv_n)) >= 4 and b_inv_n[-4:] == s_inv_n[-4:])
        )
        inv_lcs = _lcs_length(b_inv_n, s_inv_n) / max_len
        inv_ocr_exact = int(_ocr_canonical(b_inv_n) == _ocr_canonical(s_inv_n))
    else:
        inv_lev_sim = 0.0
        inv_dam_sim = 0.0
        inv_tok_sim = 0.0
        inv_prefix = 0.0
        inv_suffix = 0
        inv_lcs = 0.0
        inv_ocr_exact = 0

    b_dig = _digits_only(b_inv_n)
    s_dig = _digits_only(s_inv_n)
    if b_dig and s_dig:
        inv_dig_exact = int(b_dig == s_dig)
        inv_dig_sim = fuzz.ratio(b_dig, s_dig) / 100.0
    else:
        inv_dig_exact = 0
        inv_dig_sim = 0.0

    b_v_clean = clean_vendor_tokens(b_vend_raw)
    s_v_clean = clean_vendor_tokens(s_vend_raw)
    if b_v_clean and s_v_clean:
        vend_tok_ratio = fuzz.token_set_ratio(b_v_clean, s_v_clean) / 100.0
        vend_partial = fuzz.partial_ratio(b_v_clean, s_v_clean) / 100.0
        first_b = b_v_clean.split()[0]
        first_s = s_v_clean.split()[0]
        first_close = first_b == first_s or (len(first_b) >= 4 and len(first_s) >= 4 and Levenshtein.distance(first_b, first_s) <= 2)
        vend_alias = int(v1["vendor_exact"] == 0 and (vend_tok_ratio >= 0.80 or (first_close and vend_partial >= 0.85)))
    else:
        vend_tok_ratio = 0.0
        vend_alias = 0

    signed_gap = (s_date - b_date).days
    month_end_prox = int(
        (b_date.day >= 26 or s_date.day >= 26 or b_date.day <= 3 or s_date.day <= 3)
        and abs(signed_gap) <= 7
    )
    day_month_swap = int(
        b_date.year == s_date.year
        and b_date.day == s_date.month
        and b_date.month == s_date.day
        and b_date.day != b_date.month
    )

    same_sign = int((b_amt >= ZERO) == (s_amt >= ZERO))
    is_neg = int(b_amt < ZERO or s_amt < ZERO)
    abs_b = abs(b_amt)
    abs_s = abs(s_amt)
    if abs_b == abs_s and same_sign:
        tax_ind = 0
        tax_dist = Decimal("0.05")
    elif abs_b > ZERO and abs_s > ZERO and same_sign:
        hi = max(abs_b, abs_s)
        lo = min(abs_b, abs_s)
        ratio = hi / lo
        min_dist = min(abs(ratio - g) for g in GST_RATIOS)
        tax_ind = int(min_dist <= TAX_TOLERANCE)
        tax_dist = min(ONE, min_dist)
    else:
        tax_ind = 0
        tax_dist = ONE

    out: dict[str, int | float | Decimal] = dict(v1)
    out.update(
        {
            "inv_levenshtein_sim": round(inv_lev_sim, 6),
            "inv_damerau_sim": round(inv_dam_sim, 6),
            "inv_token_set_ratio": round(inv_tok_sim, 6),
            "inv_digits_exact": inv_dig_exact,
            "inv_digits_sim": round(inv_dig_sim, 6),
            "inv_prefix_match": round(inv_prefix, 6),
            "inv_suffix_match": inv_suffix,
            "inv_lcs_ratio": round(inv_lcs, 6),
            "inv_ocr_norm_exact": inv_ocr_exact,
            "vendor_token_set_ratio": round(vend_tok_ratio, 6),
            "vendor_alias_like": vend_alias,
            "date_signed_gap_days": signed_gap,
            "date_month_end_proximity": month_end_prox,
            "date_day_month_swap": day_month_swap,
            "tax_variant_indicator": tax_ind,
            "tax_variant_min_dist": tax_dist,
            "credit_note_sign_match": same_sign,
            "is_negative_amount": is_neg,
        }
    )
    return out


def compute_heuristic_affinity(pair_feats: Mapping[str, int | float | Decimal]) -> float:
    """Deterministic, non-learned pair affinity for candidate ranking and competition features."""
    inv_score = max(
        float(pair_feats["inv_damerau_sim"]),
        float(pair_feats["inv_ocr_norm_exact"]) * 0.96,
        float(pair_feats["inv_digits_exact"]) * 0.92,
    )
    vend_score = 1.0 if pair_feats["vendor_exact"] else float(pair_feats["vendor_token_set_ratio"]) * 0.92
    amt_frac = float(pair_feats["amount_gap_fraction"])
    if pair_feats["tax_variant_indicator"]:
        amt_score = 0.72
    else:
        amt_score = math.exp(-amt_frac * 12.0)
    date_score = math.exp(-abs(float(pair_feats["date_gap_days"])) / 16.0)
    sign_penalty = 0.0 if pair_feats["credit_note_sign_match"] else -0.50
    return 0.44 * inv_score + 0.24 * vend_score + 0.22 * amt_score + 0.10 * date_score + sign_penalty


def _prep_records(records: Sequence[Mapping[str, Any]], side: str) -> list[dict[str, Any]]:
    prepped = []
    for idx, rec in enumerate(records):
        inv_raw = str(rec.get("invoice", "") or "").strip()
        inv_norm = normalize_identifier(inv_raw)
        vend_raw = str(rec.get("vendor", "") or "").strip()
        vend_norm = normalize_identifier(vend_raw)
        vend_clean = clean_vendor_tokens(vend_raw)
        amt = _parse_decimal(rec.get("amount"), side)
        dt = _parse_date(rec.get("date"), side)
        dig = _digits_only(inv_norm)
        prepped.append(
            {
                "idx": idx,
                "id": str(rec["id"]),
                "raw": rec,
                "inv_raw_upper": inv_raw.upper(),
                "inv_norm": inv_norm,
                "inv_ocr": _ocr_canonical(inv_norm),
                "inv_digits": dig,
                "inv_tail4": dig[-4:] if len(dig) >= 4 else dig,
                "inv_trail_num": _trailing_digits_int(inv_norm),
                "vend_norm": vend_norm,
                "vend_clean": vend_clean,
                "vend_tokens": vend_clean.split(),
                "vend_cluster": vendor_cluster_key(vend_raw),
                "amt": amt,
                "amt_f": float(amt),
                "abs_amt_f": abs(float(amt)),
                "amt_bucket": int(round(float(amt) / 25.0)),
                "date": dt,
                "ord": dt.toordinal(),
                "ym": dt.year * 12 + dt.month,
            }
        )
    return prepped


def generate_candidates_v3(
    books: Sequence[Mapping[str, Any]],
    suppliers: Sequence[Mapping[str, Any]],
    max_per_book: int = MAX_CANDIDATES_PER_BOOK,
    _prepped: tuple[list[dict[str, Any]], list[dict[str, Any]]] | None = None,
) -> list[tuple[int, int]]:
    """Generate candidate (book_idx, supplier_idx) pairs without requiring exact vendor equality."""
    if _prepped is not None:
        b_prep, s_prep = _prepped
    else:
        b_prep = _prep_records(books, "books")
        s_prep = _prep_records(suppliers, "supplier")
    if not b_prep or not s_prep:
        return []

    # Fast exact-vendor and fuzzy-vendor mapping over unique vendor strings
    s_by_vnorm: dict[str, list[int]] = defaultdict(list)
    unique_s_vendors: dict[str, tuple[str, list[str]]] = {}
    s_by_token: dict[str, set[str]] = defaultdict(set)
    s_by_3gram: dict[str, set[str]] = defaultdict(set)

    for si, s in enumerate(s_prep):
        vn = s["vend_norm"]
        s_by_vnorm[vn].append(si)
        if vn not in unique_s_vendors:
            vc = s["vend_clean"]
            toks = s["vend_tokens"]
            unique_s_vendors[vn] = (vc, toks)
            for tok in toks:
                s_by_token[tok].add(vn)
            if toks and len(toks[0]) >= 3:
                t0 = toks[0]
                for k in range(len(t0) - 2):
                    s_by_3gram[t0[k : k + 3]].add(vn)

    vendor_match_cache: dict[str, list[str]] = {}
    for b in b_prep:
        vn = b["vend_norm"]
        if vn in vendor_match_cache:
            continue
        matched_vnorms: set[str] = set()
        if vn in unique_s_vendors:
            matched_vnorms.add(vn)
        vc = b["vend_clean"]
        toks = b["vend_tokens"]
        cand_vns: set[str] = set()
        for tok in toks:
            cand_vns.update(s_by_token.get(tok, ()))
        if toks and len(toks[0]) >= 3:
            t0 = toks[0]
            for k in range(len(t0) - 2):
                cand_vns.update(s_by_3gram.get(t0[k : k + 3], ()))
        b_nums = tuple(t for t in toks if t.isdigit())
        scored_vns: list[tuple[float, str]] = []
        for svn in cand_vns:
            if svn in matched_vnorms:
                continue
            svc, stoks = unique_s_vendors[svn]
            if not vc or not svc:
                continue
            if b_nums:
                s_nums = tuple(t for t in stoks if t.isdigit())
                if s_nums and s_nums != b_nums:
                    continue
            tok_set = fuzz.token_set_ratio(vc, svc)
            if tok_set >= 72.0 or Levenshtein.distance(vn, svn) <= 2:
                scored_vns.append((tok_set + fuzz.token_sort_ratio(vc, svc), svn))
            elif toks and stoks and len(toks[0]) >= 4 and len(stoks[0]) >= 4:
                if Levenshtein.distance(toks[0], stoks[0]) <= 2 and fuzz.partial_ratio(vc, svc) >= 75.0:
                    scored_vns.append((tok_set + fuzz.partial_ratio(vc, svc), svn))
        if scored_vns:
            scored_vns.sort(reverse=True)
            for _, svn in scored_vns[:6]:
                matched_vnorms.add(svn)
        vendor_match_cache[vn] = sorted(matched_vnorms)

    # Secondary indices inside supplier side
    s_by_tail4: dict[str, list[int]] = defaultdict(list)
    s_by_amt_date: dict[tuple[int, int], list[int]] = defaultdict(list)
    s_by_vnorm_inv: dict[tuple[str, str], list[int]] = defaultdict(list)
    s_by_vnorm_invhead4: dict[tuple[str, str], list[int]] = defaultdict(list)
    s_by_vnorm_tail4: dict[tuple[str, str], list[int]] = defaultdict(list)
    s_by_vnorm_ocr_tail4: dict[tuple[str, str], list[int]] = defaultdict(list)
    s_by_vnorm_head4: dict[tuple[str, str], list[int]] = defaultdict(list)
    s_by_vnorm_swap: dict[tuple[str, int, int, int], list[int]] = defaultdict(list)
    s_by_vnorm_week: dict[tuple[str, int], list[int]] = defaultdict(list)

    for si, s in enumerate(s_prep):
        vn = s["vend_norm"]
        invn = s["inv_norm"]
        dig = s["inv_digits"]
        ocr = s["inv_ocr"]
        if invn:
            s_by_vnorm_inv[(vn, invn)].append(si)
            if len(invn) >= 4:
                s_by_vnorm_invhead4[(vn, invn[:4])].append(si)
        if len(s["inv_tail4"]) >= 4:
            s_by_tail4[s["inv_tail4"]].append(si)
        if s["inv_tail4"]:
            s_by_vnorm_tail4[(vn, s["inv_tail4"])].append(si)
        if len(ocr) >= 4:
            s_by_vnorm_ocr_tail4[(vn, ocr[-4:])].append(si)
        if len(dig) >= 4:
            s_by_vnorm_head4[(vn, dig[:4])].append(si)
        date_bucket = s["ord"] // 7
        s_by_vnorm_week[(vn, date_bucket)].append(si)
        amt_exact_key = int(round(s["amt_f"] * 100))
        s_by_amt_date[(amt_exact_key, date_bucket)].append(si)
        sd = s["date"]
        if sd.day <= 12 and sd.month != sd.day:
            s_by_vnorm_swap[(vn, sd.year, sd.day, sd.month)].append(si)

    # Pre-sort supplier amounts per vendor (when vendor has >20 rows)
    s_amt_index: dict[str, tuple[list[float], list[int]]] = {}
    for vn, sis in s_by_vnorm.items():
        if len(sis) > 20:
            paired = sorted((s_prep[si]["amt_f"], si) for si in sis)
            s_amt_index[vn] = ([a for a, _ in paired], [si for _, si in paired])

    s_ords = [s["ord"] for s in s_prep]
    s_amts = [s["amt_f"] for s in s_prep]
    s_inv_norms = [s["inv_norm"] for s in s_prep]

    gst_mults = (1.05, 1.12, 1.18, 1.28, 1.0 / 1.05, 1.0 / 1.12, 1.0 / 1.18, 1.0 / 1.28)
    pairs: list[tuple[int, int]] = []
    for bi, b in enumerate(b_prep):
        cand_sis: set[int] = set()
        matched_vns = vendor_match_cache[b["vend_norm"]]
        b_amt = b["amt_f"]
        b_abs = b["abs_amt_f"]
        b_ord = b["ord"]
        b_week = b_ord // 7
        bd = b["date"]
        b_inv_n = b["inv_norm"]
        b_tail4 = b["inv_tail4"]
        b_ocr_tail4 = b["inv_ocr"][-4:] if len(b["inv_ocr"]) >= 4 else ""
        b_dig_head4 = b["inv_digits"][:4] if len(b["inv_digits"]) >= 4 else ""
        b_invhead4 = b_inv_n[:4] if len(b_inv_n) >= 4 else ""

        # 1) Exact + fuzzy vendor pools using O(log N) selective indices for large vendors
        for svn in matched_vns:
            v_sis = s_by_vnorm[svn]
            if bd.day <= 12 and bd.month != bd.day:
                cand_sis.update(s_by_vnorm_swap.get((svn, bd.year, bd.month, bd.day), ()))

            if len(v_sis) <= 20:
                cand_sis.update(v_sis)
                continue

            if b_inv_n:
                cand_sis.update(s_by_vnorm_inv.get((svn, b_inv_n), ()))
                if b_invhead4:
                    hits_ih = s_by_vnorm_invhead4.get((svn, b_invhead4))
                    if hits_ih:
                        if len(hits_ih) <= 8:
                            cand_sis.update(hits_ih)
                        else:
                            cand_sis.update(sorted(hits_ih, key=lambda si: abs(b_ord - s_ords[si]))[:8])
            if b_tail4:
                hits_t4 = s_by_vnorm_tail4.get((svn, b_tail4))
                if hits_t4:
                    if len(hits_t4) <= 8:
                        cand_sis.update(hits_t4)
                    else:
                        cand_sis.update(sorted(hits_t4, key=lambda si: abs(b_ord - s_ords[si]))[:8])
            if b_ocr_tail4:
                hits_ot = s_by_vnorm_ocr_tail4.get((svn, b_ocr_tail4))
                if hits_ot:
                    if len(hits_ot) <= 8:
                        cand_sis.update(hits_ot)
                    else:
                        cand_sis.update(sorted(hits_ot, key=lambda si: abs(b_ord - s_ords[si]))[:8])
            if b_dig_head4:
                hits_dh = s_by_vnorm_head4.get((svn, b_dig_head4))
                if hits_dh:
                    if len(hits_dh) <= 8:
                        cand_sis.update(hits_dh)
                    else:
                        cand_sis.update(sorted(hits_dh, key=lambda si: abs(b_ord - s_ords[si]))[:8])

            # Fast O(log N) amount-index lookup for exact/rounding/tax variants across +-90d
            amts_sorted, sis_sorted = s_amt_index[svn]
            lo_near = bisect_left(amts_sorted, b_amt - 30.0)
            hi_near = bisect_right(amts_sorted, b_amt + 30.0)
            span = hi_near - lo_near
            if 0 < span <= 10:
                for si in sis_sorted[lo_near:hi_near]:
                    if abs(b_ord - s_ords[si]) <= 90:
                        cand_sis.add(si)
            elif span > 10:
                near_amt_hits = [
                    (abs(b_amt - s_amts[si]) + abs(b_ord - s_ords[si]) * 0.4, si)
                    for si in sis_sorted[lo_near:hi_near]
                    if abs(b_ord - s_ords[si]) <= 90
                ]
                near_amt_hits.sort()
                for _, si in near_amt_hits[:10]:
                    cand_sis.add(si)

            if b_abs > 1e-6:
                gst_hits: list[tuple[int, int]] = []
                sign_mult = 1.0 if b_amt >= 0 else -1.0
                for g in gst_mults:
                    target = b_abs * g * sign_mult
                    tol = max(0.05, b_abs * g * 0.0065)
                    lo_g = bisect_left(amts_sorted, target - tol)
                    hi_g = bisect_right(amts_sorted, target + tol)
                    for si in sis_sorted[lo_g:hi_g]:
                        dg = abs(b_ord - s_ords[si])
                        if dg <= 45:
                            gst_hits.append((dg, si))
                if gst_hits:
                    if len(gst_hits) <= 6:
                        cand_sis.update(si for _, si in gst_hits)
                    else:
                        gst_hits.sort()
                        for _, si in gst_hits[:6]:
                            cand_sis.add(si)

            # Nearby week scan strictly for split / many-to-one payments
            split_hits: list[tuple[float, int]] = []
            for wb in (b_week - 1, b_week, b_week + 1, b_week + 2):
                w_sis = s_by_vnorm_week.get((svn, wb))
                if not w_sis:
                    continue
                for si in w_sis:
                    s_a = s_amts[si]
                    if (b_amt >= 0) != (s_a >= 0):
                        continue
                    date_diff = abs(b_ord - s_ords[si])
                    if date_diff <= 14:
                        amt_diff = abs(b_amt - s_a)
                        max_a = max(b_abs, abs(s_a), 1.0)
                        if amt_diff / max_a <= 0.85:
                            split_hits.append((date_diff + amt_diff / max_a * 10.0, si))
            if split_hits:
                if len(split_hits) <= 8:
                    cand_sis.update(si for _, si in split_hits)
                else:
                    split_hits.sort()
                    for _, si in split_hits[:8]:
                        cand_sis.add(si)

        # 2) Cheap cross-vendor keys (catches severe vendor alias / cross-vendor lookalikes)
        if len(b["inv_tail4"]) >= 4:
            t4_list = s_by_tail4.get(b["inv_tail4"], ())
            if len(t4_list) <= 25:
                for si in t4_list:
                    s = s_prep[si]
                    max_a = max(b_abs, s["abs_amt_f"], 1.0)
                    if abs(b_amt - s["amt_f"]) / max_a <= 0.35 and abs(b_ord - s["ord"]) <= 60:
                        cand_sis.add(si)

        amt_exact_key = int(round(b_amt * 100))
        ad_list = s_by_amt_date.get((amt_exact_key, b_week), ())
        if len(ad_list) <= 10:
            for si in ad_list:
                if abs(b_ord - s_prep[si]["ord"]) <= 14:
                    cand_sis.add(si)

        # Cap candidates per book using fast arithmetic pre-ranker
        if len(cand_sis) > max_per_book:
            scored = []
            for si in cand_sis:
                s = s_prep[si]
                if b["inv_norm"] == s["inv_norm"] and b["inv_norm"]:
                    inv_s = 1.0
                elif b["inv_ocr"] and b["inv_ocr"] == s["inv_ocr"]:
                    inv_s = 0.96
                elif b["inv_digits"] and b["inv_digits"] == s["inv_digits"]:
                    inv_s = 0.92
                elif b["inv_tail4"] and b["inv_tail4"] == s["inv_tail4"]:
                    inv_s = 0.78
                else:
                    inv_s = fuzz.ratio(b["inv_norm"], s["inv_norm"]) / 100.0 if (b["inv_norm"] and s["inv_norm"]) else 0.0
                v_s = 1.0 if b["vend_norm"] == s["vend_norm"] else 0.85
                max_a = max(b_abs, s["abs_amt_f"], 1.0)
                amt_frac = abs(b_amt - s["amt_f"]) / max_a
                amt_s = 1.0 / (1.0 + amt_frac * 12.0)
                date_s = 1.0 / (1.0 + abs(b_ord - s["ord"]) / 16.0)
                sign_pen = 0.0 if ((b_amt >= 0) == (s["amt_f"] >= 0)) else -0.5
                h = 0.44 * inv_s + 0.24 * v_s + 0.22 * amt_s + 0.10 * date_s + sign_pen
                scored.append((h, si))
            scored.sort(reverse=True)
            chosen = [si for _, si in scored[:max_per_book]]
        else:
            chosen = sorted(cand_sis)

        for si in chosen:
            pairs.append((bi, si))

    return pairs


def _vendor_stats(prepped: list[dict[str, Any]]) -> tuple[dict[str, tuple[float, float, float, float, int]], Counter[str]]:
    by_cluster: dict[str, list[dict[str, Any]]] = defaultdict(list)
    amt_counts: Counter[str] = Counter()
    for rec in prepped:
        by_cluster[rec["vend_cluster"]].append(rec)
        amt_counts[f"{rec['amt']:.2f}"] += 1

    stats: dict[str, tuple[float, float, float, float, int]] = {}
    for cluster, recs in by_cluster.items():
        amts = sorted(r["amt_f"] for r in recs)
        n = len(amts)
        mean = sum(amts) / n
        var = sum((x - mean) ** 2 for x in amts) / n if n > 1 else 0.0
        std = math.sqrt(var)
        median = amts[n // 2] if n % 2 == 1 else 0.5 * (amts[n // 2 - 1] + amts[n // 2])
        devs = sorted(abs(x - median) for x in amts)
        mad = devs[n // 2] if n % 2 == 1 else 0.5 * (devs[n // 2 - 1] + devs[n // 2])
        stats[cluster] = (mean, std, median, mad, n)
    return stats, amt_counts


def _nearest_invoice_gaps(prepped: list[dict[str, Any]]) -> list[float]:
    by_cluster: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for rec in prepped:
        if rec["inv_trail_num"] is not None:
            by_cluster[rec["vend_cluster"]].append((rec["inv_trail_num"], rec["idx"]))
    gaps = [-1.0] * len(prepped)
    for items in by_cluster.values():
        if len(items) < 2:
            continue
        items.sort()
        for pos, (num, idx) in enumerate(items):
            best = None
            if pos > 0:
                best = abs(num - items[pos - 1][0])
            if pos + 1 < len(items):
                right_gap = abs(items[pos + 1][0] - num)
                best = right_gap if best is None else min(best, right_gap)
            if best is not None:
                gaps[idx] = math.log1p(best)
    return gaps


def _build_pair_from_prepped(b: dict[str, Any], s: dict[str, Any]) -> dict[str, int | float | Decimal]:
    """Fast exact equivalent of build_pair_features_v3 using pre-parsed block records."""
    b_inv_n = b["inv_norm"]
    s_inv_n = s["inv_norm"]
    if b_inv_n and s_inv_n:
        if b_inv_n == s_inv_n:
            inv_sim = ONE
            inv_exact = 1
            inv_lev_sim = 1.0
            inv_dam_sim = 1.0
            inv_prefix = 1.0
            inv_suffix = 1
            inv_lcs = 1.0
            inv_ocr_exact = 1
        else:
            inv_sim = Decimal(str(fuzz.ratio(b_inv_n, s_inv_n))) / HUNDRED
            inv_exact = 0
            max_len = max(len(b_inv_n), len(s_inv_n))
            inv_lev_sim = 1.0 - Levenshtein.normalized_distance(b_inv_n, s_inv_n)
            inv_dam_sim = 1.0 - DamerauLevenshtein.normalized_distance(b_inv_n, s_inv_n)
            inv_prefix = _common_prefix_ratio(b_inv_n, s_inv_n)
            inv_suffix = int(
                b_inv_n.endswith(s_inv_n)
                or s_inv_n.endswith(b_inv_n)
                or (min(len(b_inv_n), len(s_inv_n)) >= 4 and b_inv_n[-4:] == s_inv_n[-4:])
            )
            inv_lcs = _lcs_length(b_inv_n, s_inv_n) / max_len
            inv_ocr_exact = int(b["inv_ocr"] == s["inv_ocr"])
        inv_tok_sim = 1.0 if b["inv_raw_upper"] == s["inv_raw_upper"] else fuzz.token_set_ratio(b["inv_raw_upper"], s["inv_raw_upper"]) / 100.0
    else:
        inv_sim = ZERO
        inv_exact = 0
        inv_lev_sim = 0.0
        inv_dam_sim = 0.0
        inv_tok_sim = 0.0
        inv_prefix = 0.0
        inv_suffix = 0
        inv_lcs = 0.0
        inv_ocr_exact = 0

    b_dig = b["inv_digits"]
    s_dig = s["inv_digits"]
    if b_dig and s_dig:
        if b_dig == s_dig:
            inv_dig_exact = 1
            inv_dig_sim = 1.0
        else:
            inv_dig_exact = 0
            inv_dig_sim = fuzz.ratio(b_dig, s_dig) / 100.0
    else:
        inv_dig_exact = 0
        inv_dig_sim = 0.0

    b_amt = b["amt"]
    s_amt = s["amt"]
    amt_gap = abs(b_amt - s_amt)
    ref_amt = max(abs(b_amt), abs(s_amt))
    amt_frac = amt_gap / ref_amt if ref_amt else ZERO

    b_date = b["date"]
    s_date = s["date"]
    signed_gap = s["ord"] - b["ord"]
    date_gap = abs(signed_gap)
    same_period = int(b["ym"] == s["ym"])
    month_end_prox = int(
        (b_date.day >= 26 or s_date.day >= 26 or b_date.day <= 3 or s_date.day <= 3)
        and date_gap <= 7
    )
    day_month_swap = int(
        b_date.year == s_date.year
        and b_date.day == s_date.month
        and b_date.month == s_date.day
        and b_date.day != b_date.month
    )

    b_vn = b["vend_norm"]
    s_vn = s["vend_norm"]
    if b_vn and b_vn == s_vn:
        v_exact, v_one, v_diff = 1, 0, 0
    elif b_vn and s_vn and Levenshtein.distance(b_vn, s_vn) == 1:
        v_exact, v_one, v_diff = 0, 1, 0
    else:
        v_exact, v_one, v_diff = 0, 0, 1

    b_vc = b["vend_clean"]
    s_vc = s["vend_clean"]
    if b_vc and s_vc:
        if b_vc == s_vc:
            vend_tok_ratio = 1.0
            vend_alias = int(v_exact == 0)
        else:
            vend_tok_ratio = fuzz.token_set_ratio(b_vc, s_vc) / 100.0
            if v_exact:
                vend_alias = 0
            elif vend_tok_ratio >= 0.80:
                vend_alias = 1
            else:
                first_b = b["vend_tokens"][0]
                first_s = s["vend_tokens"][0]
                first_close = first_b == first_s or (len(first_b) >= 4 and len(first_s) >= 4 and Levenshtein.distance(first_b, first_s) <= 2)
                vend_alias = int(first_close and (fuzz.partial_ratio(b_vc, s_vc) / 100.0) >= 0.85)
    else:
        vend_tok_ratio = 0.0
        vend_alias = 0

    same_sign = int((b_amt >= ZERO) == (s_amt >= ZERO))
    is_neg = int(b_amt < ZERO or s_amt < ZERO)
    abs_b = abs(b_amt)
    abs_s = abs(s_amt)
    if abs_b == abs_s and same_sign:
        tax_ind = 0
        tax_dist = Decimal("0.05")
    elif abs_b > ZERO and abs_s > ZERO and same_sign:
        hi = max(abs_b, abs_s)
        lo = min(abs_b, abs_s)
        ratio = hi / lo
        min_dist = min(abs(ratio - g) for g in GST_RATIOS)
        tax_ind = int(min_dist <= TAX_TOLERANCE)
        tax_dist = min(ONE, min_dist)
    else:
        tax_ind = 0
        tax_dist = ONE

    return {
        "invoice_similarity": inv_sim,
        "invoice_exact": inv_exact,
        "amount_gap_fraction": amt_frac,
        "amount_gap_rupees": amt_gap,
        "date_gap_days": date_gap,
        "vendor_exact": v_exact,
        "vendor_one_char_off": v_one,
        "vendor_different": v_diff,
        "same_period": same_period,
        "inv_levenshtein_sim": round(inv_lev_sim, 6),
        "inv_damerau_sim": round(inv_dam_sim, 6),
        "inv_token_set_ratio": round(inv_tok_sim, 6),
        "inv_digits_exact": inv_dig_exact,
        "inv_digits_sim": round(inv_dig_sim, 6),
        "inv_prefix_match": round(inv_prefix, 6),
        "inv_suffix_match": inv_suffix,
        "inv_lcs_ratio": round(inv_lcs, 6),
        "inv_ocr_norm_exact": inv_ocr_exact,
        "vendor_token_set_ratio": round(vend_tok_ratio, 6),
        "vendor_alias_like": vend_alias,
        "date_signed_gap_days": signed_gap,
        "date_month_end_proximity": month_end_prox,
        "date_day_month_swap": day_month_swap,
        "tax_variant_indicator": tax_ind,
        "tax_variant_min_dist": tax_dist,
        "credit_note_sign_match": same_sign,
        "is_negative_amount": is_neg,
    }


def _build_pair_features_fast_row(
    b: dict[str, Any],
    s: dict[str, Any],
    vendor_cache: dict[tuple[str, str, str, str], tuple[int, int, int, float, int]],
) -> tuple[list[float], float]:
    """Compute the 27 pair features directly as floats + heuristic affinity without Decimal/dict allocation."""
    b_inv_n = b["inv_norm"]
    s_inv_n = s["inv_norm"]
    if b_inv_n and s_inv_n:
        if b_inv_n == s_inv_n:
            inv_sim = 1.0
            inv_exact = 1.0
            inv_lev_sim = 1.0
            inv_dam_sim = 1.0
            inv_prefix = 1.0
            inv_suffix = 1.0
            inv_lcs = 1.0
            inv_ocr_exact = 1.0
        else:
            inv_sim = fuzz.ratio(b_inv_n, s_inv_n) / 100.0
            inv_exact = 0.0
            max_len = max(len(b_inv_n), len(s_inv_n))
            inv_lev_sim = 1.0 - Levenshtein.normalized_distance(b_inv_n, s_inv_n)
            inv_dam_sim = 1.0 - DamerauLevenshtein.normalized_distance(b_inv_n, s_inv_n)
            inv_prefix = _common_prefix_ratio(b_inv_n, s_inv_n)
            inv_suffix = 1.0 if (
                b_inv_n.endswith(s_inv_n)
                or s_inv_n.endswith(b_inv_n)
                or (min(len(b_inv_n), len(s_inv_n)) >= 4 and b_inv_n[-4:] == s_inv_n[-4:])
            ) else 0.0
            inv_lcs = _lcs_length(b_inv_n, s_inv_n) / max_len
            inv_ocr_exact = 1.0 if b["inv_ocr"] == s["inv_ocr"] else 0.0
        inv_tok_sim = 1.0 if b["inv_raw_upper"] == s["inv_raw_upper"] else fuzz.token_set_ratio(b["inv_raw_upper"], s["inv_raw_upper"]) / 100.0
    else:
        inv_sim = 0.0
        inv_exact = 0.0
        inv_lev_sim = 0.0
        inv_dam_sim = 0.0
        inv_tok_sim = 0.0
        inv_prefix = 0.0
        inv_suffix = 0.0
        inv_lcs = 0.0
        inv_ocr_exact = 0.0

    b_dig = b["inv_digits"]
    s_dig = s["inv_digits"]
    if b_dig and s_dig:
        if b_dig == s_dig:
            inv_dig_exact = 1.0
            inv_dig_sim = 1.0
        else:
            inv_dig_exact = 0.0
            inv_dig_sim = fuzz.ratio(b_dig, s_dig) / 100.0
    else:
        inv_dig_exact = 0.0
        inv_dig_sim = 0.0

    b_amt_f = b["amt_f"]
    s_amt_f = s["amt_f"]
    amt_gap_f = b_amt_f - s_amt_f
    if amt_gap_f < 0.0:
        amt_gap_f = -amt_gap_f
    abs_b_f = b["abs_amt_f"]
    abs_s_f = s["abs_amt_f"]
    ref_amt_f = abs_b_f if abs_b_f >= abs_s_f else abs_s_f
    amt_frac_f = (amt_gap_f / ref_amt_f) if ref_amt_f > 0.0 else 0.0

    b_date = b["date"]
    s_date = s["date"]
    signed_gap = s["ord"] - b["ord"]
    date_gap = -signed_gap if signed_gap < 0 else signed_gap
    same_period = 1.0 if b["ym"] == s["ym"] else 0.0
    month_end_prox = 1.0 if (
        (b_date.day >= 26 or s_date.day >= 26 or b_date.day <= 3 or s_date.day <= 3)
        and date_gap <= 7
    ) else 0.0
    day_month_swap = 1.0 if (
        b_date.year == s_date.year
        and b_date.day == s_date.month
        and b_date.month == s_date.day
        and b_date.day != b_date.month
    ) else 0.0

    b_vn = b["vend_norm"]
    s_vn = s["vend_norm"]
    b_vc = b["vend_clean"]
    s_vc = s["vend_clean"]
    vkey = (b_vn, s_vn, b_vc, s_vc)
    cached_v = vendor_cache.get(vkey)
    if cached_v is None:
        if b_vn and b_vn == s_vn:
            v_exact, v_one, v_diff = 1, 0, 0
        elif b_vn and s_vn and Levenshtein.distance(b_vn, s_vn) == 1:
            v_exact, v_one, v_diff = 0, 1, 0
        else:
            v_exact, v_one, v_diff = 0, 0, 1
        if b_vc and s_vc:
            if b_vc == s_vc:
                vend_tok_ratio = 1.0
                vend_alias = int(v_exact == 0)
            else:
                vend_tok_ratio = fuzz.token_set_ratio(b_vc, s_vc) / 100.0
                if v_exact:
                    vend_alias = 0
                elif vend_tok_ratio >= 0.80:
                    vend_alias = 1
                else:
                    first_b = b["vend_tokens"][0]
                    first_s = s["vend_tokens"][0]
                    first_close = first_b == first_s or (len(first_b) >= 4 and len(first_s) >= 4 and Levenshtein.distance(first_b, first_s) <= 2)
                    vend_alias = int(first_close and (fuzz.partial_ratio(b_vc, s_vc) / 100.0) >= 0.85)
        else:
            vend_tok_ratio = 0.0
            vend_alias = 0
        cached_v = (v_exact, v_one, v_diff, vend_tok_ratio, vend_alias)
        vendor_cache[vkey] = cached_v
    v_exact, v_one, v_diff, vend_tok_ratio, vend_alias = cached_v

    same_sign = 1.0 if ((b_amt_f >= 0.0) == (s_amt_f >= 0.0)) else 0.0
    is_neg = 1.0 if (b_amt_f < 0.0 or s_amt_f < 0.0) else 0.0
    if abs_b_f == abs_s_f and same_sign:
        tax_ind = 0.0
        tax_dist_f = 0.05
    elif abs_b_f > 0.0 and abs_s_f > 0.0 and same_sign:
        hi = abs_b_f if abs_b_f >= abs_s_f else abs_s_f
        lo = abs_s_f if abs_b_f >= abs_s_f else abs_b_f
        ratio = hi / lo
        d1 = ratio - 1.05
        if d1 < 0.0: d1 = -d1
        d2 = ratio - 1.12
        if d2 < 0.0: d2 = -d2
        d3 = ratio - 1.18
        if d3 < 0.0: d3 = -d3
        d4 = ratio - 1.28
        if d4 < 0.0: d4 = -d4
        min_d = d1 if d1 < d2 else d2
        if d3 < min_d: min_d = d3
        if d4 < min_d: min_d = d4
        if (min_d - 0.006 if min_d >= 0.006 else 0.006 - min_d) < 1e-6:
            abs_b_d = abs(b["amt"])
            abs_s_d = abs(s["amt"])
            hi_d = abs_b_d if abs_b_d >= abs_s_d else abs_s_d
            lo_d = abs_s_d if abs_b_d >= abs_s_d else abs_b_d
            ratio_d = hi_d / lo_d
            min_dist_d = min(abs(ratio_d - g) for g in GST_RATIOS)
            tax_ind = 1.0 if min_dist_d <= TAX_TOLERANCE else 0.0
            tax_dist_f = float(min(ONE, min_dist_d))
        else:
            tax_ind = 1.0 if min_d <= 0.006 else 0.0
            tax_dist_f = 1.0 if min_d > 1.0 else min_d
    else:
        tax_ind = 0.0
        tax_dist_f = 1.0

    inv_score = max(inv_dam_sim, inv_ocr_exact * 0.96, inv_dig_exact * 0.92)
    vend_score = 1.0 if v_exact else vend_tok_ratio * 0.92
    amt_score = 0.72 if tax_ind else math.exp(-amt_frac_f * 12.0)
    date_score = math.exp(-date_gap / 16.0)
    sign_penalty = 0.0 if same_sign else -0.50
    aff = 0.44 * inv_score + 0.24 * vend_score + 0.22 * amt_score + 0.10 * date_score + sign_penalty

    row = [
        inv_sim,
        inv_exact,
        amt_frac_f,
        amt_gap_f,
        float(date_gap),
        float(v_exact),
        float(v_one),
        float(v_diff),
        same_period,
        inv_lev_sim,
        inv_dam_sim,
        inv_tok_sim,
        inv_dig_exact,
        inv_dig_sim,
        inv_prefix,
        inv_suffix,
        inv_lcs,
        inv_ocr_exact,
        vend_tok_ratio,
        float(vend_alias),
        float(signed_gap),
        month_end_prox,
        day_month_swap,
        tax_ind,
        tax_dist_f,
        same_sign,
        is_neg,
    ]
    return row, aff


def build_block_features_v3(
    books: Sequence[Mapping[str, Any]],
    suppliers: Sequence[Mapping[str, Any]],
    candidate_pairs: Sequence[tuple[int, int]] | None = None,
    return_pair_dicts: bool = True,
) -> tuple[list[tuple[int, int]], list[list[float]], list[dict[str, Any]]]:
    """Compute v3 feature matrix (floats) and exact feature dicts for all candidate pairs in a block.

    Never reads answer keys or external lookup tables; context features use only the supplied block.
    """
    b_prep = _prep_records(books, "books")
    s_prep = _prep_records(suppliers, "supplier")
    if candidate_pairs is None:
        candidate_pairs = generate_candidates_v3(books, suppliers, _prepped=(b_prep, s_prep))
    else:
        candidate_pairs = list(candidate_pairs)

    if not candidate_pairs:
        return [], [], []

    b_stats, b_amt_counts = _vendor_stats(b_prep)
    s_stats, s_amt_counts = _vendor_stats(s_prep)
    b_inv_gaps = _nearest_invoice_gaps(b_prep)

    b_ctx_vals = []
    for b in b_prep:
        b_mean, b_std, b_med, b_mad, b_cnt = b_stats[b["vend_cluster"]]
        b_z = max(-10.0, min(10.0, (b["amt_f"] - b_mean) / b_std)) if b_std > 1e-9 else 0.0
        b_rz = max(-10.0, min(10.0, (b["amt_f"] - b_med) / (1.4826 * b_mad))) if b_mad > 1e-9 else 0.0
        b_rare = 1.0 / max(1, b_amt_counts[f"{b['amt']:.2f}"])
        b_ctx_vals.append((b_z, b_rz, math.log1p(b_cnt), b_rare, b_inv_gaps[b["idx"]]))

    s_ctx_vals = []
    for s in s_prep:
        s_mean, s_std, _, _, s_cnt = s_stats[s["vend_cluster"]]
        s_z = max(-10.0, min(10.0, (s["amt_f"] - s_mean) / s_std)) if s_std > 1e-9 else 0.0
        s_rare = 1.0 / max(1, s_amt_counts[f"{s['amt']:.2f}"])
        s_ctx_vals.append((s_z, math.log1p(s_cnt), s_rare))

    vendor_cache: dict[tuple[str, str, str, str], tuple[int, int, int, float, int]] = {}
    pair_dicts: list[dict[str, Any]] = []
    raw_rows: list[list[float]] = []
    affinities: list[float] = []
    book_affs: dict[int, list[float]] = defaultdict(list)
    sup_affs: dict[int, list[float]] = defaultdict(list)

    if return_pair_dicts:
        for bi, si in candidate_pairs:
            b = b_prep[bi]
            s = s_prep[si]
            pf = _build_pair_from_prepped(b, s)
            aff = compute_heuristic_affinity(pf)
            pair_dicts.append(pf)
            affinities.append(aff)
            book_affs[bi].append(aff)
            sup_affs[si].append(aff)
    else:
        for bi, si in candidate_pairs:
            b = b_prep[bi]
            s = s_prep[si]
            row, aff = _build_pair_features_fast_row(b, s, vendor_cache)
            raw_rows.append(row)
            affinities.append(aff)
            book_affs[bi].append(aff)
            sup_affs[si].append(aff)

    # Precompute top-2 affinities per book and per supplier for fast competition gaps
    book_top2: dict[int, tuple[float, float]] = {}
    for bi, vals in book_affs.items():
        if len(vals) == 1:
            book_top2[bi] = (vals[0], vals[0] - 1.0)
        else:
            vals_s = sorted(vals, reverse=True)
            book_top2[bi] = (vals_s[0], vals_s[1])

    sup_top2: dict[int, tuple[float, float]] = {}
    for si, vals in sup_affs.items():
        if len(vals) == 1:
            sup_top2[si] = (vals[0], vals[0] - 1.0)
        else:
            vals_s = sorted(vals, reverse=True)
            sup_top2[si] = (vals_s[0], vals_s[1])

    matrix: list[list[float]] = []
    for pair_idx, (bi, si) in enumerate(candidate_pairs):
        aff = affinities[pair_idx]
        b_z, b_rz, b_log_cnt, b_rare, b_inv_gap = b_ctx_vals[bi]
        s_z, s_log_cnt, s_rare = s_ctx_vals[si]

        b_top1, b_top2 = book_top2[bi]
        b_aff_gap = (aff - b_top2) if abs(aff - b_top1) <= 1e-12 else (aff - b_top1)
        s_top1, s_top2 = sup_top2[si]
        s_aff_gap = (aff - s_top2) if abs(aff - s_top1) <= 1e-12 else (aff - s_top1)

        if return_pair_dicts:
            pf = pair_dicts[pair_idx]
            pf["book_amount_zscore"] = round(b_z, 6)
            pf["book_amount_robust_z"] = round(b_rz, 6)
            pf["supplier_amount_zscore"] = round(s_z, 6)
            pf["book_vendor_count"] = round(b_log_cnt, 6)
            pf["supplier_vendor_count"] = round(s_log_cnt, 6)
            pf["book_amount_rarity"] = round(b_rare, 6)
            pf["supplier_amount_rarity"] = round(s_rare, 6)
            pf["book_inv_nearest_gap"] = round(b_inv_gap, 6)
            pf["cand_book_count"] = round(math.log1p(len(book_affs[bi])), 6)
            pf["cand_book_affinity_gap"] = round(b_aff_gap, 6)
            pf["cand_sup_affinity_gap"] = round(s_aff_gap, 6)
            matrix.append([float(pf[name]) for name in FEATURE_NAMES_V3])
        else:
            row = raw_rows[pair_idx]
            row.extend((
                b_z,
                b_rz,
                s_z,
                b_log_cnt,
                s_log_cnt,
                b_rare,
                s_rare,
                b_inv_gap,
                math.log1p(len(book_affs[bi])),
                b_aff_gap,
                s_aff_gap,
            ))
            matrix.append(row)

    return candidate_pairs, matrix, pair_dicts
