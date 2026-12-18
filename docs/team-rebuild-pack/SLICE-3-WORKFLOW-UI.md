# Slice 3 — Case Workflow, Carry-Over & React 18 UI (`yugal/frontend`)

- **Owner:** Yugal
- **Branch:** `yugal/frontend` (merge into `main` via weekend PRs with Binary Pass Gate proof; never push directly to `main` or `anant/ml`)
- **Budget:** ~30–32 hours total (1 hour/weekday, Dec 18, 2026 – Feb 1, 2027)
- **Primary Packages:** `com.deltrix.cases`, `frontend/src/*`
- **Depends On:** Slice 1 (JWT auth, 4-role RBAC, `ErrorResponse`, `clients`, `settings`, `users`) and Slice 2 (imports, reconciliations, pairs, insights, ML info)
- **Quarantine Warning:** **Never** restore, copy, or use `frontend/starter/Upload.jsx` or `frontend/ASSUMPTIONS.md`. The real page is `frontend/src/pages/UploadPage.jsx`.
- **Hard Environment Rules:**
  - **Node 22 Required:** `vite@8.4.0` (`package.json`) fails on Node 20 (`<20.19.0`). Install and verify Node `>=22.12.0` (`node -v`).
  - **PowerShell `npm.cmd`:** On Windows PowerShell with execution policy restrictions, invoke `npm.cmd install`, `npm.cmd run lint`, and `npm.cmd run build` instead of `npm` (`npm.ps1`).
  - **No Mock-Only "Done":** `frontend/src/api/config.js` must keep `USE_MOCK = false`. `mockDb.js` / `scenarios.js` are layout-only.

---

## Unblocks

| What Slice 3 Delivers | Who It Unblocks |
|---|---|
| `CaseService`, `CarryOverService`, `CaseController` (`@Version` `409 Conflict` + `CLOSURE_PROPOSED`) | **Slice 2** (`ReconciliationService` hooks) & **Slice 4** (`smoke-test.ps1` worklist step) |
| All 10 React pages wired to live `:8080` APIs with 4-role UI gating | Full team end-to-end demo & Feb 1 viva walkthrough |

---

## Day-by-Day Execution Plan

### Days 1–6 (Task 3.1): `CaseService`, Optimistic Locking (`409`) & `CarryOverService`
- Implement `ExceptionCase` (`@Version Integer version`, `valueAmount` `DECIMAL(15,2)`), `CaseEvent` (append-only), `CaseGuidance` (exact `nextStep` & `explanation` templates).
- Implement `CaseService.java`:
  - `createCasesForReconciliation(...)`: assigns `AMOUNT_GAP`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS` (or ML-enriched cause via `liveMlClient.classifyCauses` when `>= 0.45`), sets SLA `dueDate` from `due_days_by_cause` / `due_days_default`, creates `CREATED` `CaseEvent`.
  - `listCases(status, sort, clientId)`: exact `BigDecimal` priority formula:
    `valueAmount * (1 + ageDays / 30) * deadlineFactor` (`2.0` if overdue, `1.5` if due within 3 days, else `1.0`), sorted by `priority` (desc), `duedate`/`due_date`, or `age`.
  - `patchCase(caseId, PatchCaseRequest)`: requires `version`; returns `409 Conflict` if `request.version != c.getVersion()` (or on JPA `OptimisticLockingFailureException`). Enforces state machine:
    - `OPEN -> INVESTIGATING` (requires `ownerId`)
    - `INVESTIGATING -> RESOLVED_MATCHED | RESOLVED_ACCEPTED | ESCALATED` (requires non-blank `note`)
    - `ESCALATED -> INVESTIGATING` (any role with note), or `-> RESOLVED_*` (`ADMIN` / `MANAGER` only, with note)
    - `PREPARER` gets `403` if attempting `RESOLVED_MATCHED` or `RESOLVED_ACCEPTED`.
  - `addEvent(caseId, CreateEventRequest)`: only `CaseEventType.NOTE` allowed; append-only.
- Implement `CarryOverService.processCarryOver(...)`: inspects non-resolved cases from earlier periods; if matching `(vendorNorm, invoiceNorm)` within `match_tolerance` appears in the newer period and no `CLOSURE_PROPOSED` event exists yet for that case, inserts an append-only `CLOSURE_PROPOSED` `CaseEvent` (`actor_id = NULL`). **Never** silently closes the case.
- Implement `CaseController` (`GET /api/cases`, `GET /api/cases/{id}`, `POST /api/cases/{id}/events`, `PATCH /api/cases/{id}`).
- **Day 6 Gate:** `ReconciliationAndCaseIntegrationTest` passes; manual `PATCH /api/cases/{id}` with stale `version` returns `409 Conflict` 5-field JSON envelope.

### Days 7–14 (Task 3.2): React 18 Foundation, Auth, Layout Shell, Upload & Import Errors
- Scaffold `frontend/` (`react@18.3.1`, `react-router-dom@7.18.7`, `axios@1.22.0`, `vite@8.4.0`, `eslint@10.15.0`) using **Node 22**.
- Configure `frontend/src/api/config.js` (`USE_MOCK = false`, `API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8080'`) and `client.js` (Bearer token header, `401` -> `/login` redirect, 5-field `normalizeApiError`).
- Copy `public/brand/deltrix-logo.png`, `index.html` (loads `Plus Jakarta Sans` and `JetBrains Mono` Google Fonts, `data-theme="dark"`), `index.css` (`[data-theme="dark"]` & `[data-theme="light"]` CSS tokens, `:root` base font), and `App.css` (`.glass-card`, `.glass-panel`, `.mesh-bg`, `.table-wrap`, `.data-table`).
- Build `Layout.jsx` (topbar with `deltrix-logo.png`, role-aware nav links, `Ctrl+K` `CommandBarModal`, `ML: ACTIVE` / `RULES-ONLY` status pill opening `ModelCardModal`, `/actuator/health` dot, dark/light theme toggle, user badge + Sign out) and `ProtectedRoute.jsx`.
- Wire live pages:
  1. `LoginPage.jsx` (form + 4-role 1-click demo buttons calling `POST /api/auth/login`)
  2. `UploadPage.jsx` (Books/Supplier CSV dropzones with client-side SHA-256 preview, 3-model selector, `ThresholdSettingsPanel`, recent batches from `GET /api/imports`)
  3. `ImportErrorsPage.jsx` (`GET /api/imports/{id}/errors`, field filter + CSV export).
