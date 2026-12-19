# Deltrix v3 — Team Rebuild Handoff Pack

This directory (`docs/team-rebuild-pack/`) contains the finalized **4-way Vertical Cross-Stack Ownership** rebuild blueprint for the 4-person C-DAC student team to reconstruct **Deltrix v3** inside this org repository (~1 hour/weekday, **Dec 18, 2026 – Feb 1, 2027**), using **Docker Compose** (`mysql:8.0` on `3307:3306`) as the single canonical database/runtime foundation.

> **Personal Repo Protection:** Never work directly in or push to any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace. Work strictly inside the org repo branches (`main`, `anant/ml`, `karishma/database`, `neha/backend`, `yugal/frontend`).
> **Strict No-Code-From-v3 Rule:** Do **not** copy or paste v3 Java classes, React JSX/components, Python ML source code, or finished Flyway migration SQL files (`V1`–`V4`) into this repo. Every slice is built from scratch against [CONTRACTS.md](./CONTRACTS.md) and verified by CLI Binary Pass Gates.
> **Frozen ML & Gatekeeper Policy:** `anant/ml` and `ml/` remain frozen and locked under **Anant (Gatekeeper)** — teammates do **not** edit `ml/`. Slice branches merge into `main` via **weekend PRs** with mandatory CLI/UI proof attached.

---

## 1. Pack Index — 4-Way Vertical Cross-Stack Ownership

Each teammate owns an end-to-end **vertical domain slice** (Flyway tables -> Spring Boot services/controllers -> React pages):

| File | Owner / Branch | Vertical Scope (Tables · Backend · Frontend · Infra) |
|---|---|---|
| [CONTRACTS.md](./CONTRACTS.md) | Whole Team (`main`, verbatim) | Single Source of Truth: 10 tables, 6 enums, 4-role RBAC (`ADMIN`/`MANAGER`/`REVIEWER`/`PREPARER`), `BigDecimal`/`Decimal`, 5-field `ErrorResponse`, all REST endpoints, Java `<->` ML JSON contract, `USE_MOCK=false`, `3307:3306`, `.env.example` |
| [MASTERPLAN.md](./MASTERPLAN.md) | Whole Team (`main`) | Non-negotiable v3 rules, finalized Vertical Cross-Stack Ownership model, integration spine, non-overlapping Flyway numbering (`V1`–`V6`), cross-slice interface/stub boundaries (`classifyCauses`, `createCasesForReconciliation`, `processCarryOver`), Dec 18 – Feb 1 schedule, weekend PRs, 15-min blocker cutoff |
| [SLICE-1-DB-AUTH.md](./SLICE-1-DB-AUTH.md) | **Karishma** (`karishma/database`) | **Auth, Users, Clients, RBAC & Dashboard:** `V1`–`V2` (`users`, `clients` + seeds), `POST /api/auth/login`, `JwtAuthFilter`, `SecurityConfig`, `ErrorResponse`, `GlobalExceptionHandler`, `ClientController`, `AdminController` (`/api/admin/users`, `/api/users/options`), `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage` |
| [SLICE-2-INGESTION-RECON.md](./SLICE-2-INGESTION-RECON.md) | **Neha** (`neha/backend`) | **Ingestion & Reconciliation Core:** `V4`–`V5` (`import_batches`, `source_records`, `import_errors`, `reconciliation_runs`, `match_pairs`), `Normalizer`, `ImportService`, `ImportController`, `RuleMatcher`, `ReconciliationService`, `ReconciliationController`, `LiveMlClient` / `MlMatcherService` fallback, `UploadPage`, `ResultsPage` |
| [SLICE-3-WORKFLOW-UI.md](./SLICE-3-WORKFLOW-UI.md) | **Yugal** (`yugal/frontend`) | **Exceptions, Review, Carry-Over, Vendors & Import Errors:** `V6` (`exceptions`, `case_events`), `CaseService` (`@Version` `409`, state machine, SLA priority), `CarryOverService` (append-only `CLOSURE_PROPOSED`), `CaseController`, pair decision wiring (`POST /api/pairs/{id}/decision`), `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `ImportErrorsPage` |
| [SLICE-4-ML-GUARDRAILS.md](./SLICE-4-ML-GUARDRAILS.md) | **Anant** (`anant/ml` + Gatekeeper on `main`) | **Settings, Insights, AI Bridge & Frozen ML:** `V3` (`settings` + seed keys), `Settings*` (`Setting`, `SettingRepository`, `SettingsService`, `SettingsController`), `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, frozen `/ml/` (`:8000`, `20261213`), infra (`docker-compose.yml`, `.env.example`), `sample-data/`, `scripts/reset-db.ps1`, `scripts/smoke-test.ps1` |

