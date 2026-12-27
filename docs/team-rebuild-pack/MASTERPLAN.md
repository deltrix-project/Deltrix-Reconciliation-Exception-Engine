# Deltrix v3 — Team Rebuild Masterplan (4-Way Vertical Ownership)

> **Purpose:** Self-contained handoff blueprint for the 4-person C-DAC student team to rebuild the exact **Deltrix v3** Reconciliation & Exception Intelligence system from scratch in this org repository from **Dec 18, 2026 to Feb 1, 2027** (~1 hour/weekday, accounting for exams and buffer), using **Docker Compose** (`mysql:8.0` on `3307:3306`) as the single canonical database/runtime foundation.
> **Rule Zero (Personal Repo Protection):** Do **not** touch any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace. Work strictly on the org repo branches (`main`, `anant/ml`, `karishma/database`, `neha/backend`, `yugal/frontend`).
> **Strict No-Code-From-v3 Rule:** Database migrations (`V1`–`V5`), the frozen Python `3.12` ML service (`ml/`), Dockerfiles, `docker-compose.yml`, and runnable empty `backend/` + `frontend/` scaffolds are **already provided**. Never copy or paste v3 Java application classes or React feature pages/components from `OLD`. Reconstruct each vertical slice's application code from scratch against [CONTRACTS.md](./CONTRACTS.md).
> **Setup Guide:** [../../SETUP.md](../../SETUP.md) is the **only** setup guide.
> **Gatekeeper Lock:** **Anant** is the locked **Gatekeeper** on `anant/ml` (ML frozen — no teammate edits) and reviews/merges weekend PRs into `main`.

---

## 1. Non-Negotiable v3 Parity & Reverse-Engineering Rules

