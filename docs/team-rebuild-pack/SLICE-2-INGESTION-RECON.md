# Slice 2 — Ingestion & Reconciliation Core Vertical (`neha/backend`)

- **Owner:** Neha
- **Branch:** `neha/backend` (merge into `main` via weekend PRs with Binary Pass Gate proof; never push directly to `main` or `anant/ml`)
- **Vertical Scope (Remaining):**
  - **Backend (`com.deltrix.imports`, `com.deltrix.matching`, `com.deltrix.ml`):** `Normalizer`, `ImportService`, `ImportController`, `RuleMatcher` (`ExactMatchPass`, `ToleranceMatchPass`, `TypoMatchPass`), `ReconciliationService` (persisting `unmatched_count` and preserving tied-pair `REVIEW` rows), `ReconciliationController` (`GET /api/reconciliations`, `POST /api/reconciliations`, `GET /api/reconciliations/{id}/pairs?zone=`), `LiveMlClient`, `MlMatcherService` (`ML_LIVE` -> `OfflineMlLoader` -> `RULES_ONLY` fallback)
  - **Frontend (`frontend/src/pages/`):** `UploadPage`, `ResultsPage` (plus `FileUploadForm`, `EvidencePanel`, `api/imports.js`, `api/reconciliations.js`, `api/pairUtils.js`; `ImportErrorsPage` belongs to Slice 3)
- **Already Provided (Do Not Redo / Edit):**
  - Flyway migrations `V1`–`V5` (including `import_batches`, `source_records`, `import_errors`, `reconciliation_runs` with `unmatched_count INT NULL`, and `match_pairs`); next migration is `V6` (ask Anant first)
  - Frozen Python `3.12` ML service (`ml/`, `:8000`, `20261213` artifacts, tied-pair ambiguity rule), `docker-compose.yml` (4 services; `http://ml:8000` inside Compose), `SETUP.md` (sole setup guide), and `sample-data/synthetic/*`
- **Dependencies:** Slice 1 (JWT/RBAC, `ErrorResponse`, base React shell) & Slice 4 (`SettingsService`)
- **Core Rules:**
  - **Strict No-Code-From-v3 Rule:** Author all remaining Java classes and React pages from scratch against [CONTRACTS.md](./CONTRACTS.md) — never copy finished v3 files.
  - **Quarantine Warning:** **Never** restore, copy, or reference `backend/starter/ImportController.java`, `docs/api.md`, or `backend/ASSUMPTIONS.md`.
  - **Setup & Toolchain:** Use [../../SETUP.md](../../SETUP.md) as the **only** setup guide. Java **`17`** + provided `backend/pom.xml` (`3.5.16`); Node.js **`>= 22.12.0`** (or `>= 20.19.0` for `vite@8.4.0`), invoked with **`npm.cmd`** on Windows PowerShell; `USE_MOCK = false` in `frontend/src/api/config.js`.

---

## Unblocks & Cross-Slice Interface Boundaries

| What Slice 2 Delivers / Consumes | Partner Slice | Interface / Stub Boundary |
|---|---|---|
| `ImportService` + `RuleMatcher` + `LiveMlClient` / `MlMatcherService` + `ReconciliationService` | **Slice 3** (Yugal) & **Slice 4** (Anant) | Persists `import_batches`, `source_records`, `import_errors`, `reconciliation_runs` (with `unmatched_count`), `match_pairs`; exposes `GET /api/reconciliations/{id}/pairs?zone=` |
| **Provides `classifyCauses`** (`CauseClassificationPort` via `LiveMlClient.classifyCauses`) | **Slice 3** (`CaseService`) | Calls `:8000` `POST /classify-causes` (chunks max `2,000`/req); ignores probability `< 0.45` or `UNKNOWN`; returns empty map on ML failure so `CaseService` falls back cleanly |
| **Calls `createCasesForReconciliation`** (`CaseCreationPort`) | **Slice 3** (`CaseService`) | `ReconciliationService` hands off `(clientId, period, leftoverBooks, leftoverSuppliers, rejectedWithSuppliers)`. **Stub:** Slice 2 includes a `@ConditionalOnMissingBean(CaseCreationPort.class)` no-op stub returning `0` so Slice 2 PRs pass before Slice 3 merges |
| **Calls `processCarryOver`** (`CarryOverPort`) | **Slice 3** (`CarryOverService`) | `ReconciliationService` triggers period carry-over check after persisting pairs. **Stub:** Slice 2 includes a `@ConditionalOnMissingBean(CarryOverPort.class)` no-op stub returning `0` until `@Primary CarryOverService` lands |
| **Consumes `SettingsService`** | **Slice 4** (Anant) | Reads `match_tolerance`, `zone_accept`, `zone_reject` (`BigDecimal`) for `RuleMatcher` and `LiveMlClient` |