- **Day 14 Gate:** Log in as `preparer@deltrix.local`, upload `sample-data/synthetic/books.csv` + `supplier.csv`, trigger reconciliation, and verify bad CSV errors render on `/imports/:id/errors`.

### Days 15–22 (Task 3.3): Results, Evidence Drawer, Review Queue, Dashboard & Vendors
- Wire live pages:
  4. `ResultsPage.jsx` (`/results`, `/results/:id`): 4 tabs (`ACCEPT`, `REVIEW`, `REJECT`, `UNMATCHED`), pagination (`PAGE_SIZE = 100`), `DegradedBanner` when `modelVersion` includes `rules-only`, Threshold Simulator (`PUT /api/settings` for `ADMIN`/`MANAGER`), `EvidencePanel` side drawer (Books vs Supplier cards, `CONTRADICTION OVERRIDE` pill/banner, 4 signal cards, top feature contributions, `AiCopilotCard` calling `POST /api/ai/analyze`).
  5. `ReviewQueuePage.jsx` (`/review`, `ADMIN`/`MANAGER`/`REVIEWER`): `ACCEPT`/`REJECT` disposition via `POST /api/pairs/{id}/decision` + `AiCopilotCard` "Insert Note".
  6. `DashboardPage.jsx` (`/dashboard`): KPI tiles, `ZoneDonutChart`, anomaly drilldowns (`duplicateInvoices`, `highValueOutliers`, `weekendPostings`, `offCyclePostings`, `contradictionOverrides`) from `GET /api/runs/{id}/insights`.
  7. `VendorsPage.jsx` (`/vendors`): supplier reliability scorecards (`reliabilityScore` 0–100, `riskTier`) from `GET /api/runs/{id}/insights`.
- **Day 22 Gate:** Stop ML service `:8000`, run a reconciliation from `UploadPage`, open `ResultsPage`, and verify the amber **`RULES-ONLY FALLBACK`** `DegradedBanner` renders cleanly and `EvidencePanel` shows rule signals.

### Days 23–28 (Task 3.4): Worklist, Case Detail (`409` Handling) & Admin Users
- Wire remaining live pages:
  8. `WorklistPage.jsx` (`/worklist`): priority/dueDate/age sort, status/cause/SLA/carry-over filters, `CARRY-OVER` & `OVERDUE`/`DUE IN Xd` badges from `GET /api/cases` + `GET /api/users/options`.
  9. `CaseDetailPage.jsx` (`/cases/:id`): `CaseTimeline` (append-only `CREATED`, `STATUS_CHANGED`, `OWNER_CHANGED`, `NOTE`, `CLOSURE_PROPOSED`), `NoteForm`, status transition form enforcing role rules (`PREPARER` blocked from `RESOLVED_*`, `ADMIN`/`MANAGER` override on `ESCALATED`), and explicit `409 Conflict` alert + "Reload Latest" button when another tab updated the case.
  10. `AdminUsersPage.jsx` (`/admin/users`, `ADMIN` only): list, create (`201`/`409`), role dropdown, active toggle (`PATCH /api/admin/users/{id}`).
- **Day 28 Gate:** Open the same case in 2 browser tabs; update in Tab A, then attempt update in Tab B -> Tab B shows `409 Conflict` message without overwriting Tab A's change.

### Days 29–32: Lint, Build & Role-by-Role Live UI Verification
- Run `npm.cmd run lint` and `npm.cmd run build` (Node 22) in `frontend/`.
- Walk all 10 routes across `ADMIN`, `MANAGER`, `REVIEWER`, and `PREPARER`, verifying `ProtectedRoute` 403 cards (e.g., `PREPARER` visiting `/review` or `/admin/users`; `REVIEWER` visiting `/upload`).
- Verify dark & light theme toggles, matte data tables (`.table-wrap` / `.data-table`), `deltrix-logo.png`, and `0` uncaught browser console errors.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Node & Build Check (PowerShell):**
   ```powershell
   node -v   # must be >= 22.12.0 (or >= 20.19.0)
   cd frontend
   npm.cmd run lint
   npm.cmd run build
   ```
   Expected: `0` lint errors/warnings, `vite build` succeeds cleanly.
2. **`USE_MOCK` Check:**
   `frontend/src/api/config.js` literally has `export const USE_MOCK = false;`.
3. **Live Browser Walkthrough Screenshots / Logs:**
   - All 10 routes load against live `:8080` + `:3307` (`LoginPage`, `DashboardPage`, `UploadPage`, `ImportErrorsPage`, `ResultsPage`, `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage`, `AdminUsersPage`).
   - 2-tab `CaseDetailPage` stale-version save produces HTTP `409` banner.
   - `ResultsPage` for a `RULES_ONLY` run displays `DegradedBanner` (`RULES-ONLY FALLBACK`).
   - `CaseDetailPage` timeline renders `CLOSURE_PROPOSED` event after period-2 carry-over reconciliation.
