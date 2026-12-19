# Deltrix v3 — Team Rebuild Masterplan (4-Way Vertical Ownership)

> **Purpose:** Self-contained handoff blueprint for the 4-person C-DAC student team to rebuild the exact **Deltrix v3** Reconciliation & Exception Intelligence system from scratch in this org repository from **Dec 18, 2026 to Feb 1, 2027** (~1 hour/weekday, accounting for exams and buffer), using **Docker Compose** (`mysql:8.0` on `3307:3306`) as the single canonical database/runtime foundation.
> **Rule Zero (Personal Repo Protection):** Do **not** touch any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace. Work strictly on the org repo branches (`main`, `anant/ml`, `karishma/database`, `neha/backend`, `yugal/frontend`).
> **Strict No-Code-From-v3 Rule:** Never copy or paste v3 Java classes, React JSX/components, Python ML source code, or finished Flyway migration SQL files (`V1`–`V4`). Reconstruct each vertical slice from scratch against [CONTRACTS.md](./CONTRACTS.md).
> **Gatekeeper Lock:** **Anant** is the locked **Gatekeeper** on `anant/ml` (ML frozen — no teammate edits) and reviews/merges weekend PRs into `main`.

---

## 1. Non-Negotiable v3 Parity & Reverse-Engineering Rules