> **Ownership Boundary Note:** `ReconciliationController` hosts `GET /api/reconciliations`, `POST /api/reconciliations`, and `GET /api/reconciliations/{id}/pairs?zone=`. Pair decision wiring (`POST /api/pairs/{id}/decision` -> `REJECT` spawning `ExceptionCase`) and `ImportErrorsPage` (consuming `GET /api/imports/{id}/errors`) are owned by **Yugal (Slice 3)**; `InsightsService`, `MlController`, `AiAssistService`, and `DegradedBanner` are owned exclusively by **Anant (Slice 4)**.

### Flyway Migration Rule

- **`V1`–`V5` are already provided and immutable** (including `V5__run_unmatched_count.sql`). Never edit `V1`–`V5`; any new schema change requires a new `V6__...` file coordinated with Gatekeeper `@anant`.

---

## Remaining Vertical Tasks

### Task 2.1: `Normalizer` & Strict CSV Validator
- Implement `Normalizer.java`:
  - `normalizeInvoice(raw)`: uppercase + keep only Unicode letters/digits (`Character.isLetterOrDigit`).
  - `normalizeVendor(raw)`: trim + uppercase (`Locale.ROOT`).
  - `parseDate(raw)`: strict `DateTimeFormatter.ofPattern("uuuu-MM-dd").withResolverStyle(ResolverStyle.STRICT)` (rejects `2026-02-30`).
  - `parsePositiveAmount(raw)`: exact `BigDecimal`, scale `<= 2`, `> 0`, no `e`/`E` scientific notation, `<= 9999999999999.99`, scaled to 2 decimals (`RoundingMode.UNNECESSARY`).
- Verify required headers (`id, vendor, invoice, date, amount`, case-insensitive), UTF-8 BOM stripping (`0xEF 0xBB 0xBF`), and duplicate `id` detection within file.
- **Gate:** `.\mvnw.cmd test -Dtest=NormalizerTest` passes `100%`.

### Task 2.2: `ImportService` (SHA-256 Idempotency + Batch Insert + `import_errors`)
- Implement `ImportBatch`, `SourceRecord`, `ImportError`, repositories, and `ImportDtos` matching the provided `V1`–`V5` schema.
- Implement `ImportService.java`:
  - Compute SHA-256 hex digest of raw uploaded bytes; check `(clientId, source, period, fileSha256)` (`uq_batch`) and return `duplicate: true` with existing counts if already present (handling concurrent `DataIntegrityViolationException` race safely).
  - Run batch save in `PROPAGATION_REQUIRES_NEW` and bulk insert valid `source_records` + row-level `import_errors` via `JdbcTemplate.batchUpdate` (`BATCH_SIZE = 2000`; `rowNumber = record.getRecordNumber() + 1`).
  - Return `ImportResponse(importId, rowCount, validRows, errorCount, duplicate)`.