---

## 2. Toolchain Standard & Retired Legacy Notes

### Authoritative Toolchain Versions

1. **Docker Desktop / Docker Compose v2:** `docker compose version`
   - MySQL `8.0` runs exclusively in Docker on host port **`3307:3306`** (`dbdata:/var/lib/mysql`).
2. **Java & Maven:** Java **`17`** (`java -version`).
   - Keep Java `17` and the repo's `backend/pom.xml` Spring Boot parent version (`3.5.16` in the v3 baseline; check `backend/pom.xml` directly once scaffolded/present). Invoke via `.\mvnw.cmd` on PowerShell.
3. **Python ML Virtualenv:** Python **`3.11.x`** (`python --version`).
   - **Mandatory Check Before `pip install`:** Inspect `ml/requirements.txt` directly (`Get-Content ml\requirements.txt`) and flag any doc-vs-lockfile version discrepancies to Gatekeeper Anant before installing.
   - *Current Audit Warning (`ml/requirements.txt`):* The current `ml/requirements.txt` lists **unpinned** packages (`pandas`, `numpy`, `scikit-learn`, `scipy`, `fastapi`, `uvicorn`, `rapidfuzz`, `joblib`, `pytest`) and omits `httpx`, whereas the frozen `20261213` `.joblib` artifacts require matching library versions (notably `scikit-learn==1.4.2`, `scipy==1.13.1`, `joblib==1.4.2`, `pandas==2.2.2`, `numpy==1.26.4`). Verify and reconcile `ml/requirements.txt` with Anant before creating the `.venv`.
4. **Node.js & Package Manager:** Node.js **`>= 22.12.0`** (or **`>= 20.19.0`** minimum required by `vite@8.4.0`).
   - Always invoke **`npm.cmd`** (`npm.cmd install`, `npm.cmd run lint`, `npm.cmd run build`) on Windows PowerShell to avoid `npm.ps1` execution-policy errors.

### Explicitly Retired Stale Assumptions (Do NOT Follow)