1. **Contract-First, Zero Improvisation**
   - Do **not** invent table names, column names, endpoint paths, enum values, role names, or JSON field names.
   - Every schema table (10 tables), REST DTO, enum (6 enums), 4-role RBAC rule (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`), and 5-field `ErrorResponse` (`timestamp`, `status`, `error`, `message`, `path`) must match [CONTRACTS.md](./CONTRACTS.md) verbatim.
2. **Exact Arithmetic Only (`BigDecimal` / `Decimal`)**
   - Use `java.math.BigDecimal` in Java (`DECIMAL(15,2)` money, `DECIMAL(5,4)` scores, tolerances, variances, priority) and `decimal.Decimal` in Python (`TransactionRecord.amount: Decimal`).
   - Never use `float` or `double` for currency, tolerance checks, variance, or priority scoring.
3. **No Silent Closures & Immutable Audit Trail**
   - `case_events` is append-only (`CREATED`, `STATUS_CHANGED`, `NOTE`, `OWNER_CHANGED`, `CLOSURE_PROPOSED`). Rows are never updated or deleted.
   - Period-over-period carry-over (`CarryOverService.processCarryOver`) must **never** silently close earlier `OPEN` / `INVESTIGATING` / `ESCALATED` cases. It emits an append-only `CLOSURE_PROPOSED` event (`actor_id = NULL`) awaiting human resolution.
4. **ML Is a Frozen Black Box Owned by Anant (`anant/ml` Gatekeeper)**
   - Teammates do **not** edit `ml/` (and never push to `anant/ml`).
   - Spring Boot calls the Python FastAPI service (`:8000`, `20261213` artifacts, 5-rule contradiction guardrail) via `LiveMlClient` (`ML_SERVICE_URL=http://localhost:8000`) and gracefully degrades via `MlMatcherService` -> `OfflineMlLoader` (optional) -> `RuleMatcher` (`mode="RULES_ONLY"`, `modelVersion="rules-only"`) whenever `:8000` is down or times out.
5. **No Mock-Only "Done" (`USE_MOCK = false`)**
   - `frontend/src/mocks/mockDb.js` and `frontend/src/mocks/scenarios.js` are for layout prototyping only.
   - `frontend/src/api/config.js` must ship with `export const USE_MOCK = false;`. No frontend task or PR is accepted unless verified against live Spring Boot (`:8080`) + Docker MySQL (`:3307`).
6. **Docker-First Runtime & Toolchain Standard**
   - MySQL `8.0` runs exclusively in `docker compose` on host port **`3307:3306`** (named volume `dbdata:/var/lib/mysql`, `mysqladmin ping` healthcheck). Local host MySQL on `3306` is **retired**.
   - **Java:** `17` + keep the repo's `backend/pom.xml` Spring Boot parent version (`3.5.16` per v3 baseline).
   - **Node.js:** **`>= 22.12.0`** (or `>= 20.19.0` for `vite@8.4.0`); invoke **`npm.cmd`** on Windows PowerShell. Node 20 LTS (`< 20.19.0`) is **retired**.
   - **Python:** **`3.11.x`** matching the ML virtualenv; always verify `ml/requirements.txt` directly and flag any doc-vs-lockfile discrepancies before installing.
7. **Quarantine Non-Canonical Files**
   - Never restore, copy, or reference `backend/starter/ImportController.java`, `frontend/starter/Upload.jsx`, `docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md`, duplicate `figures/` trees, `docs/final-report-bundle/qa/live_e2e_report.json`, superseded `20261210` ML artifacts, or stale `backend/ASSUMPTIONS.md` / `frontend/ASSUMPTIONS.md` (with obsolete `USE_MOCK=true` or 2-role notes).

---

## 1A. Finalized Operating Model — 4-Way Vertical Cross-Stack Ownership

**Decision Recorded:** **4-Way Vertical Cross-Stack Ownership** (replaces horizontal layer silos). Every teammate owns a complete vertical domain across **Flyway SQL -> Spring Boot API -> React UI**, while **Anant** remains locked as **Gatekeeper** on `anant/ml` and `main` (with `ml/` frozen).

| Member | Branch | Vertical Domain | Tables & Seeds | Backend Modules | Frontend Pages / Components |
|---|---|---|---|---|---|
| **Karishma** | `karishma/database` | **Auth, Users, Clients, RBAC & Dashboard** (Slice 1) | `users`, `clients` (`V1`–`V2` + seeds) | `POST /api/auth/login`, `JwtAuthFilter`, `SecurityConfig`, `ErrorResponse`, `GlobalExceptionHandler`, `ClientController`, `AdminController` (`/api/admin/users`, `/api/users/options`) | `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage` (+ Wave 1 React shell/router setup) |
| **Neha** | `neha/backend` | **Ingestion & Reconciliation Core** (Slice 2) | `import_batches`, `source_records`, `import_errors`, `reconciliation_runs`, `match_pairs` (`V4`–`V5`) | `Normalizer`, `ImportService`, `ImportController`, `RuleMatcher`, `ReconciliationService`, `ReconciliationController`, `LiveMlClient`, `MlMatcherService` | `UploadPage`, `ResultsPage` (with `EvidencePanel`) |
| **Yugal** | `yugal/frontend` | **Exceptions, Review, Carry-Over, Vendors & Import Errors** (Slice 3) | `exceptions`, `case_events` (`V6`) | `CaseService` (`@Version` `409`, state machine, SLA priority), `CarryOverService` (`CLOSURE_PROPOSED`), `CaseController`, pair decision wiring (`POST /api/pairs/{id}/decision`) | `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `ImportErrorsPage` |
| **Anant** | `anant/ml` (Gatekeeper) | **Settings, Insights, AI Bridge & Frozen ML** (Slice 4) | `settings` (`V3` + seed keys) | `Settings*` (`Setting`, `SettingRepository`, `SettingsService`, `SettingsController`), `InsightsService`, `MlController`, `AiAssistService` | `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel` (+ frozen `/ml/`, infra, `sample-data/`, `scripts/`) |

---

## 2. Integration Spine, Flyway Numbering & Cross-Slice Stubs

```text
+-----------------------------------------------------------------------------+
| SLICE 1: Auth, Users & RBAC (Karishma | karishma/database)                  |
| - V1-V2: users, clients + 4-role seeds (ADMIN/MANAGER/REVIEWER/PREPARER)    |
| - Spring Boot: AuthController, JwtAuthFilter, SecurityConfig, ErrorResponse |
| - ClientController, AdminController (/api/admin/users, /api/users/options)  |
| - React: LoginPage, ProtectedRoute, AdminUsersPage, DashboardPage           |
+--------------------------------------+--------------------------------------+
                                       |
               Provides JWT/RBAC, ErrorResponse, Client & User options
                                       v
+--------------------------------------+--------------------------------------+
| SLICE 4: Settings, Insights, AI Bridge & Frozen ML (Anant | anant/ml)       |
| - V3: settings + 5 seed keys | SettingsService, SettingsController          |
| - Frozen ml/ (:8000, 20261213, 5-rule contradiction guardrail)              |
| - InsightsService, MlController, AiAssistService                            |
| - React: DegradedBanner, ModelCardModal, AiCopilotCard, ThresholdSettings   |
| - Infra: docker-compose.yml (3307:3306), .env.example, reset-db, smoke-test |
+-----------------+------------------------------------+----------------------+
                  |                                    ^
     POST /score-and-assign,               Provides Settings, /classify-causes,
     /classify-causes, /ai-assist          Insights & AI Copilot endpoints
                  v                                    |
+-----------------+------------------------------------+----------------------+
| SLICE 2: Ingestion & Reconciliation Core (Neha | neha/backend)               |
| - V4-V5: import_batches, source_records, import_errors,                     |
|          reconciliation_runs, match_pairs                                   |
| - Normalizer, ImportService, ImportController, RuleMatcher                  |
| - ReconciliationService, ReconciliationController, LiveMlClient, MlMatcher  |
| - React: UploadPage, ResultsPage                                            |
+--------------------------------------+--------------------------------------+
                                       |
               Calls CaseCreationPort & CarryOverPort;
               Pair decision wiring triggers CaseService on REJECT
                                       v
+--------------------------------------+--------------------------------------+
| SLICE 3: Exceptions, Review & Carry-Over (Yugal | yugal/frontend)           |
| - V6: exceptions, case_events (append-only)                                 |
| - CaseService (@Version 409, state machine, SLA priority), CarryOverService |
| - CaseController + pair decision wiring (POST /api/pairs/{id}/decision)     |
| - React: ReviewQueuePage, WorklistPage, CaseDetailPage, Vendors, ImportErrs |
+-----------------------------------------------------------------------------+
```

### Non-Overlapping Flyway Migration Numbering Rules (Merge-Time Gate)

Flyway fails startup if two files share a version number or if an already-applied migration changes checksums:
1. **Reserved Version Slots:**
   - **Slice 1 (`karishma/database`):** `V1__*` (`users`, `clients`) and `V2__*` (user & client seed rows).
   - **Slice 4 (`anant/ml` -> `main`):** `V3__*` (`settings` table + 5 seed keys).
   - **Slice 2 (`neha/backend`):** `V4__*` (`import_batches`, `source_records`, `import_errors` with backticked `` `row_number` ``) and `V5__*` (`reconciliation_runs`, `match_pairs` with `model_version VARCHAR(80)`, `model_choice VARCHAR(60)`, `decision_note VARCHAR(500)`).
   - **Slice 3 (`yugal/frontend`):** `V6__*` (`exceptions` with `version INT NOT NULL DEFAULT 0`, `case_events`).
2. **Never Edit Merged Files:** Once `V<N>` merges into `main`, it is immutable. Follow-up schema changes must use a new monotonic `V7+` number reserved with Gatekeeper `@anant` before the PR opens.
3. **Final Schema Parity:** `docker compose down -v && docker compose up -d --wait` followed by Flyway `V1`–`V6` must satisfy `spring.jpa.hibernate.ddl-auto=validate` and yield the **exact** 10 tables, columns, FKs, indexes, and seeds defined in [CONTRACTS.md](./CONTRACTS.md).

### Explicit Cross-Slice Interface & Stub Boundaries (No PR Deadlocks)

To let `neha/backend`, `yugal/frontend`, and `anant/ml` develop and pass tests in parallel without waiting for upstream merges, define thin Spring interfaces + `@ConditionalOnMissingBean` no-op stubs across slice seams:

| Cross-Slice Call | Caller -> Provider | Interface / Port Contract | Parallel Stub Behavior (Before Provider Merges) |
|---|---|---|---|
| **`classifyCauses`** | `CaseService` (Slice 3) -> `LiveMlClient` (Slice 2) -> `:8000` `POST /classify-causes` (Slice 4) | `CauseClassificationPort` (`Map<Long, CausePrediction> classifyCauses(List<CauseClassifyItem> items)`): chunks max `2000`/req; discards probability `< 0.45` or `UNKNOWN`; never throws on ML offline/timeout. | Slice 3 injects a fallback stub returning `Collections.emptyMap()` so `CaseService` applies deterministic causes (`AMOUNT_GAP`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS`) until Slice 2/4 are wired. |
| **`createCasesForReconciliation`** | `ReconciliationService` (Slice 2) -> `CaseService` (Slice 3) | `CaseCreationPort` (`int createCasesForReconciliation(Long clientId, String period, List<SourceRecord> leftoverBooks, List<SourceRecord> leftoverSuppliers, List<MatchPair> rejectedPairs)` + `void createCasesForRejectedPair(MatchPair pair)`): creates `OPEN` cases (`version=0`, `BigDecimal` value, SLA `dueDate`) + `CREATED` `CaseEvent`. | Slice 2 provides a `@ConditionalOnMissingBean(CaseCreationPort.class)` stub that logs the handoff count and returns `0` so `ReconciliationService` unit/integration tests pass before Slice 3 merges. |
| **`processCarryOver`** | `ReconciliationService` (Slice 2) -> `CarryOverService` (Slice 3) | `CarryOverPort` (`int processCarryOver(Long clientId, String period, ...)`): checks prior-period non-resolved cases against newer-period records within `match_tolerance`; inserts append-only `CLOSURE_PROPOSED` (`actor_id = NULL`) if absent; never mutates `exceptions.status`. | Slice 2 provides a `@ConditionalOnMissingBean(CarryOverPort.class)` stub returning `0`; Slice 3 overrides it with `@Primary CarryOverService`. |