- Implement `ImportController`: `GET /api/imports?clientId=`, `POST /api/imports` (`ADMIN`, `MANAGER`, `PREPARER`), `GET /api/imports/{id}/errors`.
- **Gate:** `ImportIntegrationTest` passes; CSV with 2 bad rows persists valid rows + `errorCount: 2` queryable at `/api/imports/{id}/errors`; re-upload returns `duplicate: true`.

### Task 2.3: `RuleMatcher`, `ReconciliationService`, `LiveMlClient` & `MlMatcherService`
- Implement deterministic 3-pass `RuleMatcher` with 1-to-1 enforcement (`usedBooks`, `usedSuppliers` sorted by `SourceRecord.id`):
  1. `ExactMatchPass` (`pass="EXACT"`, `zone=ACCEPT`)
  2. `ToleranceMatchPass` (`|b.amount - s.amount| <= settings.match_tolerance`, `zone=ACCEPT`)
  3. `TypoMatchPass` (same `vendorNorm`, Levenshtein distance `== 1` on `invoiceNorm`, amount within tolerance, `zone=REVIEW`).
- Implement `ReconciliationRun` (including `Integer unmatchedCount` mapped to `unmatched_count` from `V5__run_unmatched_count.sql`), `MatchPair` (`@JdbcTypeCode(SqlTypes.JSON)` for `signals`), `MatchingDtos`, and `MlDtos`.
- Implement `LiveMlClient.java` matching [CONTRACTS.md](./CONTRACTS.md) Section 4:
  - Block `<= 100` books & `<= 100` suppliers into `"ALL"`; larger sets by 2-char vendor prefix (`vendorBucketKey`, subdivided at `1500` records/side), chunked at `<= 250` blocks / `<= 10,000` records with up to 4 threads.
  - Send `POST /score-and-assign` (`zoneAccept`, `zoneReject`, optional `modelChoice`), map `score` (`BigDecimal` scale 4), `zone`, `reasons` (truncated 400 chars), and `signals` (`featureSignals`, `contributions`).
  - **Tied-Pair / Ambiguous Equal-Score Handling:** When ML detects `>= 2` supplier candidates `> reject_threshold` tied within `1e-12`, it excludes the books row from bipartite assignment and returns `supplierId: null`, `zone: "REVIEW"`, and `reasons` prefixed `"ambiguous equal-score candidates (<N>)"`. Persist `zone = REVIEW` with `supplier_record_id = NULL` (do **not** coerce it to `REJECT`/`UNMATCHED` or auto-match it).
  - Implement `CauseClassificationPort` (`classifyCauses` -> `POST /classify-causes`, max `2000`/req, ignore `< 0.45` or `UNKNOWN`), plus `fetchModelInfo` (`GET /model-info`) and `analyzeWithCopilot` (`POST /ai-assist/analyze`) client methods for Slice 4.
- Implement `OfflineMlLoader` (`ML_SCORES_FILE` -> `mode="MODEL"`) and `MlMatcherService` (`LiveMlClient` -> `OfflineMlLoader` -> `RuleMatcher` returning `mode="RULES_ONLY"`, `modelVersion="rules-only"`).
- Implement `ReconciliationService` + `ReconciliationController`:
  - Persist `unmatched_count = leftoverBooks + leftoverSuppliers` on `reconciliation_runs` (`V5`); when reading `GET /api/reconciliations`, return `unmatched_count` if non-null, falling back to counting unmatched books rows in `match_pairs` for pre-V5 `NULL` rows.
  - `GET /api/reconciliations?clientId=`, `POST /api/reconciliations` (`ADMIN`, `MANAGER`, `PREPARER`), `GET /api/reconciliations/{id}/pairs?zone=` (`ACCEPT`, `REVIEW` including tied-pair `supplier_record_id IS NULL` rows, `REJECT` where `zone='REJECT'` and `supplier_record_id IS NOT NULL`, `UNMATCHED` where `zone='REJECT'` and `supplier_record_id IS NULL`).
  - Invoke `CaseCreationPort.createCasesForReconciliation(...)` and `CarryOverPort.processCarryOver(...)` (backed by `@ConditionalOnMissingBean` stubs until Slice 3 merges).
