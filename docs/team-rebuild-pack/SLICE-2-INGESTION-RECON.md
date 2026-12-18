# Slice 2 — CSV Ingestion, Reconciliation Engine & Insights (`neha/backend`)

- **Owner:** Neha
- **Branch:** `neha/backend` (merge into `main` via weekend PRs with Binary Pass Gate proof; never push directly to `main` or `anant/ml`)
- **Budget:** ~30–32 hours total (1 hour/weekday, Dec 18, 2026 – Feb 1, 2027)
- **Primary Packages:** `com.deltrix.imports`, `com.deltrix.matching`, `com.deltrix.ml`
- **Depends On:** Slice 1 (`V1`–`V4` schema, `ClientRepository`, `SettingsService`, JWT/RBAC) and Slice 4 (`http://localhost:8000` contract)
- **Quarantine Warning:** **Never** restore, copy, or use `backend/starter/ImportController.java`, `docs/api.md`, or `backend/ASSUMPTIONS.md`. The real controller is `com.deltrix.imports.ImportController`.

---

## Unblocks

| What Slice 2 Delivers | Who It Unblocks |
|---|---|
| `ImportService` + `POST /api/imports` + `GET /api/imports/{id}/errors` | **Slice 3** (`UploadPage`, `ImportErrorsPage`) & **Slice 4** (`smoke-test.ps1`) |
| `ReconciliationService` + `POST /api/reconciliations` + `GET .../pairs` + `POST /api/pairs/{id}/decision` | **Slice 3** (`ResultsPage`, `ReviewQueuePage`, triggers `CaseService.createCasesForReconciliation`) |
| `InsightsService` (`GET /api/runs/{id}/insights`) | **Slice 3** (`DashboardPage`, `VendorsPage`) |
| `LiveMlClient` + `MlMatcherService` (`ML_LIVE` -> `RULES_ONLY`) + `MlController` | **Slice 3** (`DegradedBanner`, `ModelCardModal`, `AiCopilotCard`) & **Slice 4** fallback gate |

---

## Day-by-Day Execution Plan

### Days 1–5 (Task 2.1): CSV Normalizer & Strict Row Validator
- Implement `Normalizer.java`:
  - `normalizeInvoice(raw)`: uppercase + keep only Unicode letters/digits (`Character.isLetterOrDigit`).
  - `normalizeVendor(raw)`: trim + uppercase (`Locale.ROOT`).
  - `parseDate(raw)`: strict `DateTimeFormatter.ofPattern("uuuu-MM-dd").withResolverStyle(ResolverStyle.STRICT)` (rejects `2026-02-30`).
  - `parsePositiveAmount(raw)`: exact `BigDecimal`, scale `<= 2`, `> 0`, no `e`/`E` scientific notation, `<= 9999999999999.99`, scaled to 2 decimals (`RoundingMode.UNNECESSARY`).
- Verify required CSV columns (`id, vendor, invoice, date, amount`, case-insensitive), UTF-8 BOM stripping (`0xEF 0xBB 0xBF`), and duplicate `id` detection within file.
- **Day 5 Gate:** `mvnw.cmd test -Dtest=NormalizerTest` passes 100%.

### Days 6–12 (Task 2.2): `ImportService` (SHA-256 Idempotency + Bulk Insert + `import_errors`)
- Implement JPA entities & repositories: `ImportBatch`, `SourceRecord`, `ImportError`.
- Implement `ImportService.java`:
  - Compute SHA-256 hex digest of raw uploaded bytes; lookup `(clientId, source, period, fileSha256)` (`uq_batch`). Return `duplicate: true` with existing counts if already present (and handle concurrent race `DataIntegrityViolationException`).
  - Execute batch save in `PROPAGATION_REQUIRES_NEW` transaction.
  - Use `JdbcTemplate.batchUpdate` (`BATCH_SIZE = 2000`) to insert valid `source_records` and row-level `import_errors` (remember backticks around `` `row_number` ``; `rowNumber = record.getRecordNumber() + 1`).
  - Return `ImportResponse(importId, rowCount, validRows, errorCount, duplicate)`.
- Implement `ImportController`: `GET /api/imports?clientId=`, `POST /api/imports` (`@PreAuthorize("hasAnyRole('ADMIN','MANAGER','PREPARER')")`), `GET /api/imports/{id}/errors`.
- **Day 12 Gate:** `ImportIntegrationTest` passes; uploading a CSV with 2 bad rows returns `errorCount: 2` and `GET /api/imports/{id}/errors` lists exact `rowNumber`, `field`, `message`; re-uploading same file returns `duplicate: true`.

### Days 13–20 (Task 2.3): `RuleMatcher` + `ReconciliationService` + Pairs API
- Implement deterministic 3-pass `RuleMatcher` with 1-to-1 enforcement (`usedBooks`, `usedSuppliers` sorted by `SourceRecord.id`):
  1. `ExactMatchPass` (`pass="EXACT"`, `zone=ACCEPT`)
  2. `ToleranceMatchPass` (`|b.amount - s.amount| <= settings.match_tolerance`, `zone=ACCEPT`)
  3. `TypoMatchPass` (same `vendorNorm`, Levenshtein distance `== 1` on `invoiceNorm`, amount within tolerance, `zone=REVIEW`).
