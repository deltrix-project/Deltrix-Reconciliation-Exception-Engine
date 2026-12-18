# Deltrix v3 — Team Rebuild Masterplan

> **Purpose:** Self-contained handoff blueprint for the 4-person C-DAC student team to rebuild the exact Deltrix v3 Reconciliation & Exception Intelligence system in this org repository from **Dec 18, 2026 to Feb 1, 2027** (~1 hour/day, accounting for exams and buffer), using **Docker Compose** (`mysql:8.0` on `3307:3306`) as the single canonical database/runtime foundation.
> **Rule Zero (Personal Repo Protection):** Do **not** touch any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace. Work strictly on the org repo branches (`main`, `anant/ml`, `karishma/database`, `neha/backend`, `yugal/frontend`).
> **Gatekeeper Lock:** **Anant** is the locked **Gatekeeper** on `anant/ml` (ML frozen — no teammate edits) and reviews/merges weekend PRs into `main` per `CODEOWNERS`.

---

## 1. Non-Negotiable Reverse-Engineering Rules

1. **Contract-First, Zero Improvisation**
   - Do **not** invent table names, column names, endpoint paths, enum values, role names, or JSON field names.
   - Every schema table, REST DTO, enum, and error envelope must match [CONTRACTS.md](./CONTRACTS.md) verbatim.
2. **Exact Arithmetic Only**
   - Use `java.math.BigDecimal` in Java (money `DECIMAL(15,2)`, scores `DECIMAL(5,4)`) and `decimal.Decimal` in Python (`TransactionRecord.amount: Decimal`).
   - Never use `float` or `double` for currency, tolerance checks, variance, or priority scoring.
3. **No Silent Closures & Immutable Audit Trail**
   - `case_events` is append-only (`CREATED`, `STATUS_CHANGED`, `NOTE`, `OWNER_CHANGED`, `CLOSURE_PROPOSED`). Rows are never updated or deleted.
   - Period-over-period carry-over (`CarryOverService.processCarryOver`) must **never** silently close earlier `OPEN` / `INVESTIGATING` / `ESCALATED` cases. It emits an append-only `CLOSURE_PROPOSED` event (`actor_id = NULL`) awaiting human resolution.
4. **ML Is a Frozen Black Box Owned by Anant (`anant/ml` Gatekeeper)**
   - Teammates do **not** edit `ml/scoring_service.py`, `ml/features_v3.py`, `ml/train_v3.py`, `ml/cause_classifier.py`, `ml/group_detector.py`, or `ml/artifacts/v3/*.joblib` (and never push to `anant/ml`).
   - Spring Boot calls the Python FastAPI service via `LiveMlClient` (`ML_SERVICE_URL=http://localhost:8000`, `20261213` artifacts) and gracefully degrades via `MlMatcherService` -> `OfflineMlLoader` (optional) -> `RuleMatcher` (`mode="RULES_ONLY"`, `modelVersion="rules-only"`) whenever the ML service is down or times out.
5. **No Mock-Only "Done"**
   - `frontend/src/mocks/mockDb.js` and `frontend/src/mocks/scenarios.js` are for layout development only.
   - `frontend/src/api/config.js` must ship with `USE_MOCK = false`. No frontend task or PR is accepted unless verified against live Spring Boot + MySQL.
6. **Docker-First Runtime**
   - No manual Windows/host MySQL installs and no ad-hoc SQL edits in a local DB GUI.
   - Every teammate starts, inspects, and resets MySQL through `docker compose` (`db` service using `mysql:8.0` on host port `3307:3306`, named volume `dbdata:/var/lib/mysql`, `mysqladmin ping` healthcheck before Flyway `V1`–`V4` or Spring Boot starts).
   - Clean schema resets use `scripts/reset-db.ps1` or `docker compose down -v && docker compose up -d --wait`.
7. **Quarantine Non-Canonical Files**
   - Do **not** restore, copy, or reference `backend/starter/ImportController.java`, `frontend/starter/Upload.jsx`, old starter docs (`docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md`), duplicate figure directories (`docs/figures/`, `docs/final-report-bundle/figures/`, `docs/v3-verified/figures/`), historical QA reports (`docs/final-report-bundle/qa/live_e2e_report.json`), superseded `20261210` ML artifacts, or stale early-wave assumption docs (`backend/ASSUMPTIONS.md`, `frontend/ASSUMPTIONS.md`).

---

## 1A. Governance Vote Block — Operating Model (Keep Until Team Decides)

> **Status:** `[OPEN TEAM VOTE]` — Keep this block in `MASTERPLAN.md` until all 4 members record a unanimous/majority choice in a weekend PR on `main`. Regardless of which option wins, **Anant remains locked as Gatekeeper on `anant/ml`**, **ML `:8000` + `20261213` artifacts stay frozen**, **PRs into `main` happen on weekends with proof attached**, and **Feb 1, 2027 is the hard freeze**.