1. **Contract-First, Zero Improvisation**
   - Do **not** invent table names, column names, endpoint paths, enum values, role names, or JSON field names.
   - Every schema table (10 tables, `V1`–`V5` provided), REST DTO, enum (6 enums), 4-role RBAC rule (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`), tied-pair rule, `unmatched_count`, and 5-field `ErrorResponse` (`timestamp`, `status`, `error`, `message`, `path`) must match [CONTRACTS.md](./CONTRACTS.md) verbatim.
2. **Exact Arithmetic Only (`BigDecimal` / `Decimal`)**
   - Use `java.math.BigDecimal` in Java (`DECIMAL(15,2)` money, `DECIMAL(5,4)` scores, tolerances, variances, priority) and `decimal.Decimal` in Python (`TransactionRecord.amount: Decimal`).
   - Never use `float` or `double` for currency, tolerance checks, variance, or priority scoring.
3. **No Silent Closures & Immutable Audit Trail**
   - `case_events` is append-only (`CREATED`, `STATUS_CHANGED`, `NOTE`, `OWNER_CHANGED`, `CLOSURE_PROPOSED`). Rows are never updated or deleted.
   - Period-over-period carry-over (`CarryOverService.processCarryOver`) must **never** silently close earlier `OPEN` / `INVESTIGATING` / `ESCALATED` cases. It emits an append-only `CLOSURE_PROPOSED` event (`actor_id = NULL`) awaiting human resolution.
4. **ML Is a Frozen Black Box Owned by Anant (`anant/ml` Gatekeeper)**
   - Teammates do **not** edit `ml/` (and never push to `anant/ml`).
   - Spring Boot calls the Python `3.12` FastAPI service (`:8000`, `20261213` artifacts, 5-rule contradiction guardrail, tied-pair ambiguity rule) via `LiveMlClient` (`ML_SERVICE_URL=http://ml:8000` in Compose or `http://localhost:8000` locally) and gracefully degrades via `MlMatcherService` -> `OfflineMlLoader` (optional) -> `RuleMatcher` (`mode="RULES_ONLY"`, `modelVersion="rules-only"`) whenever `:8000` is down or times out.
5. **No Mock-Only "Done" (`USE_MOCK = false`)**
   - `frontend/src/mocks/mockDb.js` and `frontend/src/mocks/scenarios.js` are for layout prototyping only.
   - `frontend/src/api/config.js` must ship with `export const USE_MOCK = false;`. No frontend task or PR is accepted unless verified against live Spring Boot (`:8080`) + Docker MySQL (`:3307`).
6. **Docker-First Runtime & Toolchain Standard**
   - Root `docker-compose.yml` provides all 4 services: `db` (`mysql:8.0`, host `3307:3306`, `dbdata:/var/lib/mysql`), `ml` (`8000:8000`), `backend` (`8080:8080`), and `frontend` (`5173:80`). Local host MySQL on `3306` is **retired**. See [../../SETUP.md](../../SETUP.md).
   - **Java:** `17` + provided `backend/pom.xml` (Spring Boot parent `3.5.16`).
   - **Node.js:** **`>= 22.12.0`** (or `>= 20.19.0` for `vite@8.4.0`); invoke **`npm.cmd`** on Windows PowerShell. Node 20 LTS (`< 20.19.0`) is **retired**.
   - **Python:** **`3.12`** (Docker `python:3.12-slim` + `libgomp1`, pinned `ml/requirements.txt`).
7. **Quarantine Non-Canonical Files**
   - Never restore, copy, or reference `backend/starter/ImportController.java`, `frontend/starter/Upload.jsx`, `docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md`, duplicate `figures/` trees, `docs/final-report-bundle/qa/live_e2e_report.json`, superseded `20261210` ML artifacts, or stale `backend/ASSUMPTIONS.md` / `frontend/ASSUMPTIONS.md` (with obsolete `USE_MOCK=true` or 2-role notes).

---

## 1A. Finalized Operating Model — 4-Way Vertical Cross-Stack Ownership

**Decision Recorded:** **4-Way Vertical Cross-Stack Ownership** (replaces horizontal layer silos). Every teammate builds their vertical domain across **Spring Boot API -> React UI** on top of the provided `V1`–`V5` schema, Docker Compose stack, and frozen ML service, while **Anant** remains locked as **Gatekeeper** on `anant/ml` and `main`.

| Member | Branch | Vertical Domain | Schema Status | Backend Modules | Frontend Pages / Components |
|---|---|---|---|---|---|
| **Karishma** | `karishma/database` | **Auth, Users, Clients, RBAC & Dashboard** (Slice 1) | Uses provided `V1`–`V5` (`users`, `clients` + 4 seeded users) | `POST /api/auth/login`, `JwtAuthFilter`, `SecurityConfig`, `ErrorResponse`, `GlobalExceptionHandler`, `ClientController`, `AdminController` (`/api/admin/users`, `/api/users/options`) | `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage` (+ shared `Layout` / `AppRoutes` shell) |
| **Neha** | `neha/backend` | **Ingestion & Reconciliation Core** (Slice 2) | Uses provided `V1`–`V5` (`import_batches`, `source_records`, `import_errors`, `reconciliation_runs.unmatched_count`, `match_pairs`) | `Normalizer`, `ImportService`, `ImportController`, `RuleMatcher`, `ReconciliationService` (`unmatched_count`, tied-pair `REVIEW` with `supplier_record_id = NULL`), `ReconciliationController`, `LiveMlClient`, `MlMatcherService` | `UploadPage`, `ResultsPage` (with `EvidencePanel`) |
| **Yugal** | `yugal/frontend` | **Exceptions, Review, Carry-Over, Vendors & Import Errors** (Slice 3) | Uses provided `V1`–`V5` (`exceptions`, `case_events`); any future schema change is `V6+` | `CaseService` (`@Version` `409`, state machine, SLA priority, null-supplier safety for tied pairs), `CarryOverService` (`CLOSURE_PROPOSED`), `CaseController`, pair decision wiring (`POST /api/pairs/{id}/decision`) | `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `ImportErrorsPage` |
| **Anant** | `anant/ml` (Gatekeeper) | **Settings, Insights, AI Bridge & Frozen ML** (Slice 4) | Uses provided `V1`–`V5` (`settings` + 5 seed keys) | `Settings*` (`Setting`, `SettingRepository`, `SettingsService`, `SettingsController`), `InsightsService`, `MlController`, `AiAssistService` | `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel` (frozen `ml/`, Dockerfiles, compose, `sample-data/`, `scripts/` already provided) |

---

## 2. Integration Spine, Flyway Numbering & Cross-Slice Stubs

```text
+-----------------------------------------------------------------------------+
| PROVIDED FOUNDATION (Already on repo baseline; do not edit V1-V5 or ml/)    |
| - V1-V5 migrations (all 10 tables + seeds + unmatched_count; next is V6)    |
| - docker-compose.yml (db:3307, ml:8000, backend:8080, frontend:5173)        |
| - Dockerfiles, SETUP.md, .env.example, sample-data/synthetic/*, scripts/*   |
| - Frozen ml/ (Python 3.12, 20261213 artifacts, contradiction & tie rules)   |
| - Runnable empty backend/ (pom.xml, BackendApplication) & frontend/ (Vite)  |
+--------------------------------------+--------------------------------------+
                                       |
                                       v
+-----------------------------------------------------------------------------+
| SLICE 1: Auth, Users & RBAC (Karishma | karishma/database)                  |
| - Spring Boot: AuthController, JwtAuthFilter, SecurityConfig, ErrorResponse |
| - ClientController, AdminController (/api/admin/users, /api/users/options)  |
| - React: LoginPage, ProtectedRoute, AdminUsersPage, DashboardPage           |
+--------------------------------------+--------------------------------------+
                                       |
               Provides JWT/RBAC, ErrorResponse, Client & User options
                                       v
+--------------------------------------+--------------------------------------+
| SLICE 4: Settings, Insights, AI Bridge (Anant | anant/ml)                   |
| - SettingsService, SettingsController                                       |
| - InsightsService, MlController, AiAssistService                            |
| - React: DegradedBanner, ModelCardModal, AiCopilotCard, ThresholdSettings   |
+-----------------+------------------------------------+----------------------+
                  |                                    ^
     POST /score-and-assign,               Provides Settings, /classify-causes,
     /classify-causes, /ai-assist          Insights & AI Copilot endpoints
                  v                                    |
+-----------------+------------------------------------+----------------------+
| SLICE 2: Ingestion & Reconciliation Core (Neha | neha/backend)               |
| - Normalizer, ImportService, ImportController, RuleMatcher                  |
| - ReconciliationService (unmatched_count, tied-pair REVIEW), LiveMlClient   |
| - React: UploadPage, ResultsPage                                            |
+--------------------------------------+--------------------------------------+
                                       |
               Calls CaseCreationPort & CarryOverPort;
               Pair decision wiring triggers CaseService on REJECT
                                       v
+--------------------------------------+--------------------------------------+
| SLICE 3: Exceptions, Review & Carry-Over (Yugal | yugal/frontend)           |
| - CaseService (@Version 409, state machine, SLA priority), CarryOverService |
| - CaseController + pair decision wiring (POST /api/pairs/{id}/decision)     |
| - React: ReviewQueuePage, WorklistPage, CaseDetailPage, Vendors, ImportErrs |
+-----------------------------------------------------------------------------+
```

### Flyway Migration Numbering Rules (Merge-Time Gate)

Flyway fails startup if two files share a version number or if an already-applied migration changes checksums:
1. **`V1`–`V5` Are Provided and Immutable:** `V1__init.sql`, `V2__seed_defaults.sql`, `V3__import_errors_and_decision_note.sql`, `V4__roles_active_and_model_choice.sql`, and `V5__run_unmatched_count.sql` already create all 10 tables and seeds. Never edit them.
2. **Next Migration Is `V6`:** Any new schema change must be a new `V6__...` file coordinated with Gatekeeper `@anant` before opening a PR.
3. **Final Schema Parity:** `docker compose down -v && docker compose up -d --build --wait` followed by Flyway `V1`–`V5` (and any approved `V6+`) must satisfy `spring.jpa.hibernate.ddl-auto=validate` and yield the **exact** tables, columns, FKs, indexes, and seeds defined in [CONTRACTS.md](./CONTRACTS.md).

### Explicit Cross-Slice Interface & Stub Boundaries (No PR Deadlocks)

To let `neha/backend`, `yugal/frontend`, and `anant/ml` develop and pass tests in parallel without waiting for upstream merges, define thin Spring interfaces + `@ConditionalOnMissingBean` no-op stubs across slice seams:

| Cross-Slice Call | Caller -> Provider | Interface / Port Contract | Parallel Stub Behavior (Before Provider Merges) |
|---|---|---|---|
| **`classifyCauses`** | `CaseService` (Slice 3) -> `LiveMlClient` (Slice 2) -> `:8000` `POST /classify-causes` (Frozen ML) | `CauseClassificationPort` (`Map<Long, CausePrediction> classifyCauses(List<CauseClassifyItem> items)`): chunks max `2000`/req; discards probability `< 0.45` or `UNKNOWN`; never throws on ML offline/timeout. | Slice 3 injects a fallback stub returning `Collections.emptyMap()` so `CaseService` applies deterministic causes (`AMOUNT_GAP`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS`) until Slice 2 is wired. |
| **`createCasesForReconciliation`** | `ReconciliationService` (Slice 2) -> `CaseService` (Slice 3) | `CaseCreationPort` (`int createCasesForReconciliation(Long clientId, String period, List<SourceRecord> leftoverBooks, List<SourceRecord> leftoverSuppliers, List<MatchPair> rejectedPairs)` + `void createCasesForRejectedPair(MatchPair pair)`): creates `OPEN` cases (`version=0`, `BigDecimal` value, SLA `dueDate`) + `CREATED` `CaseEvent`. Must handle `pair.getSupplierRecord() == null` safely (for tied-pair `REVIEW` rows rejected by a reviewer). | Slice 2 provides a `@ConditionalOnMissingBean(CaseCreationPort.class)` stub that logs the handoff count and returns `0` so `ReconciliationService` unit/integration tests pass before Slice 3 merges. |
| **`processCarryOver`** | `ReconciliationService` (Slice 2) -> `CarryOverService` (Slice 3) | `CarryOverPort` (`int processCarryOver(Long clientId, String period, ...)`): checks prior-period non-resolved cases against newer-period records within `match_tolerance`; inserts append-only `CLOSURE_PROPOSED` (`actor_id = NULL`) if absent; never mutates `exceptions.status`. | Slice 2 provides a `@ConditionalOnMissingBean(CarryOverPort.class)` stub returning `0`; Slice 3 overrides it with `@Primary CarryOverService`. |

### Frontend Shared Shell Coordination

- **Shared Shell (Slice 1):** Karishma adds `src/api/config.js` (`export const USE_MOCK = false;`), `src/api/client.js`, `Layout.jsx`, and `AppRoutes.jsx` on top of the provided `frontend/` Vite scaffold alongside `LoginPage`, `ProtectedRoute`, and `AdminUsersPage`.
- **Vertical Additions:** Neha, Yugal, and Anant each add their own `src/api/*.js`, feature components, and `src/pages/*Page.jsx`, registering only their route entries in `AppRoutes.jsx` and role-gated nav links in `Layout.jsx` in their weekend PRs.

---

## 3. Remaining Scope & Freeze Gates (Hard Freeze: Feb 1, 2027)

*Foundation setup (`V1`–`V5`, `ml/`, Dockerfiles, 4-service `docker-compose.yml`, `.env.example`, `SETUP.md`, `backend/` & `frontend/` scaffolds, `sample-data/synthetic/*`, `scripts/*`, `deltrix-logo.png`) is already complete. Remaining application work by slice:*

| Area | Remaining Deliverables | Binary Exit Gate |
|---|---|---|
| **Slice 1 (`karishma/database`)** | `DeltrixProperties`, 6 enums, `User`/`Client`, JWT auth, 4-role `SecurityConfig`, `ErrorResponse`, `ClientController`, `AdminController`, shared React shell, `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage`, `DatabaseLayerIntegrationTest`, `SecurityIntegrationTest` | 4-role login + RBAC `401`/`403` JSON probes pass; tests + lint/build exit `0` |
| **Slice 2 (`neha/backend`)** | `Normalizer`, `ImportService`/`ImportController`, `RuleMatcher`, `ReconciliationService` (persisting `unmatched_count` and preserving tied-pair `REVIEW` with `supplier_record_id = NULL`), `ReconciliationController`, `LiveMlClient`/`MlMatcherService`, `UploadPage`, `ResultsPage` (`EvidencePanel`), Slice 2 tests | `ML_LIVE` and stopped-ML `RULES_ONLY` pass; `unmatched_count` and tied-pair `REVIEW` verified; tests + lint/build exit `0` |
| **Slice 3 (`yugal/frontend`)** | `CaseService` (`@Version` `409`, SLA priority, null-supplier safety on rejected tied pairs), `CarryOverService` (`CLOSURE_PROPOSED`), `CaseController`, `POST /api/pairs/{id}/decision`, `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `ImportErrorsPage`, `ReconciliationAndCaseIntegrationTest` | 2-tab `409 Conflict` UX + Period-2 `CLOSURE_PROPOSED` + `REJECT` -> case creation pass; tests + lint/build exit `0` |
| **Slice 4 (`anant/ml`)** | `Setting`/`SettingRepository`/`SettingsService`/`SettingsController`, `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, Gatekeeper PR reviews | `GET/PUT /api/settings`, `/api/runs/{id}/insights`, `/api/ml/info`, `/api/ai/analyze`, and dual-mode `smoke-test.ps1` pass |
| **Freeze & Viva (by Feb 1, 2027)** | Clean-volume `docker compose down -v && docker compose up -d --build --wait` (per `SETUP.md`), full `mvnw.cmd test`, `pytest ml/tests -v`, dual-mode `smoke-test.ps1` (`ML_LIVE` + `RULES_ONLY`), 4-role browser walkthrough | All checks pass on `main` |

---

## 4. Anti-Annoyance & Execution Rules

1. **60-Minute Weekday Cap + Weekend PRs into `main`:** Scope work to focused sessions on your slice branch (`karishma/database`, `neha/backend`, `yugal/frontend`). Push clean state to your branch and open **weekend PRs into `main`** for Gatekeeper (Anant) review.
2. **15-Minute Blocker Cutoff:** If stuck >15 minutes on Docker, dependencies, or a contract mismatch, stop debugging silently and post 3 items in team chat:
   - Exact error log / HTTP status
   - Exact file path & line number
   - Which Pass Gate command failed
3. **One Proof Per PR (Proof-Required Gates):** Every PR into `main` must complete `.github/pull_request_template.md` and attach terminal output (`exit 0`, `curl`/`Invoke-RestMethod` JSON) or live UI screenshots proving that slice's Binary Pass Gate.
4. **Two-Strike Freeze Rule:** Missing **2 consecutive weekly gates** with no PR and no blocker post freezes that slice branch at its last working commit; the team continues using the documented stub ports / `RULES_ONLY` fallback so `main` hits the **Feb 1, 2027** freeze on time.
5. **Gatekeeper Lock & Personal Repo Protection:** **Anant** is locked as Gatekeeper on `anant/ml` (zero teammate edits to `ml/`). Never touch any personal repo or zip outside this workspace.
