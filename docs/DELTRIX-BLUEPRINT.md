# Deltrix v3 — Architectural Blueprint & Verification Guide

> **Purpose:** Role-free, contract-verified system blueprint for the **Deltrix v3 AI-Assisted Reconciliation & Exception Engine** (`Dec 18, 2026 – Feb 1, 2027` build window, hard freeze **Feb 1, 2027**). It synthesizes the system narrative, capability ladder, integration architecture, non-negotiable guardrails, quality gates, 10-step live demo walkthrough, and viva defense checklist into one canonical reference.
> **Source of Truth:** Every schema table, endpoint, enum, arithmetic rule, port, and ML payload in this document is governed by [docs/team-rebuild-pack/CONTRACTS.md](./team-rebuild-pack/CONTRACTS.md). If any narrative summary differs from `CONTRACTS.md`, `CONTRACTS.md` wins.

---

## 1. Plain-English Problem Framing & Scope

### 1.1 The Problem in Plain Words

Two financial lists should agree: an organization's own purchase ledger (**books**) and the statements reported by its vendors (**supplier**). In practice, they rarely line up cleanly. Invoice identifiers are formatted differently (`INV/1001`, `inv-1001`, `INV1001`), amounts differ by small rounding variances, digits contain OCR or typing mistakes, records are missing on one side, or a supplier invoice arrives in a later accounting month.

**Deltrix** ingests both CSV record sets, validates and normalizes every row without silently dropping malformed data, scores candidate pairs through a calibrated ML pipeline with deterministic rule fallback, routes uncertain pairs to a human review queue with full feature evidence, converts every unresolved discrepancy into an auditable exception case with SLA deadlines and priority ranking, and carries open cases across periods without ever closing them automatically.

### 1.2 Scope Boundaries