- **Retired — Node 20 LTS (`< 20.19.0`):** `vite@8.4.0` fails on older Node 20 builds; standardize on **`>= 22.12.0`** (or `>= 20.19.0`).
- **Retired — Host MySQL `3306`:** Never bind host port `3306` or install local Windows MySQL; always use **`3307:3306`**.
- **Retired — 2-Role Auth (`PREPARER` / `REVIEWER` only):** Deltrix v3 strictly enforces **4 roles** (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`) per [CONTRACTS.md](./CONTRACTS.md).

---

## 3. Quick-Start & Canonical Docker Compose Commands

> **Staged Prebuilt Asset Uploads (Anant Only):** To keep commit history clean without breaking any branch, Gatekeeper Anant (`anant/ml` -> `main`, see the Week-by-Week Staged Upload Plan in [SLICE-4-ML-GUARDRAILS.md](./SLICE-4-ML-GUARDRAILS.md)) stages his prebuilt files as needed each week: **Week 1** (`docker-compose.yml` `3307:3306`, `.env.example`, `scripts/reset-db.ps1`, `deltrix-logo.png`), **Week 2** (`sample-data/synthetic/*` + `V3` `settings`), **Week 3** (frozen `ml/` + `20261213` artifacts + `ml/tests/*` + pinned `ml/requirements.txt`), and **Week 4** (`scripts/smoke-test.ps1`).

1. **Create `.env` from `.env.example`** (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   # Edit .env: set strong DB_PASSWORD and JWT_SECRET (>= 32 chars)
   ```
2. **Start and verify Docker MySQL (`3307:3306`):**
   ```powershell
   # Start MySQL and wait until mysqladmin ping healthcheck passes
   docker compose up -d --wait

   # Check container status & port binding (expect 0.0.0.0:3307->3306/tcp, healthy)
   docker compose ps

   # Tail database logs
   docker compose logs -f db

   # Stop containers (preserves dbdata volume)
   docker compose down

   # CLEAN VOLUME RESET (destroys dbdata to test clean Flyway migrations from zero)
   docker compose down -v
   docker compose up -d --wait

   # Or drop/recreate local deltrix schema and apply Flyway migrations via Spring Boot:
   powershell -ExecutionPolicy Bypass -File scripts\reset-db.ps1
   ```

### Starting Application Services Against Docker `db`

```powershell
# Terminal 1 — Frozen ML Service (:8000, Python 3.11.x venv)
$env:DELTRIX_ARTIFACT_DIR = "ml\artifacts\v3"
python -m uvicorn ml.scoring_service:app --host 127.0.0.1 --port 8000

# Terminal 2 — Spring Boot Backend (:8080, Java 17)
cd backend
.\mvnw.cmd spring-boot:run

# Terminal 3 — React Vite Frontend (:5173, Node >= 22.12.0, USE_MOCK=false)
cd frontend
npm.cmd install
npm.cmd run dev
```

---

## 4. Non-Overlapping Flyway Migration Ownership (Build From Scratch)

Instead of copying finished `V1`–`V4` SQL scripts, each vertical owner writes their Flyway migrations **from scratch** to match the exact 10 tables, constraints, indexes, and seeds in [CONTRACTS.md](./CONTRACTS.md) Section 1 (`spring.jpa.hibernate.ddl-auto=validate`). Versions are strictly reserved so weekend PRs never collide on `main`:

| Reserved Versions | Owner / Slice | Tables & Seeds Created |
|---|---|---|
| **`V1` – `V2`** | **Karishma** (`karishma/database`) | `users` (with `active BOOLEAN NOT NULL DEFAULT TRUE`), `clients`, plus `Acme Retail Ltd` and the 4 seeded users (`admin`, `manager`, `reviewer`, `preparer` @ `deltrix.local`) |
| **`V3`** | **Anant** (`anant/ml` / `main`) | `settings` table and the 5 seeded keys (`match_tolerance`, `zone_accept`, `zone_reject`, `due_days_default`, `due_days_by_cause`) |
| **`V4` – `V5`** | **Neha** (`neha/backend`) | `import_batches`, `source_records`, `import_errors` (backticked `` `row_number` ``), `reconciliation_runs` (`model_version VARCHAR(80)`, `model_choice VARCHAR(60)`), `match_pairs` (`decision_note VARCHAR(500)`) |
| **`V6`** | **Yugal** (`yugal/frontend`) | `exceptions` (`version INT NOT NULL DEFAULT 0`, `ix_work`), `case_events` (append-only) |
| **`V7+`** | Gatekeeper-assigned only | Never edit a merged `V*` file; request the next monotonic `V7__...` slot from `@anant` before opening a follow-up schema PR |

---

## 5. Frozen Assets vs. Build-From-Scratch vs. Quarantined Files

### Build From Scratch (Do NOT Copy Finished v3 Code)

- `backend/` (Maven `pom.xml` with Java 17 + repo Spring Boot parent `3.5.16`, Flyway `V1`–`V6` SQL, entities, services, controllers, tests) — authored cleanly per [CONTRACTS.md](./CONTRACTS.md) and `SLICE-1`..`SLICE-4`.
- `frontend/` (Vite + React 18 app, `USE_MOCK = false`, 10 vertical pages + shared layout/API client) — authored cleanly per [CONTRACTS.md](./CONTRACTS.md) and `SLICE-1`..`SLICE-4`.

### Frozen ML, Infra & Fixtures Baseline (Managed by Gatekeeper Anant)

| Category | Exact Paths |
|---|---|
| **This Rebuild Pack** | `docs/team-rebuild-pack/*` (`README.md`, `MASTERPLAN.md`, `CONTRACTS.md`, `SLICE-1-DB-AUTH.md`, `SLICE-2-INGESTION-RECON.md`, `SLICE-3-WORKFLOW-UI.md`, `SLICE-4-ML-GUARDRAILS.md`) |
| **Infra & Env Baseline** | `docker-compose.yml` (`3307:3306`), `.env.example`, `.gitignore`, `scripts/reset-db.ps1`, `scripts/smoke-test.ps1` |
| **Synthetic Test Fixtures** | `sample-data/synthetic/books.csv`, `sample-data/synthetic/supplier.csv`, `sample-data/synthetic/answer_key.csv`, `sample-data/synthetic/README.md` |
| **Frozen ML Service & `20261213` Artifacts** | `ml/` runtime scripts (`scoring_service.py`, `features.py`, `features_v3.py`, `assign_matches.py`, `cause_classifier.py`, `decision_zones.py`, `group_detector.py`, `gemini_copilot.py`, `score_offline.py`, `requirements.txt`, `tests/*`) and `ml/artifacts/v3/*20261213*`, `latest.json`, `benchmarks_v3.json` |
| **Brand Asset** | `frontend/public/brand/deltrix-logo.png` |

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
