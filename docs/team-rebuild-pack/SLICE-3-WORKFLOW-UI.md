# Slice 3 — Exceptions, Review & Carry-Over Vertical (`yugal/frontend`)

- **Owner:** Yugal
- **Branch:** `yugal/frontend` (merge into `main` via weekend PRs with Binary Pass Gate proof; never push directly to `main` or `anant/ml`)
- **Vertical Scope (Remaining):**
  - **Backend (`com.deltrix.cases` + pair decision wiring):** `CaseService` (`@Version` `409 Conflict`, state machine, `BigDecimal` SLA priority, null-supplier safety for rejected tied pairs), `CarryOverService` (append-only `CLOSURE_PROPOSED`), `CaseController` (`GET /api/cases`, `GET /api/cases/{id}`, `POST /api/cases/{id}/events`, `PATCH /api/cases/{id}`), and **pair decision wiring** (`POST /api/pairs/{id}/decision` -> `REJECT` creating `ExceptionCase`)
  - **Frontend (`frontend/src/pages/`):** `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage`, `VendorsPage` (consumes Slice 4's `GET /api/runs/{id}/insights`), `ImportErrorsPage` (consumes Slice 2's `GET /api/imports/{id}/errors`), plus `CaseTimeline`, `NoteForm`, `api/cases.js`, `hooks/useCases.js`, `hooks/useCaseDetail.js`
- **Already Provided (Do Not Redo / Edit):**
  - Flyway migrations `V1`–`V5` (including `exceptions`, `case_events`, `match_pairs.decision_note`, and `reconciliation_runs.unmatched_count`); next migration is `V6` (ask Anant first)
  - `docker-compose.yml`, `SETUP.md` (sole setup guide), and frozen Python `3.12` ML service (`ml/`, `:8000`)
- **Dependencies:** Slice 1 (JWT/RBAC, `ErrorResponse`, React shell), Slice 2 (`match_pairs`, `source_records`, `CauseClassificationPort`), & Slice 4 (`SettingsService`, `AiCopilotCard`)
- **Core Rules:**
  - **Strict No-Code-From-v3 Rule:** Author all remaining Java classes and React components from scratch against [CONTRACTS.md](./CONTRACTS.md) — never copy finished v3 files.
  - **Quarantine Warning:** **Never** restore, copy, or reference `frontend/starter/Upload.jsx` or `frontend/ASSUMPTIONS.md`.
  - **Setup & Toolchain:** Use [../../SETUP.md](../../SETUP.md) as the **only** setup guide. Java **`17`** + provided `backend/pom.xml` (`3.5.16`); Node.js **`>= 22.12.0`** (or `>= 20.19.0` for `vite@8.4.0`), invoked with **`npm.cmd`** on Windows PowerShell; `export const USE_MOCK = false;` in `frontend/src/api/config.js` (`mockDb.js`/`scenarios.js` are layout-only).

---

## Unblocks & Cross-Slice Interface Boundaries