| Tier | Capabilities Included |
|---|---|
| **Deterministic Data & Baseline** | Strict CSV ingestion (`id, vendor, invoice, date, amount`), row-level `import_errors` persistence, Unicode/regex normalization (retaining raw + normalized values), SHA-256 batch idempotency, 3-pass `RuleMatcher` (`Exact`, `Tolerance`, `Typo`), deterministic synthetic data generator with `answer_key.csv` |
| **Exception Lifecycle & RBAC** | 4-role JWT + BCrypt security (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`), `@Version` optimistic locking (`409 Conflict`), SLA due dates by cause, ranked priority worklist, period-over-period `CarryOverService` (`CLOSURE_PROPOSED`), append-only `case_events` audit log |
| **Applied ML & Guardrails** | 38-feature v3 pair scorer (`hist_gradient_boosting`, `random_forest`, `logistic_regression`), SciPy 1-to-1 linear sum assignment, cost-calibrated `ACCEPT` / `REVIEW` / `REJECT` zones, 5-rule Contradiction Guardrail (`_evaluate_contradiction_v3`), automatic `RULES_ONLY` fallback when ML `:8000` is unreachable |
| **Operational Intelligence & UI** | Cause classifier (`cause-v3-20261213`), run insights (`anomalies` + `vendorScorecards`), grounded AI Copilot (`POST /api/ai/analyze` with `RULES_FALLBACK_COPILOT`), 10-page React 18 Vite UI (`USE_MOCK = false`) with dark/light glass theme and `DegradedBanner` |
| **Explicitly Excluded** | Live ERP/bank/tax-portal integrations, bank-statement reconciliation, real or confidential customer invoices, accounting/tax/legal advice, paid AI dependencies for core matching, production-readiness claims |

### 1.3 Capability Level Ladder

| Level | Scope | Architectural Status |
|---|---|---|
| **Level 1** | CSV upload, strict row validation, normalization, deterministic 3-pass `RuleMatcher`, persisted explanations, results view | **Core Floor** (Baseline & permanent fallback) |
| **Level 2** | Exception case state machine, SLA priority worklist, non-closing carry-over (`CLOSURE_PROPOSED`), SHA-256 idempotency, 4-role JWT RBAC, `@Version` `409` concurrency control | **Core Floor** (Full workflow integrity) |
| **Level 2.5a** | Offline ML score loading (`OfflineMlLoader` via `ML_SCORES_FILE`, `mode="MODEL"`), 1-to-1 assignment, calibrated decision zones, rule fallback | **Minimum AI Floor** (Zero-network fallback tier) |
| **Level 2.5b** | Live FastAPI scoring service (`:8000`, `ML_SERVICE_URL`), batched vendor blocking, `ML_LIVE` mode, automatic timeout/offline degradation to `RULES_ONLY` | **Canonical Target** (Active in Deltrix v3) |
| **Level 3** | Cause classification (`POST /classify-causes`), contradiction guardrail, vendor reliability scorecards & anomaly detection (`/api/runs/{id}/insights`), grounded AI Copilot (`POST /api/ai/analyze`), admin user lifecycle | **Delivered Target** (Integrated in v3 contracts) |

---

## 2. Integration Spine & Architectural Seams

```text
+-----------------------------------------------------------------------------+
|  LAYER 1: Persistence, Migrations & Security Foundation                     |
|  - Docker Compose: mysql:8.0 on host port 3307:3306 (dbdata volume)         |
|  - Flyway V1__init.sql .. V5__run_unmatched_count.sql (10 tables; next: V6) |
|  - Hibernate ddl-auto=validate + 6 canonical enums (com.deltrix.common)     |
|  - JWT (HS256, 8h) + BCrypt + 4-role SecurityConfig + 5-field ErrorResponse |
|  - ClientController, SettingsController, AdminController (/api/admin/users) |
+--------------------------------------+--------------------------------------+
                                       |
                      Provides validated schema, JWT/RBAC,
                      Client & Settings services
                                       v
+--------------------------------------+--------------------------------------+
|  LAYER 2: CSV Ingestion, Matching & Operational Insights                    |
|  - Normalizer (strict ISO date, BigDecimal > 0) + ImportService (SHA-256)   |
|  - import_batches (uq_batch) + source_records + import_errors               |
|  - RuleMatcher (ExactMatchPass -> ToleranceMatchPass -> TypoMatchPass)      |
|  - ReconciliationService + LiveMlClient + MlMatcherService (ML -> Rules)    |
|  - InsightsService (anomalies + vendorScorecards via /api/runs/{id}/insights)|
+-----------------+------------------------------------+----------------------+
                  |                                    ^
     POST /score-and-assign,                           |
     /classify-causes, /ai-assist/analyze              |
                  v                                    |
+-----------------+------------------------------------+----------------------+
|  LAYER 4: Frozen ML Service & Guardrails (:8000, Python 3.12)               |
|  - FastAPI ml/scoring_service.py (/health, /model-info, /score-and-assign,  |
|    /classify-causes, /ai-assist/analyze)                                    |
|  - Frozen 20261213 joblib artifacts (HGB champion, RF, LogReg, Cause)       |
|  - 38 v3 features (features_v3.py) + SciPy 1-to-1 assignment                |
|  - 5-rule Contradiction Guardrail + Tied-Pair ambiguity rule (REVIEW/null)  |
+--------------------------------------+--------------------------------------+
                                       |
                      Persists match_pairs, exceptions,
                      case_events & exposes REST JSON (:8080)
                                       v
+--------------------------------------+--------------------------------------+
|  LAYER 3: Exception Case Workflow & React 18 UI (:5173)                     |
|  - CaseService (@Version 409 Conflict, state machine, BigDecimal priority)  |
|  - CarryOverService (append-only CLOSURE_PROPOSED events, actor_id = NULL)  |
|  - 10 live React 18 routes (USE_MOCK = false, Node >= 22.12.0, npm.cmd)     |
|  - EvidencePanel, DegradedBanner, CaseTimeline, ModelCardModal, AiCopilot   |
+-----------------------------------------------------------------------------+
```

### Architectural Seam Verification Table

| Seam | Producer Contract | Consumer(s) | Verification Mechanism |
|---|---|---|---|
| **MySQL `<->` Spring Boot** | Provided Flyway `V1`–`V5` SQL (10 tables; next is `V6`) + `User`, `Client`, `Setting` entities | Ingestion (`ImportBatch`, `SourceRecord`, `ImportError`), Matching (`ReconciliationRun` with `unmatched_count`, `MatchPair`), Workflow (`ExceptionCase`, `CaseEvent`) | `spring.jpa.hibernate.ddl-auto=validate` on clean `docker compose down -v && docker compose up -d --build --wait` boot (per `../SETUP.md`) + `DatabaseLayerIntegrationTest` |
| **Spring Boot `<->` Python ML** | FastAPI `:8000` (Python `3.12`) schemas in `ml/scoring_service.py` + `20261213` artifacts | `LiveMlClient`, `MlDtos`, `MlMatcherService`, `AiAssistService`, `CaseService` cause enrichment | `GET /health`, `GET /model-info`, `MlIntegrationTest`, and `scripts/smoke-test.ps1` run with `:8000` UP (`ML_LIVE`) and DOWN (`RULES_ONLY`) |
| **Spring Boot `<->` React UI** | REST endpoints (`:8080`), 4-role `@PreAuthorize` / `SecurityConfig`, 5-field `ErrorResponse` | `frontend/src/api/*.js` (`USE_MOCK = false`, Axios Bearer interceptor) across all 10 routes | `npm.cmd run lint`, `npm.cmd run build`, 4-role route walkthrough, `409` two-tab concurrency test, and `DegradedBanner` check |

---

## 3. Non-Negotiable Architectural Guardrails

1. **Contract-First, Zero Improvisation**
   - Table names, column names, REST paths, 6 Java enums (`UserRole`, `Source`, `MatchZone`, `CaseStatus`, `ExceptionCause`, `CaseEventType`), 4-role RBAC rules, and the 5-field `ErrorResponse` (`timestamp`, `status`, `error`, `message`, `path`) must match [CONTRACTS.md](./team-rebuild-pack/CONTRACTS.md) verbatim.
   - Spring Boot returns `400 Bad Request` for request/CSV validation (not `422`); Python FastAPI returns `422 Unprocessable Entity` on invalid `modelChoice`, `zoneAccept`/`zoneReject` order, or Pydantic validation failures.
2. **Exact Arithmetic Only (`BigDecimal` / `Decimal`)**
   - Java uses `java.math.BigDecimal` for currency (`DECIMAL(15,2)`), tolerance checks, variances, priority scores, and ML scores (`DECIMAL(5,4)`). `Normalizer.parsePositiveAmount` rejects scientific notation (`e`/`E`), amounts `<= 0`, scales `> 2`, and values `> 9999999999999.99`.
   - Python uses `decimal.Decimal` (`TransactionRecord.amount: Decimal`). Never use `float` or `double` for monetary arithmetic or thresholds.
3. **Immutable Audit Trail & No Silent Closures**
   - `case_events` is strictly append-only (`CREATED`, `STATUS_CHANGED`, `NOTE`, `OWNER_CHANGED`, `CLOSURE_PROPOSED`). Rows are never updated or deleted.
   - `CarryOverService.processCarryOver` must **never** automatically close `OPEN`, `INVESTIGATING`, or `ESCALATED` cases from earlier periods. When a matching `(vendorNorm, invoiceNorm)` within `match_tolerance` appears in a newer period, it emits a `CLOSURE_PROPOSED` event (`actor_id = NULL`) awaiting explicit human resolution (`RESOLVED_MATCHED` with a mandatory note).
   - `PATCH /api/cases/{id}` requires `version` (`@Version` optimistic lock) and returns `409 Conflict` if stale. `PREPARER` is blocked (`403`) from `RESOLVED_MATCHED` / `RESOLVED_ACCEPTED`; `REVIEWER` cannot resolve `ESCALATED` cases (`400`, requires `ADMIN` or `MANAGER` override).
4. **Graceful Degradation (`ML_LIVE` -> `RULES_ONLY`) & Contradiction Guardrail**
   - Accounting close must never halt if Python `:8000` is stopped or times out (`ML_TIMEOUT_MS=30000`, bumped to `60000` when `books.size() > 1000`). `MlMatcherService` falls back cleanly through `LiveMlClient` -> `OfflineMlLoader` (optional `ML_SCORES_FILE`, `mode="MODEL"`) -> `RuleMatcher` (`mode="RULES_ONLY"`, `modelVersion="rules-only"`, `score=null`), and the UI surfaces an amber `DegradedBanner`.
   - Even when the ML classifier predicts `score >= zoneAccept`, `_evaluate_contradiction_v3` automatically downgrades the pair to `REVIEW` (`contradictionTriggered=true`, `CONTRADICTION_WARNING`) if any of the 5 safety checks fire: non-alias vendor mismatch (`vendor_token_set_ratio < 0.70`), low invoice Damerau similarity (`< 0.55` without OCR/digits/suffix match), excessive date gap (`> 35` days without day/month swap), large non-tax amount gap (`> 35%`), or `credit_note_sign_match` failure.
5. **Synthetic Data Only & Honest Reporting**
   - All CSV inputs, evaluation tables, and demos use synthetic data (`sample-data/synthetic/*` and generator outputs). No real invoices, vendor PII, or confidential client records are permitted anywhere in code, docs, or git history.
   - Train/validation/test splits group by invoice family to prevent leakage; thresholds (`zoneAccept=0.90`, `zoneReject=0.30`) are selected on validation data, never tuned on the held-out test set.
6. **Live API Mode & Docker-First Runtime**
   - `frontend/src/api/config.js` must ship with `export const USE_MOCK = false;`. Mock JSON in `frontend/src/mocks/` is for offline layout prototyping only and never constitutes a completed integration gate.
   - MySQL 8.0 runs exclusively via `docker compose` on host port **`3307:3306`** (`dbdata` volume, `mysqladmin ping` healthcheck), never on host port `3306`.
7. **Quarantine Discipline**
   - Obsolete starter and historical artifacts (`backend/starter/ImportController.java`, `frontend/starter/Upload.jsx`, `docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md`, `backend/ASSUMPTIONS.md`, `frontend/ASSUMPTIONS.md`, duplicate `figures/` trees, `docs/final-report-bundle/qa/live_e2e_report.json`, and superseded `*20261210*` ML artifacts) are quarantined and must never be restored or referenced.

---

## 4. Stale Legacy Details Replaced by `CONTRACTS.md`

When reading older design notes (`Deltrix Game Plan (2).md`), treat the following legacy assumptions as **superseded**:

| Legacy Narrative Detail | Stale Value | Authoritative `CONTRACTS.md` / v3 Value |
|---|---|---|
| **MySQL Host Port** | `3306:3306` / `localhost:3306` | **`3307:3306`** (`jdbc:mysql://localhost:3307/deltrix?rewriteBatchedStatements=true`) to avoid Windows host MySQL collisions |
| **Database Schema** | 9-table `V1` only (`model_version VARCHAR(40)`, no `import_errors`) | **10-table Flyway `V1`–`V5` (provided; next is `V6`)**: `V3` adds `import_errors` (backticked `` `row_number` ``) and `match_pairs.decision_note`; `V4` adds `users.active`, widens `model_version` to `VARCHAR(80)`, adds `model_choice VARCHAR(60)`; `V5` adds `reconciliation_runs.unmatched_count INT NULL` |
| **Authentication & RBAC** | 2 roles (`PREPARER`, `REVIEWER`) | **4-role RBAC** (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`), 4 seeded demo accounts (`deltrix-dev-2026`), `JwtAuthFilter` active-user DB verification, `/api/admin/users` & `/api/users/options` |
| **Frontend Runtime Mode** | Mock-first toggle enabled during development | **`USE_MOCK = false`** in `frontend/src/api/config.js`; all 10 routes verified against live `:8080` + `:3307` |
| **Node.js Toolchain** | Node `20 LTS` | **Node `>= 22.12.0`** (or `>= 20.19.0`; `vite@8.4.0` fails on earlier Node 20.x), invoked via `npm.cmd` on Windows PowerShell |
| **ML Timeout & Mode** | `ML_TIMEOUT_MS=3000`; `MODEL` or `RULES_ONLY` | **`ML_TIMEOUT_MS=30000`** (`60000` ms read timeout when `books.size() > 1000`); modes **`ML_LIVE`**, `MODEL`, and **`RULES_ONLY`** |
| **ML Feature Set & Artifacts** | ~8 features, Logistic Regression only (`scorer-20260120`) | **38 v3 features** (`features_v3.py`), 3 calibrated scorers (`hist_gradient_boosting` champion, `random_forest`, `logistic_regression`), **`20261213`** artifacts, plus 5-rule `_evaluate_contradiction_v3` and tied-pair ambiguity rule (`REVIEW` / `supplierId: null`) |
| **API Surface** | Core upload/match/case endpoints only | Adds `GET /api/clients`, `GET/PUT /api/settings`, `GET /api/runs/{id}/insights`, `GET /api/ml/info`, `POST /api/ai/analyze`, `/api/admin/users`, `GET /api/users/options`, and `zone=UNMATCHED` pair filtering |
| **Starter Kit Artifacts** | `portal.csv`, `backend/starter/ImportController.java`, `frontend/starter/Upload.jsx`, `docs/api.md`, `docs/decisions.md` | Canonical `supplier.csv`; starter stubs and old week-1 docs removed/quarantined; contracts unified in `docs/team-rebuild-pack/CONTRACTS.md` |
| **Build Window & Freeze** | 10 weeks ending mid-Feb 2027 (`400` hrs, `Feb 7` freeze) | **`Dec 18, 2026 – Feb 1, 2027`** (~1 hr/weekday), **Feb 1, 2027 hard freeze** |

---

## 5. Quality Gates, Cut-Order & Execution Rules

### 5.1 Binary Verification Gates

| Gate | Target Window | Binary Exit Criteria (Proof Required) |
|---|---|---|
| **Gate 0 — Environment & Clean DB** | **Dec 24, 2026** | `docker compose down -v && docker compose up -d --build --wait` (per `../SETUP.md`) leaves all 4 services healthy (`db` on `3307`); Flyway `V1`–`V5` apply cleanly with `ddl-auto=validate`; ML `:8000` `/health` returns `modelLoaded: true` (`scorer-v3-hgb-20261213`); Node `>=22.12.0`, Java `17`, Python `3.12` verified |
| **Gate 1 — Auth, Ingestion & Baseline** | **Jan 5, 2027** | `POST /api/auth/login` returns JWT + exact role for all 4 roles; `POST /api/imports` persists valid rows + `import_errors` and returns `duplicate: true` on re-upload; `NormalizerTest` and `RuleMatcherTest` pass `100%` |
| **Gate 2 — Live ML & Graceful Fallback** | **Jan 17, 2027** | `POST /api/reconciliations` produces `mode="ML_LIVE"` pairs when `:8000` is UP, persists `unmatched_count`, preserves tied-pair `REVIEW` (`supplier_record_id = NULL`), and automatically succeeds with `mode="RULES_ONLY"` + `DegradedBanner` when `:8000` is DOWN; `GET /api/runs/{id}/insights` returns anomalies & vendor scorecards |
| **Gate 3 — Case Workflow & Full UI** | **Jan 26, 2027** | Two-tab `PATCH /api/cases/{id}` triggers `409 Conflict` without overwriting; Period-2 carry-over emits `CLOSURE_PROPOSED` without auto-closing; all 10 React pages pass `npm.cmd run lint` and `npm.cmd run build` with `USE_MOCK = false` |
| **Gate 4 — Hard Freeze & Release Proof** | **Feb 1, 2027** | Clean volume `reset-db.ps1` -> `mvnw.cmd test` -> `pytest ml/tests -v` (`21/21`, Python `3.12`) -> `scripts/smoke-test.ps1` (`11/11` in both `ML_LIVE` and `RULES_ONLY`) -> 4-role browser walkthrough all pass on `main` |

### 5.2 Blocker, PR & Cut-Order Discipline

- **15-Minute Blocker Cutoff:** If blocked >15 minutes on Docker, dependencies, or a contract mismatch, stop debugging silently and post three items in team chat: exact error log / HTTP status, exact file path & line number, and the failing gate command.
- **One Proof Per PR:** No weekend integration PR merges into `main` without attached terminal output (`exit 0`, HTTP payloads) or live UI screenshots proving the gate.
- **Two-Strike Freeze Rule:** Missing 2 consecutive weekly gates without a PR or blocker post freezes that slice at its last passing commit while the team falls back to contracts (`RULES_ONLY` / stubs) so `main` stays unblocked.
- **Strict Cut Order (If Behind Schedule):**
  1. Cut optional visual polish or secondary analytics enhancements first.
  2. Cut live AI Copilot enrichment (rely on deterministic `RULES_FALLBACK_COPILOT`).
  3. Degrade from live `:8000` scoring (Level 2.5b) to `OfflineMlLoader` (Level 2.5a) or `RuleMatcher` (`RULES_ONLY`).
  4. **Never Cut:** Unit/integration tests, deterministic vs ML comparison on held-out synthetic data, `sample-data/synthetic/answer_key.csv`, SHA-256 duplicate protection, per-pair stored explanations/signals, or the append-only `case_events` audit trail.

---

## 6. 10-Step End-to-End Demo Walkthrough

Run against a clean Docker MySQL (`3307`), live Spring Boot (`:8080`), React Vite (`:5173`, `USE_MOCK = false`), and FastAPI ML (`:8000`):

1. **System Health & Dataset Grounding:** Show `docker compose ps` (`db` healthy on `3307`), `GET /actuator/health` (`UP`), `GET /api/ml/info` (`ACTIVE`, `scorer-v3-hgb-20261213`), and inspect `sample-data/synthetic/` (`books.csv`, `supplier.csv`, `answer_key.csv`).
2. **4-Role Login & RBAC Boundary:** Log in on `LoginPage` as `preparer@deltrix.local`, confirm role-gated navigation (`Admin` and `Review Queue` hidden/protected), and demonstrate a `403` `ErrorResponse` if unauthorized endpoints are called.
3. **CSV Ingestion & Row-Level Validation (`no silent drops`):** Upload a valid `BOOKS` CSV and a `SUPPLIER` CSV containing intentional bad rows via `UploadPage` (`POST /api/imports`). Show `validRows` persisted and `ImportErrorsPage` (`GET /api/imports/{id}/errors`) displaying exact `rowNumber`, `field`, and `message`.
4. **SHA-256 Idempotency Check:** Re-upload the identical `BOOKS` file for the same `(clientId, source, period)`. Show `duplicate: true` returned immediately with zero duplicate `source_records`, pairs, or cases created.
5. **Live ML Reconciliation (`ML_LIVE`):** Trigger `POST /api/reconciliations` (`hist_gradient_boosting`) for period `2026-11`. Inspect `ResultsPage` tabs (`ACCEPT`, `REVIEW`, `REJECT`, `UNMATCHED`) and confirm `mode="ML_LIVE"` and `modelVersion="scorer-v3-hgb-20261213"`.
6. **Evidence Panel, Contradiction Guardrail & AI Copilot:** Open a pair in `EvidencePanel` to show Books vs Supplier cards, `featureSignals`, top feature contributions, any `CONTRADICTION OVERRIDE` warning, and grounded diagnosis from `POST /api/ai/analyze`.
7. **Human Review Disposition:** Switch to a `REVIEWER` (or `MANAGER`) account on `ReviewQueuePage`, disposition a `REVIEW` pair via `POST /api/pairs/{id}/decision` (`ACCEPT` or `REJECT` with note), and verify a `REJECT` decision spawns an `ExceptionCase`.
8. **Ranked Worklist, `@Version` `409 Conflict` & Insights:** Open `WorklistPage` (`GET /api/cases?sort=priority`), inspect `DashboardPage` anomalies and `VendorsPage` reliability scorecards (`GET /api/runs/{id}/insights`), then open the same case in two tabs (`CaseDetailPage`): save an assignment/note in Tab A, attempt a stale save in Tab B, and verify the `409 Conflict` alert and "Reload Latest" flow.
9. **Period-2 Carry-Over (`CLOSURE_PROPOSED`):** Import period `2026-12` files where an earlier missing supplier invoice now appears, run reconciliation, and show `CaseTimeline` displaying the automated `CLOSURE_PROPOSED` event (`actor_id = NULL`) while keeping the case open until a human confirms `RESOLVED_MATCHED` with a note.
10. **Graceful Degradation (`RULES_ONLY`):** Stop the `:8000` FastAPI ML process, run a fresh period reconciliation, and verify HTTP `200` completion in `mode="RULES_ONLY"` (`modelVersion="rules-only"`) with the amber `RULES-ONLY FALLBACK` `DegradedBanner` visible on `ResultsPage`.

---

## 7. Viva Defense & Submission Checklist

### 7.1 Sealed Test Set Benchmarks (`ml/artifacts/v3/benchmarks_v3.json`)

| Method | Precision | Recall | F1 | False Accept Rate | PR-AUC | ROC-AUC | Brier | ms / 1k |
|---|---|---|---|---|---|---|---|---|
| **`hist_gradient_boosting` (Champion)** | **1.00000** | **0.95582** | **0.97741** | **0.00000** | **0.99822** | **0.99990** | **0.001892** | 4.016 |
| `random_forest` | 1.00000 | 0.87681 | 0.93436 | 0.00000 | 0.99443 | 0.99938 | 0.002635 | 1.844 |
| `logistic_regression` | 0.99681 | 0.53016 | 0.69218 | 0.00319 | 0.98603 | 0.99922 | 0.004540 | 0.421 |
| `rules_baseline` | 1.00000 | 0.55565 | 0.71436 | 0.00000 | — | — | — | 5.948 |

*Note: All figures above are measured strictly on synthetic held-out test splits; no real financial records were used.*

### 7.2 High-Probability Viva Questions & Concise Answers

1. **Why store both raw and normalized values in `source_records`?**
   Auditors need to see the exact original string (`vendor_raw`, `invoice_raw`) alongside deterministic matching keys (`vendor_norm`, `invoice_norm`) so evidence and exception explanations remain traceable to the uploaded CSV.
2. **Why `BigDecimal` in Java and `Decimal` in Python instead of `float`/`double`?**
   Binary floating-point introduces penny rounding drift (e.g. `0.1 + 0.2 != 0.3`). Financial tolerances, `DECIMAL(15,2)` ledger amounts, and priority scores require exact base-10 arithmetic.
3. **Why Flyway `V1`–`V5` with `spring.jpa.hibernate.ddl-auto=validate`?**
   Versioned SQL migrations ensure every clean Docker volume boots identically and immutably (`V1`–`V5` are provided; next migration is `V6`); `ddl-auto=validate` fails fast at startup if Java entities drift from SQL columns or constraints (such as backticked `` `row_number` `` in `import_errors` or `unmatched_count` in `reconciliation_runs`).
4. **Why host port `3307:3306` in Docker Compose?**
   Prevents port collisions with any local Windows MySQL installation on `3306` while preserving internal container MySQL on `3306`.
5. **How do `@Version` optimistic locking and `case_events` protect data integrity?**
   `@Version` prevents silent lost updates when two analysts edit the same case simultaneously (`409 Conflict` on stale `version`). `case_events` is append-only, and `CarryOverService` emits `CLOSURE_PROPOSED` instead of auto-closing so every resolution has human accountability.
6. **Why upgrade from 8 features to 38 v3 features (`features_v3.py`), isotonic calibration, and `_evaluate_contradiction_v3`?**
   The v3 feature set captures OCR character swaps (`O/0`, `I/1`, `S/5`), Damerau-Levenshtein transpositions, GST/tax-variant ratios, day/month swaps, credit-note sign matching, and block-level rarity—raising recall from `55.57%` (`rules_baseline`) to `95.58%` (`hist_gradient_boosting`) at `0.00%` false-accept rate. Isotonic calibration aligns probabilities with a `50:1` wrong-auto-accept vs manual-review cost matrix, and the 5-rule contradiction guardrail forces human `REVIEW` if high confidence hides conflicting signals.
7. **Why keep `RuleMatcher` and `RULES_ONLY` fallback if the ML model wins?**
   Month-end reconciliation cannot stop if the Python ML container restarts or times out (`ML_TIMEOUT_MS=30000`). Java falls back through `OfflineMlLoader` -> `RuleMatcher` (`ExactMatchPass` -> `ToleranceMatchPass` -> `TypoMatchPass`) and marks the run `RULES_ONLY` / `rules-only` so users know ML scoring was bypassed.
8. **Why does CSV ingestion enforce positive amounts while the ML service models credit-note signs?**
   `Normalizer.parsePositiveAmount` enforces positive invoice amounts (`> 0`) as a strict ledger ingestion guardrail, while the ML scoring contract (`/score-and-assign`) evaluates signed credit-note features independently.

### 7.3 Pre-Submission Verification Checklist

- [ ] Clean Docker volume (`docker compose down -v && docker compose up -d --build --wait` per `../SETUP.md`) brings up all 4 services healthy and applies Flyway `V1`–`V5` with zero Hibernate validation errors.
- [ ] All backend unit & integration tests pass (`mvnw.cmd test`) with 0 failures and 0 skips.
- [ ] All ML tests pass (Python `3.12`, `pytest ml/tests -v`, `21 / 21`) and `python -m ml.score_offline` exits `0`.
- [ ] `scripts/smoke-test.ps1` passes (`11 / 11`) both with `:8000` running (`ML_LIVE`) and with `:8000` stopped (`RULES_ONLY`).
- [ ] `frontend/src/api/config.js` ships with `export const USE_MOCK = false;`; `npm.cmd run lint` and `npm.cmd run build` exit `0` on Node `>= 22.12.0`.
- [ ] No secrets (`.env`), real customer data, or quarantined starter/historical files exist in the repository history.
- [ ] All benchmark claims and slides explicitly state that evaluation is on synthetic data (`sample-data/synthetic/*` and generated splits) and document limitations honestly.
