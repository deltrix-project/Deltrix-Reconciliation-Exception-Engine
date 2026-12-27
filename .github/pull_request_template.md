## Summary & Source Branch

<!-- Weekend PRs into `main` only; `anant/ml` is frozen and owned solely by Gatekeeper Anant. -->

- **Target Branch:** `main`
- **Source Branch (select one):**
  - [ ] `karishma/database` — Slice 1: Auth, Users, Clients, RBAC & Dashboard (auth/admin API, `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage`; uses provided `V1`–`V5`)
  - [ ] `neha/backend` — Slice 2: Ingestion & Reconciliation Core (`Normalizer`, `RuleMatcher`, `LiveMlClient`/`RULES_ONLY`, `unmatched_count`, tied-pair `REVIEW`, `UploadPage`, `ResultsPage`)
  - [ ] `yugal/frontend` — Slice 3: Exceptions, Review, Carry-Over, Vendors & Import Errors (`CaseService` `409`, `CarryOverService`, pair decision wiring, `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `ImportErrorsPage`)
  - [ ] `anant/ml` — Slice 4: Settings, Insights, AI Bridge & Frozen ML (`Settings*`, `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, `:8000` frozen Python `3.12` ML — Anant only)

**What this PR delivers (and which phase/wave gate it satisfies):**
-

---

## Proof-Required Gate (Mandatory — No Merge Without Evidence)

> Paste terminal output (`exit 0`, `curl` / `Invoke-RestMethod` JSON, `mvnw.cmd test`, `pytest`, `npm.cmd run build`) or attach live UI screenshots proving this PR's Binary Pass Gate.

```text
# Paste command + output here
```

---

## Contract & Arithmetic Verification (`docs/team-rebuild-pack/CONTRACTS.md`)

- [ ] Schema, DTOs, endpoints, enums, and 4-role RBAC (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER`) match `CONTRACTS.md` verbatim.
- [ ] All error responses use the 5-field `ErrorResponse` envelope (`timestamp`, `status`, `error`, `message`, `path`).
- [ ] Monetary values, tolerances, variances, and scores use `BigDecimal` (Java) / `Decimal` (Python) — zero `float`/`double`.
- [ ] Full Docker Compose stack runs cleanly (`docker compose up -d --build --wait` per `SETUP.md`; `db` on `3307:3306`, `ml` `8000`, `backend` `8080`, `frontend` `5173:80`).
- [ ] Provided Flyway migrations `V1`–`V5` are untouched; any new schema change is a new `V6+` file approved by `@anant` and passes `ddl-auto=validate`.
- [ ] Frontend keeps `export const USE_MOCK = false;` in `frontend/src/api/config.js` and passes `npm.cmd run lint` + `npm.cmd run build` on Node `>= 22.12.0` (or `>= 20.19.0`).
- [ ] Frozen Python `3.12` ML service (`:8000`) and `ml/artifacts/v3/*20261213*` remain untouched (no teammate edits to `ml/` or `anant/ml`).

---

## Quarantine & Repo Hygiene Check

- [ ] Confirmed **NO** re-introduction of quarantined files:
  - `backend/starter/ImportController.java`
  - `frontend/starter/Upload.jsx`
  - `docs/api.md`, `docs/decisions.md`, `docs/week1-tasks.md`
  - `backend/ASSUMPTIONS.md`, `frontend/ASSUMPTIONS.md`
  - `docs/figures/`, `docs/final-report-bundle/figures/`, `docs/v3-verified/figures/`
  - `docs/final-report-bundle/qa/live_e2e_report.json`
  - `ml/artifacts/v3/*20261210*`
- [ ] Confirmed **NO** commits or changes were made to any personal `v3-hardened` / `ui-brand-polish` repo or archive outside this org checkout.
- [ ] Ready for Gatekeeper (`@anant`) weekend review (15-min blocker cutoff respected if blocked).