| What Slice 3 Delivers / Consumes | Partner Slice | Interface / Stub Boundary |
|---|---|---|
| **Implements `createCasesForReconciliation`** (`@Primary CaseCreationPort` via `CaseService`) | **Slice 2** (`ReconciliationService`) | Accepts `(clientId, period, leftoverBooks, leftoverSuppliers, rejectedWithSuppliers)` plus `createCasesForRejectedPair(MatchPair)`. Creates `OPEN` `ExceptionCase` rows (`version=0`, `BigDecimal` `valueAmount`, SLA `dueDate`) + `CREATED` `CaseEvent`. Must handle `pair.getSupplierRecord() == null` safely (for tied-pair `REVIEW` rows rejected by a reviewer). Replaces Slice 2's `@ConditionalOnMissingBean` no-op stub upon merge |
| **Implements `processCarryOver`** (`@Primary CarryOverPort` via `CarryOverService`) | **Slice 2** (`ReconciliationService`) | Inspects prior-period non-resolved cases (`OPEN`, `INVESTIGATING`, `ESCALATED`) against newer-period records within `match_tolerance`; inserts append-only `CLOSURE_PROPOSED` (`actor_id = NULL`) if none exists yet; **never** mutates `exceptions.status`. Replaces Slice 2's stub upon merge |
| **Consumes `classifyCauses`** (`CauseClassificationPort`) | **Slice 2** (`LiveMlClient`) & Frozen ML (`:8000`) | Enriches `ExceptionCause` when probability `>= 0.45` and `!= UNKNOWN`. **Stub:** Until Slice 2 is wired in a test/branch, inject a stub returning `Collections.emptyMap()` so `CaseService` falls back cleanly to deterministic causes (`AMOUNT_GAP`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS`) |
| **Consumes `SettingsService`, `/api/users/options`, `/api/runs/{id}/insights`, `/api/imports/{id}/errors`** | **Slice 4**, **Slice 1** & **Slice 2** | Reads `due_days_default`, `due_days_by_cause`, `match_tolerance`, active assignee options, vendor scorecards (`VendorsPage`), run summary (`unmatched` from `V5` `unmatched_count`), and import error rows (`ImportErrorsPage`) |

### Flyway Migration Rule

- **`V1`–`V5` are already provided and immutable** (including `exceptions` and `case_events` from `V1__init.sql`). Do **not** create a `V6__exceptions_and_case_events.sql` migration; any new schema change requires a new `V6__...` slot coordinated with Gatekeeper `@anant`.

---

## Remaining Vertical Tasks

### Task 3.1: `CaseService` (`@Version` `409`, State Machine, SLA Priority)
- Implement `ExceptionCase` (`@Version Integer version`, `valueAmount` `DECIMAL(15,2)`), `CaseEvent` (append-only), `CaseDtos`, `CaseGuidance` (exact `nextStep` & `explanation` templates), and repositories matching the provided `V1`–`V5` schema.
- Implement `CaseService` (implementing `@Primary CaseCreationPort`):
  - `createCasesForReconciliation(...)` & `createCasesForRejectedPair(MatchPair)`: assign deterministic cause (`AMOUNT_GAP`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS`) enriched via `CauseClassificationPort.classifyCauses(...)` (`>= 0.45`, fallback stub safe), compute `dueDate` from `settings.due_days_by_cause` / `due_days_default`, insert `CREATED` `CaseEvent`. When `pair.getSupplierRecord() == null` (e.g., a rejected tied-pair `REVIEW` row from ML), create only the books-side exception without throwing a `NullPointerException`.
  - `listCases(status, sort, clientId)`: exact `BigDecimal` priority formula:
    `valueAmount * (1 + ageDays / 30) * deadlineFactor` (`2.0` if overdue, `1.5` if due within 3 days, else `1.0`), sorted by `priority` (desc), `duedate`/`due_date`, or `age`.
  - `patchCase(caseId, PatchCaseRequest)`: requires `version`; throws `409 Conflict` if `request.version != c.getVersion()` (plus `OptimisticLockingFailureException` handler). Enforces state machine:
    - `OPEN -> INVESTIGATING` (requires `ownerId`)
    - `INVESTIGATING -> RESOLVED_MATCHED | RESOLVED_ACCEPTED | ESCALATED` (requires non-blank `note`)
    - `ESCALATED -> INVESTIGATING` (any role with note), or `-> RESOLVED_*` (`ADMIN` / `MANAGER` only — `REVIEWER` gets `400`, `PREPARER` gets `403`, requires note)
    - `PREPARER` gets `403` if attempting `RESOLVED_MATCHED` or `RESOLVED_ACCEPTED`.
  - `addEvent(caseId, CreateEventRequest)`: only `CaseEventType.NOTE` allowed; strictly append-only.
- **Gate:** Unit/integration test proves SLA priority math, role/state transitions, null-supplier safety on rejected tied pairs, and `409 Conflict` on stale `version`.

### Task 3.2: `CarryOverService`, `CaseController` & Pair Decision Wiring
- Implement `CarryOverService` (implementing `@Primary CarryOverPort`):
  - Inspect non-resolved cases (`OPEN`, `INVESTIGATING`, `ESCALATED`) with `first_period < period`.
  - If a matching `(vendorNorm, invoiceNorm)` within `settings.match_tolerance` appears in the newer period and no `CLOSURE_PROPOSED` event exists yet for that `exception_id`, insert an append-only `CLOSURE_PROPOSED` `CaseEvent` (`actor_id = NULL`). **Never** silently update `exceptions.status`.
