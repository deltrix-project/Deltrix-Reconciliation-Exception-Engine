"""Shared pair features for Deltrix training and scoring."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Mapping

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

ZERO = Decimal("0")
HUNDRED = Decimal("100")

# One categorical vendor-agreement feature is represented with three indicators,
# so the output is fully numeric for later model training and serving.
FEATURE_NAMES = (
    "invoice_similarity",
    "invoice_exact",
    "amount_gap_fraction",
    "amount_gap_rupees",
    "date_gap_days",
    "vendor_exact",
    "vendor_one_char_off",
    "vendor_different",
    "same_period",
)


def normalize_identifier(value: str) -> str:
    """Uppercase an identifier and remove punctuation and whitespace."""
    return "".join(character for character in value.upper() if character.isalnum())


def _required_text(record: Mapping[str, object], field: str, side: str) -> str:
    value = record.get(field)
    if value is None or not str(value).strip():
        raise ValueError(f"{side} record requires a non-empty {field}")
    return str(value).strip()


def _amount(record: Mapping[str, object], side: str) -> Decimal:
    value = _required_text(record, "amount", side)
    try:
        amount = Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"{side} amount must be a decimal value") from error
    if not amount.is_finite():
        raise ValueError(f"{side} amount must be finite")
    return amount


def _transaction_date(record: Mapping[str, object], side: str) -> date:
    value = _required_text(record, "date", side)
    try:
        parsed_date = date.fromisoformat(value)
        if parsed_date.isoformat() != value:
            raise ValueError("date is not in extended ISO format")
        return parsed_date
    except ValueError as error:
        raise ValueError(f"{side} date must use YYYY-MM-DD format") from error


def build_pair_features(
    books_record: Mapping[str, object],
    supplier_record: Mapping[str, object],
) -> dict[str, int | Decimal]:
    """Calculate the same answer-key-independent feature mapping for any pair.

    The amount-gap fraction is the absolute amount difference divided by the
    larger absolute amount, making it symmetric if the pair order is reversed.
    """
    book_invoice = normalize_identifier(
        _required_text(books_record, "invoice", "books")
    )
    supplier_invoice = normalize_identifier(
        _required_text(supplier_record, "invoice", "supplier")
    )
    if book_invoice and supplier_invoice:
        invoice_similarity = (
            Decimal(str(fuzz.ratio(book_invoice, supplier_invoice))) / HUNDRED
        )
        invoice_exact = int(book_invoice == supplier_invoice)
    else:
        invoice_similarity = ZERO
        invoice_exact = 0

    book_amount = _amount(books_record, "books")
    supplier_amount = _amount(supplier_record, "supplier")
    amount_gap = abs(book_amount - supplier_amount)
    reference_amount = max(abs(book_amount), abs(supplier_amount))
    amount_gap_fraction = (
        amount_gap / reference_amount if reference_amount else ZERO
    )

    book_date = _transaction_date(books_record, "books")
    supplier_date = _transaction_date(supplier_record, "supplier")
    date_gap_days = abs((book_date - supplier_date).days)
    same_period = int(
        (book_date.year, book_date.month)
        == (supplier_date.year, supplier_date.month)
    )

    book_vendor = normalize_identifier(
        _required_text(books_record, "vendor", "books")
    )
    supplier_vendor = normalize_identifier(
        _required_text(supplier_record, "vendor", "supplier")
    )
    if book_vendor and book_vendor == supplier_vendor:
        vendor_relation = "exact"
    elif (
        book_vendor
        and supplier_vendor
        and Levenshtein.distance(book_vendor, supplier_vendor) == 1
    ):
        vendor_relation = "one_char_off"
    else:
        vendor_relation = "different"

    return {
        "invoice_similarity": invoice_similarity,
        "invoice_exact": invoice_exact,
        "amount_gap_fraction": amount_gap_fraction,
        "amount_gap_rupees": amount_gap,
        "date_gap_days": date_gap_days,
        "vendor_exact": int(vendor_relation == "exact"),
        "vendor_one_char_off": int(vendor_relation == "one_char_off"),
        "vendor_different": int(vendor_relation == "different"),
        "same_period": same_period,
    }