- **Gate:** `RuleMatcherTest` + `MlIntegrationTest` pass; `POST /api/reconciliations` returns `mode="ML_LIVE"` with `:8000` UP, gracefully returns `200` `mode="RULES_ONLY"` when `:8000` is stopped, persists exact `unmatched_count`, and preserves tied-pair `REVIEW` rows with `supplier_record_id = NULL`.

### Task 2.4: React `UploadPage` & `ResultsPage` (`USE_MOCK = false`)
- Add `frontend/src/api/imports.js`, `api/reconciliations.js`, `api/pairUtils.js`, `components/FileUploadForm.jsx`, `components/EvidencePanel.jsx`, and register routes in `AppRoutes.jsx` + `Layout.jsx`.
- Build live **`UploadPage.jsx`** (Books/Supplier CSV dropzones with client-side SHA-256 preview, 3-model selector, recent batches list from `GET /api/imports`, trigger `POST /api/reconciliations`; integrates Slice 4's `ThresholdSettingsPanel` slot).
- Build live **`ResultsPage.jsx`** (`/results`, `/results/:id`: 4 tabs `ACCEPT`, `REVIEW`, `REJECT`, `UNMATCHED`, `PAGE_SIZE = 100` pagination, displays `unmatched` count and tied-pair `REVIEW` rows safely when `supplierRecord` is `null`, renders Slice 4's `DegradedBanner` when `modelVersion` includes `rules-only`, and `EvidencePanel` side drawer showing Books vs Supplier cards, `CONTRADICTION OVERRIDE` pill/banner, 4 signal cards, top feature contributions, and Slice 4's `AiCopilotCard` slot).
- Note: `ImportErrorsPage.jsx` is owned by **Yugal (Slice 3)** and consumes Slice 2's `GET /api/imports/{id}/errors`.
- **Gate:** Log in as `preparer@deltrix.local`, upload `sample-data/synthetic/books.csv` + `supplier.csv` (plus a malformed CSV), confirm `GET /api/imports/{id}/errors` returns bad rows for Slice 3's `ImportErrorsPage`, run reconciliation, and verify all 4 tabs + `EvidencePanel` on `ResultsPage` against live `:8080`.

### Task 2.5: Synthetic Benchmark & 50k Batch Performance Verification
- Run `ImportIntegrationTest`, `MlIntegrationTest`, `ReconciliationAndCaseIntegrationTest` (with Slice 3 stubs/real beans), and `npm.cmd run lint && npm.cmd run build` (Node `>= 22.12.0`).
- Verify all 3 `modelChoice` options (`hist_gradient_boosting`, `random_forest`, `logistic_regression`) on `sample-data/synthetic/` and test 50k batch chunking latency.
- **Gate:** All Slice 2 Maven tests and frontend lint/build pass with 0 skips and 0 console errors.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Backend Tests:**
   ```powershell
   cd backend
   .\mvnw.cmd test -Dtest=NormalizerTest,ImportIntegrationTest,RuleMatcherTest,MlIntegrationTest
   ```
   Expected: Exit `0`, 0 failures, 0 skipped.
2. **Idempotency & Row Error Proof:**
   - Upload CSV with 1 invalid date row -> `POST /api/imports` returns `errorCount: 1`; `GET /api/imports/{id}/errors` returns `rowNumber`, `field: "date"`.
   - Re-upload identical file -> `POST /api/imports` returns `duplicate: true` with identical `importId`.
3. **ML Live + Graceful Fallback + `unmatched_count` + Tied-Pair Proof:**
   - `POST /api/reconciliations` with `:8000` running -> `"mode":"ML_LIVE"`, `"modelVersion":"scorer-v3-hgb-20261213"`, `unmatched_count` matches `leftoverBooks + leftoverSuppliers`.
   - Duplicate equal-score supplier candidates -> stored and returned as `zone: "REVIEW"`, `supplierRecord: null`, `reasons` containing `"ambiguous equal-score candidates"`.
   - Stop `:8000`, re-run `POST /api/reconciliations` -> HTTP `200`, `"mode":"RULES_ONLY"`, `"modelVersion":"rules-only"` (zero 500 errors).
4. **Frontend Build & Live UI Proof (PowerShell):**
   ```powershell
   cd frontend
   node -v   # must be >= 22.12.0 (or >= 20.19.0)
   npm.cmd run lint
   npm.cmd run build
   ```
   Attach screenshots of `UploadPage` and `ResultsPage` (`EvidencePanel` open, `USE_MOCK = false`).

---

## Task-Based Learning System Prompt (For AI Tutors Guiding Neha)

```text
You are a strict Task-Based Learning tutor guiding Neha on Deltrix v3 Slice 2 (branch `neha/backend`: Ingestion & Reconciliation Core vertical).

Mandatory Tutoring Protocol:
1. ASK PROGRESS FIRST: Before explaining anything or suggesting code, ask Neha (a) which Task she is on (2.1–2.5), (b) which tests or UI pages currently pass or fail, and (c) the exact error/stacktrace if stuck.
2. WITHHOLD FINISHED CODE: Never write or paste complete Java classes or React components. Provide only design guidance, method signatures/interface contracts (<10 lines max), `CONTRACTS.md` field checks, or targeted questions so Neha writes the implementation from scratch.
3. SCOPED STEPS & EDGE CASES: Probe her on v3 edge cases:
   - `V1`–`V5` are already provided and immutable (next migration is `V6`; setup lives in `SETUP.md`; ML runs on Python `3.12` at `http://ml:8000` in Compose).
   - `import_errors` line numbers (`recordNumber + 1`), `Normalizer` rejecting scientific notation (`e`/`E`), scale > 2, `<= 0`, non-ISO dates (`2026-02-30`), BOM stripping, and `BigDecimal` exactness.
   - SHA-256 `uq_batch` idempotency + `DataIntegrityViolationException` race, `JdbcTemplate` `BATCH_SIZE=2000`.
   - `reconciliation_runs.unmatched_count` (`V5`: exact `leftover books + leftover suppliers`, nullable fallback to unmatched books rows for pre-V5 runs).
   - Tied-pair / ambiguous equal-score rule (`supplierId: null`, `zone: "REVIEW"`, `"ambiguous equal-score candidates (<N>)"` — do not coerce to `REJECT`/`UNMATCHED`).
   - 1-to-1 `RuleMatcher` ordering (`SourceRecord.id`), `LiveMlClient` `"ALL"` vs 2-char vendor buckets (`250` blocks / `10,000` records, `60000` ms read timeout >1000 books), `RULES_ONLY` fallback, and `@ConditionalOnMissingBean` stubs for `CaseCreationPort` / `CarryOverPort` + `CauseClassificationPort` (`>= 0.45`).
   - React `UploadPage`, `ResultsPage` (`UNMATCHED` vs `REJECT` vs tied-pair `REVIEW`, `EvidencePanel`, `USE_MOCK = false`, `npm.cmd` on Node >= 22.12.0).
4. ENFORCE `CONTRACTS.md`: Verify `400` (not `422`) on Spring Boot CSV/request validation, exact DTO JSON fields, `DECIMAL(15,2)`/`DECIMAL(5,4)`, and quarantined starter files never referenced.
5. END WITH A PR PROOF CHECK: Conclude every session by asking Neha to run the step's CLI verification command (`mvnw.cmd test`, `curl.exe` / PowerShell `ML_LIVE` + `RULES_ONLY` check, or `npm.cmd run lint && npm.cmd run build`) and prepare `.github/pull_request_template.md` proof before opening a weekend PR to `main`.
```