### Frontend Shared Shell Coordination

- **Wave 1 Shell:** Karishma scaffolds `frontend/` (`package.json`, `vite.config.js`, `index.html`, `index.css`, `App.css`, `src/api/config.js` with `export const USE_MOCK = false;`, `src/api/client.js`, minimal `Layout.jsx` + `AppRoutes.jsx`) alongside `LoginPage`, `ProtectedRoute`, and `AdminUsersPage`.
- **Vertical Additions:** Neha, Yugal, and Anant each add their own `src/api/*.js`, feature components, and `src/pages/*Page.jsx`, registering only their route entries in `AppRoutes.jsx` and role-gated nav links in `Layout.jsx` in their weekend PRs.

---

## 3. Schedule: Dec 18, 2026 -> Feb 1, 2027 (~1 Hour / Weekday)

Budgeted for **~30–35 active 1-hour weekday sessions** across 5 phases (accounting for year-end holidays and C-DAC exams):

| Phase | Dates | Vertical Focus by Slice | Exit Gate (Binary) |
|---|---|---|---|
| **Phase 0: Setup & Freeze (Week 1)** | **Dec 18 – Dec 24, 2026** | **Anant (Week 1 Infra):** Land aligned `docker-compose.yml` (`3307:3306`), `.env.example`, `scripts/reset-db.ps1`, `frontend/public/brand/deltrix-logo.png` into `main`<br>**Karishma:** Scaffold `backend/pom.xml` (Java `17`, Spring Boot `3.5.16`) & `V1`–`V2`<br>**Neha/Yugal:** Verify Docker `3307`, Node `>= 22.12.0`, Java `17` | `docker compose ps` shows `db` healthy on `3307`; `reset-db.ps1` runs cleanly; empty Spring Boot app boots with `V1`–`V2` applied |
| **Wave 1: Vertical Foundations (Week 2)** | **Dec 25, 2026 – Jan 5, 2027** | **S1 (Karishma):** `User`/`Client`, JWT login, 4-role `SecurityConfig`, `ErrorResponse`, `LoginPage` + `ProtectedRoute`<br>**S2 (Neha):** `V4` + `Normalizer` + `ImportService` (SHA-256 + `import_errors`)<br>**S3 (Yugal):** `V6` (`exceptions`, `case_events`) + `CaseService` skeleton + `CaseCreationPort` contract<br>**S4 (Anant Week 2):** `V3` (`settings`), `SettingsService`/`SettingsController`, `sample-data/synthetic/*` | 4-role login returns JWT + live `LoginPage` works; `POST /api/imports` persists synthetic CSV rows + `import_errors` + `duplicate: true`; `GET/PUT /api/settings` passes RBAC |
| **Wave 2: Core Engine & Vertical UIs (Weeks 3–4)** | **Jan 6 – Jan 17, 2027** | **S1 (Karishma):** `ClientController`, `AdminController`, `AdminUsersPage`, `DashboardPage`<br>**S2 (Neha):** `V5`, `RuleMatcher`, `LiveMlClient`, `MlMatcherService`, `ReconciliationService`, `UploadPage`, `ResultsPage`<br>**S3 (Yugal):** `CaseService` (`@Version` `409`, SLA priority), `CarryOverService`, `CaseController`, pair decision wiring<br>**S4 (Anant Week 3–4):** Wk3 frozen `ml/` (`:8000`, `20261213` artifacts, `ml/tests/*`, pinned `ml/requirements.txt`); Wk4 `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ThresholdSettingsPanel`, `scripts/smoke-test.ps1` | ML `/health` (`modelLoaded: true`) + `pytest` (`21/21`); `POST /api/reconciliations` runs in `ML_LIVE` and degrades to `RULES_ONLY` with `DegradedBanner`; `DashboardPage` & `AdminUsersPage` work live |
| **Wave 3: Full Vertical Wiring & Concurrency (Week 5)** | **Jan 18 – Jan 26, 2027** | **S1 (Karishma):** `DatabaseLayerIntegrationTest` + `SecurityIntegrationTest`<br>**S2 (Neha):** `ImportIntegrationTest`, `MlIntegrationTest`, `EvidencePanel`, 50k batch perf check<br>**S3 (Yugal):** `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage` (`409 Conflict` UX, `CLOSURE_PROPOSED` timeline), `VendorsPage`, `ImportErrorsPage`<br>**S4 (Anant Week 5):** `ModelCardModal`, `AiCopilotCard`, contradiction guardrail & dual-mode `smoke-test.ps1` | Two-tab `PATCH /api/cases/{id}` triggers `409 Conflict`; Period-2 carry-over emits `CLOSURE_PROPOSED`; all 10 routes pass `npm.cmd run lint` and `npm.cmd run build` (`USE_MOCK=false`) |
| **Freeze & Viva Prep (Week 6)** | **Jan 27 – Feb 1, 2027** | **Hard code freeze Feb 1, 2027.** Clean-volume `reset-db.ps1`, full `smoke-test.ps1` (`ML_LIVE` + `RULES_ONLY`), 4-role browser walkthrough, viva Q&A rehearsal | Clean volume -> `V1`–`V6` -> `smoke-test.ps1` (`11/11` both modes) + `mvnw.cmd test` + `pytest` + `vite build` all pass on `main` |