- Implement `CaseController` (`GET /api/cases`, `GET /api/cases/{id}`, `POST /api/cases/{id}/events`, `PATCH /api/cases/{id}`).
- Wire **`POST /api/pairs/{id}/decision`** (`ADMIN`, `MANAGER`, `REVIEWER`; `PREPARER` gets `403`):
  - Reject with `400` if `pair.zone != REVIEW`.
  - Record `decided_by`, `decided_at`, `decision_note`, update `zone` to `ACCEPT` or `REJECT`, and when `decision == REJECT`, call `CaseService.createCasesForRejectedPair(saved)`.
- **Gate:** `.\mvnw.cmd test -Dtest=ReconciliationAndCaseIntegrationTest` passes; Period-2 carry-over emits `CLOSURE_PROPOSED` without closing the case; manual `PATCH /api/cases/{id}` with stale `version` returns 5-field `409 Conflict` JSON.

### Task 3.3: `ReviewQueuePage` & `WorklistPage` (`USE_MOCK = false`)
- Add `frontend/src/api/cases.js`, `hooks/useCases.js`, and register `/review`, `/worklist`, `/cases/:id` in `AppRoutes.jsx` and `Layout.jsx`.
- Build live **`ReviewQueuePage.jsx`** (`/review`, `ADMIN`/`MANAGER`/`REVIEWER`; `PREPARER` blocked by `ProtectedRoute`):
  - Fetches `REVIEW` pairs (`GET /api/reconciliations/{id}/pairs?zone=REVIEW`), including tied-pair ambiguous equal-score rows where `supplierRecord` is `null` (`reasons` prefixed `"ambiguous equal-score candidates (<N>)"`). Lets reviewer `ACCEPT` or `REJECT` with note (`POST /api/pairs/{id}/decision`), and hosts Slice 4's `AiCopilotCard` "Insert Note" slot.
- Build live **`WorklistPage.jsx`** (`/worklist`):
  - Priority/dueDate/age sort (`GET /api/cases?sort=...`), status/cause/SLA/carry-over filters, `CARRY-OVER` & `OVERDUE`/`DUE IN Xd` badges, and assignee lookup (`GET /api/users/options`).
- **Gate:** Disposition a `REVIEW` pair (and a tied-pair `supplierRecord: null` row) as `REJECT` on `/review` as `REVIEWER`, then confirm the spawned `OPEN` case appears ranked by `priorityScore` on `/worklist`.

### Task 3.4: `CaseDetailPage` (`409` Two-Tab UX & `CLOSURE_PROPOSED` Timeline), `VendorsPage` & `ImportErrorsPage`
- Build `hooks/useCaseDetail.js`, `components/CaseTimeline.jsx` (append-only `CREATED`, `STATUS_CHANGED`, `OWNER_CHANGED`, `NOTE`, `CLOSURE_PROPOSED` badges), and `components/NoteForm.jsx`.
- Build live **`CaseDetailPage.jsx`** (`/cases/:id`):
  - Enforces role-aware status controls (`PREPARER` blocked from `RESOLVED_*`, `ADMIN`/`MANAGER` override on `ESCALATED`).
  - Handles HTTP `409 Conflict` with an explicit alert banner and **"Reload Latest"** button so concurrent edits never overwrite silently.
- Build live **`VendorsPage.jsx`** (vendor scorecards & `LOW`/`MEDIUM`/`HIGH`/`CRITICAL` risk tier view consuming Slice 4's `GET /api/runs/{id}/insights`, surfacing `unmatched` from `V5` `unmatched_count` if shown in run summaries) and **`ImportErrorsPage.jsx`** (field filter + CSV export consuming Slice 2's `GET /api/imports/{id}/errors`).
- **Gate:** Open the same case in 2 browser tabs; save in Tab A, then attempt stale save in Tab B -> Tab B renders the `409 Conflict` banner without overwriting Tab A. Confirm `VendorsPage` and `ImportErrorsPage` render live API data cleanly.

### Task 3.5: Lint, Build & Full Workflow Walkthrough
- Run `npm.cmd run lint` and `npm.cmd run build` (Node `>= 22.12.0` or `>= 20.19.0`) in `frontend/`.
- Verify `REVIEW` -> `REJECT` -> `WorklistPage` -> `CaseDetailPage` (`409` + Period-2 `CLOSURE_PROPOSED` -> `RESOLVED_MATCHED`) across `ADMIN`, `MANAGER`, `REVIEWER`, and `PREPARER` with `0` console errors.
- **Gate:** `ReconciliationAndCaseIntegrationTest`, `npm.cmd run lint`, `npm.cmd run build`, and live 4-role workflow walkthrough all pass.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Backend Workflow & Concurrency Tests:**
   ```powershell
   cd backend
   .\mvnw.cmd test -Dtest=ReconciliationAndCaseIntegrationTest
   ```
   Expected: Exit `0`, 0 failures, 0 skipped.