- Implement `ReconciliationRun`, `MatchPair` (`@JdbcTypeCode(SqlTypes.JSON)` for `signals`), `MatchingDtos`.
- Implement `ReconciliationService`:
  - Load latest `BOOKS` and `SUPPLIER` batches for `(clientId, period)`.
  - Call `MlMatcherService.match(books, supplier, modelChoice)` and save `ReconciliationRun` (`mode`, `modelVersion`, `modelChoice`).
  - Bulk insert `match_pairs` via `JdbcTemplate.batchUpdate`.
  - Call `CaseService.createCasesForReconciliation(...)` for `leftoverBooks`, `leftoverSuppliers`, and `rejectedWithSuppliers` (stub interface if Slice 3 isn't merged yet, then swap to real `CaseService`).
  - Call `CarryOverService.processCarryOver(...)` (Slice 3).
- Implement `ReconciliationController`:
  - `GET /api/reconciliations?clientId=`
  - `POST /api/reconciliations` (`ADMIN`, `MANAGER`, `PREPARER`)
  - `GET /api/reconciliations/{id}/pairs?zone=` (`ACCEPT`, `REVIEW`, `REJECT` where `supplier_record_id IS NOT NULL`, `UNMATCHED` where `supplier_record_id IS NULL`)
  - `POST /api/pairs/{id}/decision` (`ADMIN`, `MANAGER`, `REVIEWER`; only valid when `pair.zone == REVIEW`; if `REJECT`, triggers `caseService.createCasesForRejectedPair(saved)`).
- **Day 20 Gate:** `RuleMatcherTest` passes; `POST /api/reconciliations` in `RULES_ONLY` mode persists `match_pairs` and `GET .../pairs?zone=REVIEW` + `POST /api/pairs/{id}/decision` work end-to-end.

### Days 21–27 (Task 2.4): `LiveMlClient`, `MlMatcherService`, `AiAssistService` & `InsightsService`
- Implement `LiveMlClient.java` matching [CONTRACTS.md](./CONTRACTS.md) Section 4 verbatim:
  - Block small inputs (`<= 100` books & `<= 100` suppliers) into `"ALL"`, larger inputs by 2-char vendor prefix (`vendorBucketKey`, subdivided at `1500` records/side).
  - Chunk requests (`<= 250` blocks, `<= 10,000` records) using up to 4 threads.
  - Send `POST /score-and-assign` with `zoneAccept`, `zoneReject`, optional `modelChoice` (`hist_gradient_boosting`, `random_forest`, `logistic_regression`).
  - Map `score` (`BigDecimal` scale 4), `zone`, `reasons` (string or array, truncated 400 chars), and `signals` (`featureSignals`, `contributions`).
  - Implement `classifyCauses` (`POST /classify-causes`, max 2000/req, ignore probability `< 0.45`), `fetchModelInfo` (`GET /model-info` with `RULES_ONLY_FALLBACK` degraded map when offline), and `analyzeWithCopilot` (`POST /ai-assist/analyze`).
- Implement `OfflineMlLoader.java` (optional `ML_SCORES_FILE` CSV -> `mode="MODEL"`) and `MlMatcherService.java` (`LiveMlClient` -> `OfflineMlLoader` -> `RuleMatcher` returning `mode="RULES_ONLY"`, `modelVersion="rules-only"`).
- Implement `MlController` (`GET /api/ml/info`, `POST /api/ai/analyze`), `AiAssistService` (DB enrichment + `RULES_FALLBACK_COPILOT`), and `InsightsService` (`GET /api/runs/{id}/insights`: `runSummary`, 5 `anomalies` buckets, `vendorScorecards` reliability score 0–100 & risk tiers `LOW`/`MEDIUM`/`HIGH`/`CRITICAL`).
- **Day 27 Gate:** With ML `:8000` running, `POST /api/reconciliations` returns `mode="ML_LIVE"`; with ML `:8000` stopped, `POST /api/reconciliations` automatically succeeds with `mode="RULES_ONLY"`, `modelVersion="rules-only"`.

### Days 28–32 (Task 2.5): Integration Parity & 50k Batch Performance Check
- Run `ReconciliationAndCaseIntegrationTest` and `MlIntegrationTest`.
- Upload `sample-data/synthetic/books.csv` and `supplier.csv`, run reconciliation with all 3 `modelChoice` options, and verify `/api/runs/{id}/insights` returns expected `anomalies` and `vendorScorecards`.
- **Day 32 Gate:** All Slice 2 unit + integration tests pass; `scripts/smoke-test.ps1` passes against live `:8080` + `:8000` AND passes in `RULES_ONLY` when `:8000` is stopped.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Backend Tests:**
   ```powershell
   cd backend
   .\mvnw.cmd test -Dtest=NormalizerTest,ImportIntegrationTest,RuleMatcherTest,MlIntegrationTest,ReconciliationAndCaseIntegrationTest
   ```
   Expected: Exit `0`, 0 failures, 0 skipped.
2. **Idempotency & Error Persistence Proof:**
   - Upload CSV with 1 invalid date row -> `POST /api/imports` returns `errorCount: 1`; `GET /api/imports/{id}/errors` returns `rowNumber`, `field: "date"`.
   - Re-upload identical file -> `POST /api/imports` returns `duplicate: true` with identical `importId`.
3. **ML Live + Graceful Degradation Proof:**
   - Run `POST /api/reconciliations` with ML running -> response has `"mode":"ML_LIVE"`, `"modelVersion":"scorer-v3-hgb-20261213"`.
   - Stop ML service, re-run `POST /api/reconciliations` -> response returns `200` with `"mode":"RULES_ONLY"`, `"modelVersion":"rules-only"` (zero 500 errors).