---

## 4. Anti-Annoyance & Execution Rules

1. **60-Minute Weekday Cap + Weekend PRs into `main`:** Scope daily work to 1 focused hour on your slice branch (`karishma/database`, `neha/backend`, `yugal/frontend`). Push clean state to your branch and open **weekend PRs into `main`** for Gatekeeper (Anant) review.
2. **15-Minute Blocker Cutoff:** If stuck >15 minutes on Docker, dependencies, or a contract mismatch, stop debugging silently and post 3 items in team chat:
   - Exact error log / HTTP status
   - Exact file path & line number
   - Which Pass Gate command failed
3. **One Proof Per PR (Proof-Required Gates):** Every PR into `main` must complete `.github/pull_request_template.md` and attach terminal output (`exit 0`, `curl`/`Invoke-RestMethod` JSON) or live UI screenshots proving that slice's Binary Pass Gate.
4. **Two-Strike Freeze Rule:** Missing **2 consecutive weekly gates** with no PR and no blocker post freezes that slice branch at its last working commit; the team continues using the documented stub ports / `RULES_ONLY` fallback so `main` hits the **Feb 1, 2027** freeze on time.
5. **Gatekeeper Lock & Personal Repo Protection:** **Anant** is locked as Gatekeeper on `anant/ml` (zero teammate edits to `ml/`). Never touch any personal repo or zip outside this workspace.