| Option | Model | How Branches & Work Flow | Pros / Trade-offs |
|---|---|---|---|
| **Option A** | **Role-Based Ownership (Static Slices)** | `karishma/database` (Karishma) owns Slice 1; `neha/backend` (Neha) owns Slice 2; `yugal/frontend` (Yugal) owns Slice 3; `anant/ml` (Anant, Gatekeeper) stays frozen and guards `main`. | Zero merge thrash, deep ownership per stack layer, fastest path to Feb 1 freeze. |
| **Option B** | **Rotational Micro-Touch (Guided Cross-Training)** | Primary branch ownership stays (`karishma/database`, `neha/backend`, `yugal/frontend`), while once per wave each member picks up one small, scoped micro-touch PR (e.g., 1 DTO/test/UI badge) on a peer slice branch (`anant/ml` remains strictly frozen — no teammate edits). | Cross-stack familiarity for C-DAC viva; requires tighter PR review to avoid breaking contracts. |

| Member | Branch | Role | Vote (`Option A` / `Option B`) | Date |
|---|---|---|---|---|
| **Karishma** | `karishma/database` | Slice 1 Owner | `PENDING` | — |
| **Neha** | `neha/backend` | Slice 2 Owner | `PENDING` | — |
| **Yugal** | `yugal/frontend` | Slice 3 Owner | `PENDING` | — |
| **Anant** | `anant/ml` | Gatekeeper (Locked) | `PENDING` | — |

---

## 2. Integration Spine & Slice Ownership

```text
+-----------------------------------------------------------------------+
|  SLICE 1: DB, Flyway V1-V4, Security & RBAC (Karishma | karishma/database) |
|  - docker-compose.yml (mysql:8.0 on 3307:3306, dbdata volume)         |
|  - V1__init.sql .. V4__roles_active_and_model_choice.sql (10 tables)  |
|  - JWT (HS256, 8h) + BCrypt + 4-role SecurityConfig + ErrorResponse   |
|  - Admin user management (/api/admin/users, /api/users/options)       |
+-----------------------------------+-----------------------------------+
                                    |
                    Provides schema, JWT auth, RBAC,
                    Client & Settings repositories
                                    v
+-----------------------------------+-----------------------------------+
|  SLICE 2: CSV Ingestion, Matching & Recon (Neha | neha/backend)       |
|  - Normalizer + ImportService (SHA-256 idempotency, import_errors)    |
|  - ReconciliationService + RuleMatcher (Exact, Tolerance, Typo)       |
|  - InsightsService (/api/runs/{id}/insights)                          |
|  - LiveMlClient + MlMatcherService (ML_LIVE -> RULES_ONLY fallback)   |
+-----------------+---------------------------------+-------------------+
                  |                                 ^
     POST /score-and-assign,                        |
     /classify-causes, /ai-assist/analyze           |
                  v                                 |
+-----------------+---------------------------------+-------------------+
|  SLICE 4: Frozen ML & Gatekeeper (Anant | anant/ml — FROZEN)          |
|  - ml/scoring_service.py (FastAPI :8000, /health, /model-info,        |
|    /score-and-assign, /classify-causes, /ai-assist/analyze)           |
|  - Frozen ml/artifacts/v3/*20261213*.joblib + latest.json + benchmarks|
|  - Contradiction guardrail + smoke-test.ps1 + fallback verification   |
+-----------------------------------+-----------------------------------+
                                    |
                   Persists match_pairs, exceptions,
                   case_events & exposes REST JSON
                                    v
+-----------------------------------+-----------------------------------+
|  SLICE 3: Case Workflow & React 18 UI (Yugal | yugal/frontend)        |
|  - CaseService (@Version 409 Conflict, state machine, SLA priority)   |
|  - CarryOverService (append-only CLOSURE_PROPOSED events)             |
|  - 10 React pages wired to /api/* (USE_MOCK=false, Node 22 build)     |
|  - Dark/Light acrylic glass UI, EvidencePanel, DegradedBanner         |
+-----------------------------------------------------------------------+
```

### Seam Ownership Table

| Seam | Producer / Contract Owner | Consumer(s) | Verification Mechanism |
|---|---|---|---|
| **DB `<->` Java** | **Slice 1** (Flyway `V1`–`V4` SQL + `User`, `Client`, `Setting`) | **Slice 2** (`ImportBatch`, `SourceRecord`, `ImportError`, `ReconciliationRun`, `MatchPair`) & **Slice 3** (`ExceptionCase`, `CaseEvent`) | `spring.jpa.hibernate.ddl-auto=validate` on clean `docker compose down -v` boot |
| **Java `<->` ML** | **Slice 4** (FastAPI schemas in `ml/scoring_service.py`) | **Slice 2** (`LiveMlClient`, `MlDtos`, `MlMatcherService`, `AiAssistService`) & **Slice 3** (`MlController`, `CaseService` cause enrichment) | `GET /health`, `GET /model-info`, `scripts/smoke-test.ps1` (both `ML_LIVE` & stopped-ML `RULES_ONLY`) |
| **Java `<->` React** | **Slice 1, 2, 3** (Spring Boot REST controllers + `ErrorResponse`) | **Slice 3** (`frontend/src/api/*.js` with `USE_MOCK = false`) | Live browser walkthrough across all 10 routes & 4 roles + `409` two-tab test |

