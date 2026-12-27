# Deltrix M03 — Hand-Checked Synthetic Sample

This fixture contains one answer-key row for each scenario implemented
by the R4 synthetic generator.

## Files

- books.csv: books-side transactions.
- supplier.csv: supplier-side transactions.
- answer_key.csv: expected matching outcomes.

## Scenario checks

| Scenario | Expected outcome | Manual check |
|---|---|---|
| clean | match | All fields agree |
| format_variant | match | Invoice formatting differs |
| rounding | match | Amount differs by 0.40 |
| date_shift | match | Date differs by 4 days |
| typo_invoice | match | Final invoice digit differs |
| amount_gap | match | Amount differs by 10.00 |
| lookalike | no_partner | Similar invoice and amount, but not a true match |
| missing_supplier | no_partner | No supplier record exists |
| supplier_only | no_partner | Supplier record has no books partner |
| duplicate_supplier | no_partner | Duplicate of supplier record 10001 |

## Important

Supplier record 10001 is the true match for books record 1.
Supplier record 30001 duplicates it and is labelled no_partner.

All data in this fixture is synthetic.