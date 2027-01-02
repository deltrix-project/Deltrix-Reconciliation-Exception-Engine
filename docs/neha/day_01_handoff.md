
Deltrix Backend — Day 2 Handoff (neha/backend)


1. Current Git & Branch State

• Repository: deltrix-project/Deltrix-Reconciliation-Exception-Engine
• Workspace Path: C:\Deltrix-Workspace\deltrix-backend
• Active Branch: neha/backend (synced with origin/neha/backend)
• Completed Commits:
	• Day 1 (1808621): feat(imports): implement CSV value normalization
	• Day 2 (5bde435): feat(imports): add strict CSV validation
• Migrations: None added or modified.

2. Completed Implementation (com.deltrix.imports)


Main Sources (backend/src/main/java/com/deltrix/imports/)

1. Normalizer.java — Stateless utility class for strict field normalization and header validation:
	• normalizeInvoice(String): Keeps uppercase Unicode letters and digits via code points; rejects null, empty, or > 60 chars.
	• normalizeVendor(String): Trims and uppercases; rejects null, blank, or > 60 chars.
	• parseDate(String): Parses strict ISO uuuu-MM-dd dates (ResolverStyle.STRICT); rejects invalid calendar dates (e.g., 2026-02-30).
	• parsePositiveAmount(String): Parses decimals > 0 and ≤ 9999999999999.99 with scale ≤ 2, normalized to scale 2; rejects scientific notation (e/E).
	• parseUniqueId(String, Set<Integer>): Parses integers and enforces uniqueness within a file using a caller-supplied Set<Integer>.
	• validateHeaders(List<String>): Strips leading UTF-8 BOM (\uFEFF), validates required headers (id, vendor, invoice, date, amount) case-insensitively, rejects duplicates, and returns an immutable list of normalized lowercase headers.
	• stripUtf8Bom(String): Removes a leading \uFEFF character if present.
2. CsvImportRow.java — Immutable Java record representing one validated CSV row:
	• Signature: public record CsvImportRow(int id, String vendor, String invoice, LocalDate date, BigDecimal amount)
3. StrictCsvParser.java — Strict CSV reader/validator built on Apache Commons CSV:
	• Overloads: parse(InputStream) (decodes as StandardCharsets.UTF_8), parse(String), and parse(Reader).
	• Validates the header row via Normalizer.validateHeaders, enforces an exact column count of 5 on headers and every data row, supports arbitrary column ordering via a header-to-index map, detects duplicate id values across the file, and wraps row-level IllegalArgumentException errors with "Row <lineNumber>: ...".

Test Sources (backend/src/test/java/com/deltrix/imports/)

1. NormalizerTest.java — 21 unit tests covering all Normalizer rules and edge cases.
2. StrictCsvParserTest.java — 9 unit tests covering UTF-8 BOM + mixed-case headers, reordered headers, header-only files, empty input, missing/extra headers, duplicate IDs, malformed row column counts, and row-numbered Normalizer failures.

3. Verification Status

• Focused Gate (.\mvnw.cmd test "-Dtest=NormalizerTest,*Csv*Test"): 30 passed, 0 failures, 0 errors (BUILD SUCCESS).
• Full Test Suite (.\mvnw.cmd test): BUILD SUCCESS.
• Working Tree: Clean (git diff --check and git status --short show no uncommitted changes).

4. Next Steps (Day 3 — Persistence & Import Service/Endpoint)

• Inspect existing entities, repositories, Flyway migrations, and docs/team-rebuild-pack/CONTRACTS.md to align table/column names and API payload contracts.
• Wire StrictCsvParser into the import persistence/service layer and REST controller for uploading books and supplier CSV datasets.
