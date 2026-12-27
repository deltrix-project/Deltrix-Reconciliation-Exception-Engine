# Deltrix v3 — Team Rebuild Handoff Pack

This directory (`docs/team-rebuild-pack/`) contains the finalized **4-way Vertical Cross-Stack Ownership** rebuild blueprint for the 4-person C-DAC student team to reconstruct **Deltrix v3** inside this org repository (~1 hour/weekday, **Dec 18, 2026 – Feb 1, 2027**), using **Docker Compose** (`mysql:8.0` on `3307:3306`) as the single canonical database/runtime foundation.

> **Personal Repo Protection:** Never work directly in or push to any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace. Work strictly inside the org repo branches (`main`, `anant/ml`, `karishma/database`, `neha/backend`, `yugal/frontend`).
> **Provided Foundation vs. Build From Scratch:** Database migrations (`V1`–`V5`), the frozen Python `3.12` ML service (`ml/`), Dockerfiles, `docker-compose.yml`, `.env.example`, and runnable empty `backend/` + `frontend/` scaffolds are **already provided**. Do **not** edit `ml/` or `V1`–`V5` (next migration is `V6`; ask Anant first). Build all application Java classes (beyond `BackendApplication.java`) and React feature pages/components from scratch against [CONTRACTS.md](./CONTRACTS.md) and verify with CLI Binary Pass Gates.
> **Setup Guide:** Use [../../SETUP.md](../../SETUP.md) as the **only** setup guide for starting and rebuilding the stack.
> **Frozen ML & Gatekeeper Policy:** `anant/ml` and `ml/` remain frozen and locked under **Anant (Gatekeeper)** — teammates do **not** edit `ml/`. Slice branches merge into `main` via **weekend PRs** with mandatory CLI/UI proof attached.

---

## 1. Pack Index — 4-Way Vertical Cross-Stack Ownership

Each teammate owns an end-to-end **vertical domain slice** (Spring Boot services/controllers -> React pages) on top of the provided `V1`–`V5` schema, Docker Compose stack, and frozen ML service:

| File | Owner / Branch | Vertical Scope (Backend · Frontend · Provided Baseline) |
|---|---|---|
| [CONTRACTS.md](./CONTRACTS.md) | Whole Team (`main`, verbatim) | Single Source of Truth: 10 tables (`V1`–`V5` provided, next `V6`), 6 enums, 4-role RBAC (`ADMIN`/`MANAGER`/`REVIEWER`/`PREPARER`), `BigDecimal`/`Decimal`, 5-field `ErrorResponse`, all REST endpoints, Java `<->` ML JSON contract, tied-pair rule, `unmatched_count`, `USE_MOCK=false`, `3307:3306` |
| [MASTERPLAN.md](./MASTERPLAN.md) | Whole Team (`main`) | Non-negotiable v3 rules, finalized Vertical Cross-Stack Ownership model, integration spine, `V1`–`V5` provided / `V6+` migration rule, cross-slice interface/stub boundaries (`classifyCauses`, `createCasesForReconciliation`, `processCarryOver`), PR/freeze rules |
| [SLICE-1-DB-AUTH.md](./SLICE-1-DB-AUTH.md) | **Karishma** (`karishma/database`) | **Auth, Users, Clients, RBAC & Dashboard:** `POST /api/auth/login`, `JwtAuthFilter`, `SecurityConfig`, `ErrorResponse`, `GlobalExceptionHandler`, `ClientController`, `AdminController` (`/api/admin/users`, `/api/users/options`), `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage` (uses provided `V1`–`V5`, `backend/pom.xml`, `frontend/` Vite scaffold) |
| [SLICE-2-INGESTION-RECON.md](./SLICE-2-INGESTION-RECON.md) | **Neha** (`neha/backend`) | **Ingestion & Reconciliation Core:** `Normalizer`, `ImportService`, `ImportController`, `RuleMatcher`, `ReconciliationService` (`unmatched_count`, tied-pair `REVIEW`), `ReconciliationController`, `LiveMlClient` / `MlMatcherService` fallback, `UploadPage`, `ResultsPage` |
| [SLICE-3-WORKFLOW-UI.md](./SLICE-3-WORKFLOW-UI.md) | **Yugal** (`yugal/frontend`) | **Exceptions, Review, Carry-Over, Vendors & Import Errors:** `CaseService` (`@Version` `409`, state machine, SLA priority, null-supplier safety for tied pairs), `CarryOverService` (append-only `CLOSURE_PROPOSED`), `CaseController`, pair decision wiring (`POST /api/pairs/{id}/decision`), `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `ImportErrorsPage` |
| [SLICE-4-ML-GUARDRAILS.md](./SLICE-4-ML-GUARDRAILS.md) | **Anant** (`anant/ml` + Gatekeeper on `main`) | **Settings, Insights, AI Bridge & Frozen ML:** `Settings*` (`Setting`, `SettingRepository`, `SettingsService`, `SettingsController`), `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel` (frozen `ml/`, Dockerfiles, compose, `sample-data/`, `scripts/` already provided) |

---

## 2. Toolchain Standard & Retired Legacy Notes

### Authoritative Toolchain Versions

1. **Docker Desktop / Docker Compose v2:** `docker compose version`
   - All 4 services (`db` on `3307:3306`, `ml` on `8000:8000`, `backend` on `8080:8080`, `frontend` on `5173:80`) are defined in the provided root `docker-compose.yml` (`dbdata:/var/lib/mysql`).
2. **Java & Maven:** Java **`17`** (`java -version`).
   - Provided `backend/pom.xml` uses Spring Boot parent **`3.5.16`** and Maven wrapper (`./mvnw` / `.\mvnw.cmd`).
3. **Python ML Runtime:** Python **`3.12`** (`ml/Dockerfile` uses `python:3.12-slim` with `libgomp1`).
   - Provided `ml/requirements.txt` is pinned for the frozen `20261213` `.joblib` artifacts (`scikit-learn==1.4.2`, `scipy==1.13.1`, `joblib==1.4.2`, `pandas==2.2.2`, `numpy==1.26.4`, `fastapi==0.165.2`, `uvicorn==0.56.0`, `httpx==0.28.1`, `rapidfuzz==3.14.7`, `pytest==7.4.4`, `matplotlib==3.8.4`). Do not change versions or edit `ml/`.
4. **Node.js & Package Manager:** Node.js **`>= 22.12.0`** (or **`>= 20.19.0`** minimum required by `vite@8.4.0`).
   - Always invoke **`npm.cmd`** (`npm.cmd install`, `npm.cmd run lint`, `npm.cmd run build`) on Windows PowerShell to avoid `npm.ps1` execution-policy errors.

### Explicitly Retired Stale Assumptions (Do NOT Follow)

- **Retired — Python `3.11.x` & unpinned `requirements.txt` notes:** The provided ML container and lockfile run on Python **`3.12`** with pinned dependencies.
- **Retired — Node 20 LTS (`< 20.19.0`):** `vite@8.4.0` fails on older Node 20 builds; standardize on **`>= 22.12.0`** (or `>= 20.19.0`).
- **Retired — Host MySQL `3306`:** Never bind host port `3306` or install local Windows MySQL; always use **`3307:3306`**.
- **Retired — 2-Role Auth (`PREPARER` / `REVIEWER` only):** Deltrix v3 strictly enforces **4 roles** (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`) per [CONTRACTS.md](./CONTRACTS.md).

---

## 3. Setup Guide

Follow **[../../SETUP.md](../../SETUP.md)** (the single setup guide for cloning, creating `.env`, running `docker compose up -d --build --wait`, service addresses, rebuilding after edits, and team rules). Do not maintain duplicate setup instructions in this folder.

---

## 4. Flyway Migrations (`V1`–`V5` Provided; Next Is `V6`)

All 5 baseline Flyway migrations are **already provided** under `backend/src/main/resources/db/migration/` and validated by Hibernate (`spring.jpa.hibernate.ddl-auto=validate`):

| Version | File | Status & Contents |
|---|---|---|
| **`V1`** | `V1__init.sql` | **Provided** — 9 core tables (`users`, `clients`, `import_batches`, `source_records`, `reconciliation_runs`, `match_pairs`, `exceptions`, `case_events`, `settings`) |
| **`V2`** | `V2__seed_defaults.sql` | **Provided** — 5 `settings` keys, `Acme Retail Ltd`, `preparer@deltrix.local`, `reviewer@deltrix.local` |
| **`V3`** | `V3__import_errors_and_decision_note.sql` | **Provided** — `import_errors` (backticked `` `row_number` ``) and `match_pairs.decision_note` |
| **`V4`** | `V4__roles_active_and_model_choice.sql` | **Provided** — `users.active`, widened `reconciliation_runs.model_version` (`VARCHAR(80)`), `model_choice`, plus `admin@deltrix.local` & `manager@deltrix.local` |
| **`V5`** | `V5__run_unmatched_count.sql` | **Provided** — `reconciliation_runs.unmatched_count INT NULL` (exact `leftover books + leftover suppliers`, nullable fallback for pre-V5 runs) |
| **`V6+`** | Coordinate with `@anant` first | **Never edit `V1`–`V5`.** Any new schema change requires a new `V6__...` file approved by Gatekeeper Anant. |