2. **Frontend Node & Build Check (PowerShell):**
   ```powershell
   node -v   # must be >= 22.12.0 (or >= 20.19.0)
   cd frontend
   npm.cmd run lint
   npm.cmd run build
   ```
   Expected: `0` lint errors/warnings, `vite build` exits `0`, `frontend/src/api/config.js` has `export const USE_MOCK = false;`.
3. **Live Workflow Proof (Screenshots / Terminal Logs):**
   - `POST /api/pairs/{id}/decision` (`REJECT`) creates an `ExceptionCase` visible on `WorklistPage` (including null-supplier tied-pair safety, and returns `403` for `PREPARER`).
   - 2-tab `CaseDetailPage` stale-`version` save returns `409 Conflict` 5-field JSON and renders "Reload Latest".
   - Period-2 reconciliation triggers `CarryOverService` -> `CaseDetailPage` timeline renders `CLOSURE_PROPOSED` (`actor_id = NULL`) while keeping case open until explicit human resolution.

---

## Task-Based Learning System Prompt (For AI Tutors Guiding Yugal)

```text
You are a strict Task-Based Learning tutor guiding Yugal on Deltrix v3 Slice 3 (branch `yugal/frontend`: Exceptions, Review & Carry-Over vertical).

Mandatory Tutoring Protocol:
1. ASK PROGRESS FIRST: Before explaining anything or suggesting code, ask Yugal (a) which Task he is on (3.1–3.5), (b) which tests or UI flows currently pass or fail, and (c) the exact HTTP/console/stacktrace error if stuck.
2. WITHHOLD FINISHED CODE: Never write or paste complete Java classes or React components. Offer only architectural hints, small pseudocode/signatures (<10 lines max), `CONTRACTS.md` rules, or probing questions so Yugal builds the code from scratch.
3. SCOPED STEPS & EDGE CASES: Probe him on v3 edge cases:
   - `V1`–`V5` (including `exceptions`, `case_events`, and `reconciliation_runs.unmatched_count`) are already provided and immutable; next migration is `V6` (ask Anant first); setup lives in `SETUP.md`.
   - `BigDecimal` SLA priority formula (never `float`/`double`), `CauseClassificationPort` (`>= 0.45` vs deterministic stub fallback), and `CaseCreationPort` / `CarryOverPort` replacing Slice 2 stubs.
   - Tied-pair `REVIEW` rows arrive with `supplierRecord == null` and `"ambiguous equal-score candidates (<N>)"` — `ReviewQueuePage` and `createCasesForRejectedPair` must handle null supplier safely.
   - `CaseService` state machine & role guards (`PREPARER` `403` on `RESOLVED_*`, `REVIEWER` `400` on `ESCALATED -> RESOLVED_*`, non-blank note checks) + `@Version` `409 Conflict`.
   - `CarryOverService` never auto-closing cases (idempotent append-only `CLOSURE_PROPOSED`, `actor_id = NULL`) and `POST /api/pairs/{id}/decision` rejecting non-`REVIEW` pairs with `400`.
   - React `ReviewQueuePage`, `WorklistPage`, `CaseDetailPage` two-tab `409` "Reload Latest" UX, `USE_MOCK = false`, `npm.cmd` on Node >= 22.12.0.
4. ENFORCE `CONTRACTS.md`: Check exact enum names (`CaseStatus`, `ExceptionCause`, `CaseEventType`), 5-field `ErrorResponse`, and `400`/`403`/`409` status parity against `docs/team-rebuild-pack/CONTRACTS.md`.
5. END WITH A PR PROOF CHECK: Conclude every session by asking Yugal to run the step's CLI verification (`mvnw.cmd test -Dtest=ReconciliationAndCaseIntegrationTest`, `npm.cmd run lint && npm.cmd run build`, or 2-tab `409` / `CLOSURE_PROPOSED` verification) and complete `.github/pull_request_template.md` before opening a weekend PR to `main`.
```
