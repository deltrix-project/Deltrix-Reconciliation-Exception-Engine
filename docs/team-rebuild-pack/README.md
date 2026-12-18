# Deltrix v3 — Team Rebuild Handoff Pack

This directory (`docs/team-rebuild-pack/`) contains the complete, contract-verified rebuild blueprint for the 4-person C-DAC student team to reconstruct **Deltrix v3** inside this team repository (~1 hour/weekday, **Dec 18, 2026 – Feb 1, 2027**), using **Docker Compose** as the single canonical database/runtime foundation.

> **Personal Repo Protection:** Never work directly in or push to any personal `v3-hardened` / `ui-brand-polish` repo or zip outside this workspace. Work strictly inside the org repo branches (`main`, `anant/ml`, `karishma/database`, `neha/backend`, `yugal/frontend`).
> **Branch & Gatekeeper Policy:** `anant/ml` is frozen and locked by **Anant (Gatekeeper)** — teammates do **not** edit `ml/`. Slice branches merge into `main` via **weekend PRs** with mandatory proof attached.

---

## 1. Pack Index

| File | Owner / Branch | Contents |
|---|---|---|
| [MASTERPLAN.md](./MASTERPLAN.md) | Whole Team (`main`) | 7 non-negotiable rules, Role-Based vs Rotational Micro-Touch vote block, integration spine, branch/seam ownership, Dec 18 – Feb 1 calendar, weekend PRs, proof-required gates, 15-min blocker cutoff, two-strike freeze |
| [CONTRACTS.md](./CONTRACTS.md) | Whole Team (`main`) | Single Source of Truth: Flyway `V1`–`V4` tables, 6 enums, 4-role RBAC matrix, `BigDecimal`/`Decimal` rules, 5-field `ErrorResponse` envelope, all REST endpoints, Java `<->` ML JSON contract, `USE_MOCK=false`, Docker Compose (`3307:3306`) & `.env.example` |
| [SLICE-1-DB-AUTH.md](./SLICE-1-DB-AUTH.md) | Karishma (`karishma/database`) | Docker MySQL (`3307:3306`), Flyway `V1`–`V4`, JWT auth, 4-role `SecurityConfig`, `AdminController`, clean volume reset gate |
| [SLICE-2-INGESTION-RECON.md](./SLICE-2-INGESTION-RECON.md) | Neha (`neha/backend`) | `Normalizer`, `ImportService` (SHA-256 + `import_errors`), `RuleMatcher`, `ReconciliationService`, `LiveMlClient`, `InsightsService` |
| [SLICE-3-WORKFLOW-UI.md](./SLICE-3-WORKFLOW-UI.md) | Yugal (`yugal/frontend`) | `CaseService` (`@Version` `409`), `CarryOverService` (`CLOSURE_PROPOSED`), all 10 React 18 pages (`USE_MOCK = false`, Node 22 + `npm.cmd`) |
| [SLICE-4-ML-GUARDRAILS.md](./SLICE-4-ML-GUARDRAILS.md) | Anant — Gatekeeper (`anant/ml`, frozen) | Frozen FastAPI `:8000` setup, `20261213` artifacts, contradiction guardrails, `smoke-test.ps1` (`ML_LIVE` + `RULES_ONLY` fallback), model card metrics & viva prep |

---

## 2. Quick-Start: Bootstrapping the Separate Team Repository