---

## 5. Provided/Frozen Assets vs. Build-From-Scratch vs. Quarantined Files

### Build From Scratch (Do NOT Copy Finished v3 Application Code)

- `backend/src/main/java/com/deltrix/...` (all entities, repositories, services, controllers, security, config, and tests — only `BackendApplication.java` is provided).
- `frontend/src/...` (all API modules, hooks, components, routes, and 10 pages with `USE_MOCK = false` — only the empty runnable Vite `App.jsx` / `main.jsx` scaffold is provided).

### Provided & Frozen Baseline (Already in Repo)

| Category | Exact Paths |
|---|---|
| **Setup & Infra** | `SETUP.md` (sole setup guide), `docker-compose.yml` (4 services: `db`, `ml`, `backend`, `frontend`), `.env.example`, `.gitignore`, `.gitattributes`, `.dockerignore`, `scripts/reset-db.ps1`, `scripts/smoke-test.ps1` |
| **Backend Scaffold & Migrations** | `backend/Dockerfile`, `backend/.dockerignore`, `backend/pom.xml` (Java `17`, Spring Boot `3.5.16`), `backend/mvnw`, `backend/mvnw.cmd`, `backend/.mvn/`, `backend/src/main/java/com/deltrix/BackendApplication.java`, `backend/src/main/resources/application.properties`, `backend/src/main/resources/db/migration/V1`–`V5` |
| **Frontend Scaffold & Brand** | `frontend/Dockerfile`, `frontend/.dockerignore`, `frontend/nginx.conf`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.js`, `frontend/eslint.config.js`, `frontend/index.html`, `frontend/src/App.jsx`, `frontend/src/main.jsx`, `frontend/public/brand/deltrix-logo.png` |
| **Frozen ML Service (`Python 3.12`) & `20261213` Artifacts** | `ml/Dockerfile`, `ml/.dockerignore`, `ml/requirements.txt`, `ml/README.md`, `ml/scoring_service.py`, `ml/features.py`, `ml/features_v3.py`, `ml/assign_matches.py`, `ml/cause_classifier.py`, `ml/decision_zones.py`, `ml/group_detector.py`, `ml/gemini_copilot.py`, `ml/score_offline.py`, `ml/reference_matcher.py`, `ml/generate*.py`, `ml/config/cost_matrix.json`, `ml/tests/*`, and `ml/artifacts/v3/*20261213*`, `latest.json`, `benchmarks_v3.json` |
| **Synthetic Test Fixtures** | `sample-data/synthetic/books.csv`, `sample-data/synthetic/supplier.csv`, `sample-data/synthetic/answer_key.csv`, `sample-data/synthetic/README.md` |
| **This Rebuild Pack** | `docs/team-rebuild-pack/*` (`README.md`, `MASTERPLAN.md`, `CONTRACTS.md`, `SLICE-1-DB-AUTH.md`, `SLICE-2-INGESTION-RECON.md`, `SLICE-3-WORKFLOW-UI.md`, `SLICE-4-ML-GUARDRAILS.md`) |

### Exclude / Quarantine (Do NOT Copy or Reference)

| Quarantined Path(s) | Reason |
|---|---|
| `backend/starter/ImportController.java` | Obsolete unauthenticated snippet; conflicts with `com.deltrix.imports.ImportController`, `ImportService`, and `SecurityConfig` |
| `frontend/starter/Upload.jsx` | Obsolete unauthenticated starter snippet; superseded by `frontend/src/pages/UploadPage.jsx` |
| `docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md` | Obsolete starter-shell week-1 docs; superseded by `docs/team-rebuild-pack/*` and `STRUCTURE.md` |
| `docs/figures/*`, `docs/final-report-bundle/figures/*`, `docs/v3-verified/figures/*` | Duplicate evaluation PNG figure sets from earlier report builds |
| `docs/final-report-bundle/qa/live_e2e_report.json` | Point-in-time historical QA snapshot (contains machine-specific path); team generates fresh proof in PRs |
| `backend/ASSUMPTIONS.md`, `frontend/ASSUMPTIONS.md` | Stale early assumption notes (incorrectly mention `USE_MOCK = true`, 2-role auth, `3306`, or `50`-block batching; superseded by `CONTRACTS.md`) |
| `docs/data-dictionary.md`, `docs/evaluation.md`, `docs/final-draft.md`, `docs/blueprint/R4-V3-handoff.md` | Older pre-v3 / draft docs; superseded by `docs/team-rebuild-pack/CONTRACTS.md` |
| `ml/artifacts/v3/*20261210*` | Superseded Dec 10 artifacts (`latest.json` points to `20261213`) |