---

## 3. Schedule: Dec 18, 2026 -> Feb 1, 2027 (~1 Hour / Weekday)

Accounting for year-end holidays and C-DAC exam periods, this plan budgets **~30–35 active 1-hour weekday sessions** across 5 phases.

| Phase | Dates | Focus | Exit Gate (Binary) |
|---|---|---|---|
| **Phase 0: Setup & Freeze** | **Dec 18 – Dec 24, 2026** | Copy frozen pack (`V1–V4`, `sample-data/synthetic/*`, `ml/artifacts/v3/*`), create `.env`, boot MySQL via `docker compose up -d --wait`, confirm Node `>=22.12.0`, Java `17`, Python `3.11+` | `docker compose ps` shows `db` healthy on `3307`; ML `/health` returns `modelLoaded: true`; empty Spring Boot app boots against `deltrix` with Flyway `V1`–`V4` applied |
| **Wave 1: Foundations** | **Dec 25, 2026 – Jan 5, 2027** | **S1:** `V1`–`V4` entities + JWT login + 4-role `SecurityConfig`<br>**S2:** `Normalizer` + `ImportService` (SHA-256 + `import_errors`)<br>**S3:** `LoginPage` + `ProtectedRoute` + `Layout` shell<br>**S4:** Frozen ML service + contract check | Login returns JWT for all 4 roles; `POST /api/imports` persists valid rows + `import_errors` + returns `duplicate: true` on re-upload; React logs in against live `:8080` |
| **Wave 2: Core Engine & Wiring** | **Jan 6 – Jan 17, 2027** | **S1:** `AdminController` + `SettingsController` + clean DB reset test<br>**S2:** `RuleMatcher` + `LiveMlClient` + `ReconciliationService` + `InsightsService`<br>**S3:** `UploadPage`, `ImportErrorsPage`, `ResultsPage`, `ReviewQueuePage`, `DashboardPage`, `VendorsPage`<br>**S4:** `smoke-test.ps1` + `/classify-causes` check | `POST /api/reconciliations` produces `ML_LIVE` pairs; stopping ML container produces `RULES_ONLY` pairs with `DegradedBanner` visible in React |
| **Wave 3: Workflow & UI Parity** | **Jan 18 – Jan 26, 2027** | **S1:** Full integration test pass (`SecurityIntegrationTest`, `DatabaseLayerIntegrationTest`)<br>**S2:** Pair review `POST /api/pairs/{id}/decision` -> case creation + batch perf tuning<br>**S3:** `CaseService`, `CarryOverService`, `WorklistPage`, `CaseDetailPage`, `AdminUsersPage`, `409 Conflict` UX<br>**S4:** Contradiction guardrail + AI Copilot fallback verification | Two-tab `PATCH /api/cases/{id}` triggers `409 Conflict`; `CarryOverService` emits `CLOSURE_PROPOSED`; `npm.cmd run lint` and `npm.cmd run build` exit `0` |
| **Freeze & Viva Prep** | **Jan 27 – Feb 1, 2027** | **Hard code freeze Feb 1, 2027.** Clean-volume `reset-db.ps1`, full `smoke-test.ps1`, 4-role browser walkthrough, viva Q&A rehearsal | Clean volume -> `V1`–`V4` -> `smoke-test.ps1` (11/11) + `mvnw.cmd test` + `pytest` + `vite build` all pass on `main` |

---

## 4. Anti-Annoyance & Execution Rules

1. **60-Minute Weekday Cap + Weekend PRs into `main`:** Nobody works 6-hour marathons. Each daily block is scoped for 1 focused hour on your own slice branch (`karishma/database`, `neha/backend`, `yugal/frontend`). Stop at 60 minutes, push clean state to your slice branch, and open **weekend PRs into `main`** for Gatekeeper (Anant) review and integration merge.
2. **15-Minute Blocker Cutoff:** If stuck for >15 minutes on an environment, Docker, or contract issue, **stop debugging silently**. Post in team chat with exactly 3 items:
   - Exact error log / HTTP status
   - Exact file path & line number
   - Which Pass Gate command failed
3. **One Proof Per PR (Proof-Required Gates):** No PR into `main` is merged on "looks good" or "almost done". Every weekend PR must fill `.github/pull_request_template.md` and attach either terminal output (`curl`/test exit `0`) or a live UI screenshot proving that phase's Pass Gate.
4. **Two-Strike Freeze Rule:** If a teammate misses **2 consecutive weekly gates** with no PR and no blocker post, their slice branch freezes at the last working commit and the remaining team either uses the contract stub/fallback (`RULES_ONLY`) or redistributes the remaining task so `main` never stalls toward the **Feb 1, 2027** freeze.
5. **Gatekeeper Lock & Personal Repo Protection:** **Anant** is locked as Gatekeeper on `anant/ml` (no teammate edits to `ml/`). Never touch any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace.