1. **Create a new empty Git repo** for the team (outside the personal repo) and initialize `main` + branch protection (PR review required, no direct push to `main`).
2. **Copy the frozen files** listed in Section 4 into the new repo.
3. **Create `.env` from `.env.example`** (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   # Edit .env: set strong DB_PASSWORD and JWT_SECRET (>= 32 chars)
   ```
4. **Verify Prerequisites:**
   - Docker Desktop / Docker Compose v2 (`docker compose version`)
   - Java `17` (`java -version`)
   - Python `3.11+` (`python --version`) with `ml/requirements.txt` (`scikit-learn==1.4.2`)
   - Node.js **`>= 22.12.0`** (or `>= 20.19.0`; `vite@8.4.0` fails on Node 20.x `< 20.19.0`). On PowerShell use `npm.cmd`.

---

## 3. Canonical Docker Compose Commands

MySQL 8.0 runs **exclusively** in Docker Compose on host port **`3307:3306`** (avoiding local Windows MySQL collisions on `3306`) with named volume `dbdata:/var/lib/mysql`.

```powershell
# Start MySQL and wait until mysqladmin ping healthcheck passes
docker compose up -d --wait

# Check container status & port binding (expect 0.0.0.0:3307->3306/tcp, healthy)
docker compose ps

# Tail database logs
docker compose logs -f db

# Stop containers (preserves dbdata volume)
docker compose down

# CLEAN VOLUME RESET (destroys dbdata to test clean Flyway V1-V4 from zero)
docker compose down -v
docker compose up -d --wait

# Or drop/recreate local deltrix schema and run Flyway V1-V4 via Spring Boot:
powershell -ExecutionPolicy Bypass -File scripts\reset-db.ps1
```

### Starting Application Services Against Docker `db`

```powershell
# Terminal 1 — Frozen ML Service (:8000)
$env:DELTRIX_ARTIFACT_DIR = "ml\artifacts\v3"
python -m uvicorn ml.scoring_service:app --host 127.0.0.1 --port 8000

# Terminal 2 — Spring Boot Backend (:8080)
cd backend
.\mvnw.cmd spring-boot:run

# Terminal 3 — React Vite Frontend (:5173)
cd frontend
npm.cmd install
npm.cmd run dev
```

---

## 4. Exact Files to Copy vs. Exclude / Quarantine

### Copy Verbatim into the Team Repo

| Category | Exact Paths to Copy |
|---|---|
| **This Rebuild Pack** | `docs/team-rebuild-pack/*` (`README.md`, `MASTERPLAN.md`, `CONTRACTS.md`, `SLICE-1-DB-AUTH.md`, `SLICE-2-INGESTION-RECON.md`, `SLICE-3-WORKFLOW-UI.md`, `SLICE-4-ML-GUARDRAILS.md`) |
| **Infra & Env Baseline** | `docker-compose.yml`, `.env.example`, `.gitignore`, `scripts/reset-db.ps1`, `scripts/smoke-test.ps1` |
| **Flyway Migrations (`V1`–`V4`)** | `backend/src/main/resources/db/migration/V1__init.sql`<br>`backend/src/main/resources/db/migration/V2__seed_defaults.sql`<br>`backend/src/main/resources/db/migration/V3__import_errors_and_decision_note.sql`<br>`backend/src/main/resources/db/migration/V4__roles_active_and_model_choice.sql` |
| **Synthetic Test Fixtures** | `sample-data/synthetic/books.csv`<br>`sample-data/synthetic/supplier.csv`<br>`sample-data/synthetic/answer_key.csv`<br>`sample-data/synthetic/README.md` |
| **Frozen ML Service & v3 Artifacts** | `ml/__init__.py`, `ml/scoring_service.py`, `ml/features.py`, `ml/features_v3.py`, `ml/assign_matches.py`, `ml/cause_classifier.py`, `ml/decision_zones.py`, `ml/group_detector.py`, `ml/gemini_copilot.py`, `ml/score_offline.py`, `ml/requirements.txt`, `ml/tests/*`<br>`ml/artifacts/v3/latest.json`, `ml/artifacts/v3/benchmarks_v3.json`, `ml/artifacts/v3/scorer-v3-hgb-20261213.joblib`, `ml/artifacts/v3/scorer-v3-hgb-20261213_metadata.json`, `ml/artifacts/v3/scorer-v3-rf-20261213.joblib`, `ml/artifacts/v3/scorer-v3-rf-20261213_metadata.json`, `ml/artifacts/v3/scorer-v3-logreg-20261213.joblib`, `ml/artifacts/v3/scorer-v3-logreg-20261213_metadata.json`, `ml/artifacts/v3/cause-v3-20261213.joblib`, `ml/artifacts/v3/cause-v3-20261213_metadata.json` |
| **Brand Asset** | `frontend/public/brand/deltrix-logo.png` |

### Exclude / Quarantine (Do NOT Copy into Team Repo)

| Quarantined Path(s) | Reason |
|---|---|
| `backend/starter/ImportController.java` | Obsolete unauthenticated snippet; removed from `main` baseline; conflicts with `com.deltrix.imports.ImportController`, `ImportService`, and `SecurityConfig` |
| `frontend/starter/Upload.jsx` | Obsolete unauthenticated starter snippet; removed from `main` baseline; superseded by `frontend/src/pages/UploadPage.jsx` |
| `docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md` | Obsolete starter-shell week-1 docs; removed from `main` baseline; superseded by `docs/team-rebuild-pack/*` and `STRUCTURE.md` |
| `docs/figures/*`<br>`docs/final-report-bundle/figures/*`<br>`docs/v3-verified/figures/*` | Duplicate evaluation PNG figure sets from earlier report builds |
| `docs/final-report-bundle/qa/live_e2e_report.json` | Point-in-time historical QA snapshot (contains machine-specific `F:\Deltrix-ML-v2\...` path); team generates fresh proof in PRs |
| `backend/ASSUMPTIONS.md`<br>`frontend/ASSUMPTIONS.md` | Stale R1/R3 assumption notes (incorrectly mention `USE_MOCK = true`, 2-role auth, and `50`-block batching; superseded by `CONTRACTS.md`) |
| `docs/data-dictionary.md`, `docs/evaluation.md`, `docs/final-draft.md`, `docs/blueprint/R4-V3-handoff.md` | Older pre-v3 / draft docs; superseded by `docs/team-rebuild-pack/CONTRACTS.md` |
| `ml/artifacts/v3/*20261210*` | Superseded Dec 10 artifacts (`latest.json` points to `20261213`) |
