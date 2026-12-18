# Deltrix v3 — Canonical Contracts (Single Source of Truth)

> Every table, column, enum, endpoint, JSON field, error body, ML payload, port, and environment variable in this file is extracted directly from the working Deltrix v3 codebase. Do not rename, omit, or invent fields.

---

## 1. Database Schema & Flyway Migrations (`V1`–`V4`)

Migrations live under `backend/src/main/resources/db/migration/` and are validated at startup by Hibernate (`spring.jpa.hibernate.ddl-auto=validate`).

### Migration History

| Migration | File | Purpose |
|---|---|---|
| `V1` | `V1__init.sql` | Creates the 9 core tables (`users`, `clients`, `import_batches`, `source_records`, `reconciliation_runs`, `match_pairs`, `exceptions`, `case_events`, `settings`). |
| `V2` | `V2__seed_defaults.sql` | Seeds 5 `settings` keys, 1 sample client (`Acme Retail Ltd`), and 2 dev users (`preparer@deltrix.local`, `reviewer@deltrix.local`). |
| `V3` | `V3__import_errors_and_decision_note.sql` | Creates `import_errors` (note: `` `row_number` `` is backtick-quoted because `ROW_NUMBER` is a MySQL 8.0 reserved keyword) and adds `match_pairs.decision_note VARCHAR(500) NULL`. |
| `V4` | `V4__roles_active_and_model_choice.sql` | Adds `users.active BOOLEAN NOT NULL DEFAULT TRUE`, widens `reconciliation_runs.model_version` to `VARCHAR(80)`, adds `reconciliation_runs.model_choice VARCHAR(60) NULL`, and seeds `admin@deltrix.local` (`ADMIN`) and `manager@deltrix.local` (`MANAGER`). |

### Tables, Key Columns, Indexes & Constraints (10 Application Tables)

1. **`users`** (`com.deltrix.security.User`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `email VARCHAR(160) NOT NULL UNIQUE`
   - `password_hash VARCHAR(100) NOT NULL` (BCrypt)
   - `role VARCHAR(20) NOT NULL` (`UserRole`)
   - `active BOOLEAN NOT NULL DEFAULT TRUE` (V4)
2. **`clients`** (`com.deltrix.common.Client`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `name VARCHAR(120) NOT NULL`
3. **`import_batches`** (`com.deltrix.imports.ImportBatch`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `client_id BIGINT NOT NULL` (FK -> `clients.id`)
   - `source VARCHAR(10) NOT NULL` (`BOOKS` | `SUPPLIER`)
   - `period CHAR(7) NOT NULL` (`YYYY-MM`)
   - `file_sha256 CHAR(64) NOT NULL`
   - `row_count INT NOT NULL`, `error_count INT NOT NULL`
   - `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
   - Constraint: `UNIQUE KEY uq_batch (client_id, source, period, file_sha256)`
4. **`source_records`** (`com.deltrix.imports.SourceRecord`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `batch_id BIGINT NOT NULL` (FK -> `import_batches.id`)
   - `row_id INT NOT NULL` (CSV `id` column)
   - `vendor_raw VARCHAR(60) NOT NULL`, `vendor_norm VARCHAR(60) NOT NULL`
   - `invoice_raw VARCHAR(60) NOT NULL`, `invoice_norm VARCHAR(60) NOT NULL`
   - `invoice_date DATE NOT NULL`, `amount DECIMAL(15,2) NOT NULL`
   - Constraints/Indexes: `UNIQUE KEY uq_row (batch_id, row_id)`, `KEY ix_match (vendor_norm, invoice_norm)`
5. **`import_errors`** (`com.deltrix.imports.ImportError`, V3)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `batch_id BIGINT NOT NULL` (FK -> `import_batches.id`)
   - `` `row_number` INT NOT NULL `` (1-based file line number including header: `record.getRecordNumber() + 1`)
   - `field_name VARCHAR(40) NOT NULL`, `message VARCHAR(300) NOT NULL`
   - Index: `KEY ix_import_errors_batch (batch_id)`
6. **`reconciliation_runs`** (`com.deltrix.matching.ReconciliationRun`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `client_id BIGINT NOT NULL` (FK -> `clients.id`)
   - `period CHAR(7) NOT NULL`
   - `mode VARCHAR(12) NOT NULL` (`ML_LIVE`, `MODEL`, or `RULES_ONLY`)
   - `model_version VARCHAR(80) NULL` (V4 widened from 40)
   - `model_choice VARCHAR(60) NULL` (V4)
   - `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
7. **`match_pairs`** (`com.deltrix.matching.MatchPair`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `run_id BIGINT NOT NULL` (FK -> `reconciliation_runs.id`)
   - `books_record_id BIGINT NOT NULL` (FK -> `source_records.id`)
   - `supplier_record_id BIGINT NULL` (FK -> `source_records.id`; `NULL` for unmatched books rows)
   - `score DECIMAL(5,4) NULL`, `zone VARCHAR(10) NOT NULL` (`MatchZone`)
   - `reasons VARCHAR(400)`, `signals JSON`
   - `decided_by BIGINT NULL` (unconstrained user id), `decided_at TIMESTAMP NULL`
   - `decision_note VARCHAR(500) NULL` (V3)
8. **`exceptions`** (`com.deltrix.cases.ExceptionCase`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `client_id BIGINT NOT NULL` (FK -> `clients.id`)
   - `first_period CHAR(7) NOT NULL`, `cause VARCHAR(30) NOT NULL` (`ExceptionCause`)
   - `value_amount DECIMAL(15,2) NOT NULL`, `status VARCHAR(20) NOT NULL` (`CaseStatus`)
   - `owner_id BIGINT NULL` (FK -> `users.id`), `due_date DATE NULL`
   - `record_id BIGINT NOT NULL` (FK -> `source_records.id`)
   - `version INT NOT NULL DEFAULT 0` (`@Version` optimistic lock)
   - Index: `KEY ix_work (client_id, status, due_date)`
9. **`case_events`** (`com.deltrix.cases.CaseEvent`)
   - `id BIGINT AUTO_INCREMENT PRIMARY KEY`
   - `exception_id BIGINT NOT NULL` (FK -> `exceptions.id`)
   - `event_type VARCHAR(20) NOT NULL` (`CaseEventType`)
   - `actor_id BIGINT NULL` (unconstrained user id), `note VARCHAR(500)`
   - `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
10. **`settings`** (`com.deltrix.common.Setting`)
    - `setting_key VARCHAR(60) PRIMARY KEY`, `setting_value VARCHAR(200) NOT NULL`
    - Seeded keys (`V2`): `match_tolerance` (`1.00`), `zone_accept` (`0.90`), `zone_reject` (`0.30`), `due_days_default` (`7`), `due_days_by_cause` (`{"ID_TYPO":2,"MISSING_IN_SUPPLIER_DATA":7,"MISSING_IN_BOOKS":3,"AMOUNT_GAP":5}`).

### Canonical Java Enums (`com.deltrix.common.*`)

| Enum | Values |
|---|---|
| `UserRole` | `ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER` |
| `Source` | `BOOKS`, `SUPPLIER` |
| `MatchZone` | `ACCEPT`, `REVIEW`, `REJECT` |
| `CaseStatus` | `OPEN`, `INVESTIGATING`, `RESOLVED_MATCHED`, `RESOLVED_ACCEPTED`, `ESCALATED` |
| `ExceptionCause` | `FORMAT`, `ROUNDING`, `ID_TYPO`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS`, `AMOUNT_GAP`, `DUPLICATE`, `TIMING`, `UNKNOWN` |
| `CaseEventType` | `CREATED`, `STATUS_CHANGED`, `NOTE`, `OWNER_CHANGED`, `CLOSURE_PROPOSED` |

---

## 2. Authentication, RBAC Matrix & Error Envelopes

### Seeded Demo Accounts (`V2` + `V4`)

All 4 accounts use password **`deltrix-dev-2026`** (BCrypt-hashed in SQL):

| Email | Role | Active | Source Migration |
|---|---|---|---|
| `admin@deltrix.local` | `ADMIN` | `true` | `V4__roles_active_and_model_choice.sql` |
| `manager@deltrix.local` | `MANAGER` | `true` | `V4__roles_active_and_model_choice.sql` |
| `reviewer@deltrix.local` | `REVIEWER` | `true` | `V2__seed_defaults.sql` |
| `preparer@deltrix.local` | `PREPARER` | `true` | `V2__seed_defaults.sql` |

### JWT Configuration (`JwtService.java`, `JwtAuthFilter.java`)
- Algorithm: **HS256** (`JWT_SECRET` >= 32 UTF-8 bytes; enforced on startup by `DeltrixProperties.validate()`).
- Expiration: **8 hours** (`deltrix.jwt.expiration-hours=8`).
- Claims: `sub` = email, `userId` = `Long`, `role` = `UserRole.name()`.
- Every request checks `User.isActive()` in DB via `JwtAuthFilter`; deactivated users cannot authenticate (`403` on login, cleared `SecurityContext` -> `401` on API calls).

### RBAC Matrix (`SecurityConfig.java`, `@PreAuthorize`, `CaseService.java`)

| Capability / Route | `ADMIN` | `MANAGER` | `REVIEWER` | `PREPARER` |
|---|---|---|---|---|
| `POST /api/auth/login`, `GET /actuator/health` | Public | Public | Public | Public |
| `GET /api/clients`, `/api/settings`, `/api/ml/info`, `/api/users/options` | Yes | Yes | Yes | Yes |
| `GET /api/imports`, `/api/imports/{id}/errors` | Yes | Yes | Yes | Yes |
| `POST /api/imports` | Yes | Yes | **403** | Yes |
| `POST /api/reconciliations` | Yes | Yes | **403** | Yes |
| `GET /api/reconciliations`, `.../pairs`, `/api/runs/{id}/insights` | Yes | Yes | Yes | Yes |
| `POST /api/pairs/{id}/decision` | Yes | Yes | Yes | **403** |
| `GET /api/cases`, `GET /api/cases/{id}`, `POST /api/cases/{id}/events` | Yes | Yes | Yes | Yes |
| `PATCH /api/cases/{id}` (`OPEN -> INVESTIGATING`, `-> ESCALATED`, owner change) | Yes | Yes | Yes | Yes |
| `PATCH /api/cases/{id}` (`-> RESOLVED_MATCHED` / `RESOLVED_ACCEPTED`) | Yes | Yes | Yes | **403** |
| `PATCH /api/cases/{id}` (`ESCALATED -> RESOLVED_*` override) | Yes | Yes | **400** | **403** |
| `POST /api/ai/analyze` | Yes | Yes | Yes | Yes |
| `PUT /api/settings` | Yes | Yes | **403** | **403** |
| `/api/admin/**` (`GET/POST/PATCH/PUT /api/admin/users`) | Yes | **403** | **403** | **403** |

### Standard Error Envelope (`ErrorResponse.java`, `GlobalExceptionHandler.java`)

Every Spring Boot error returns this exact 5-field JSON object:

```json
{
  "timestamp": "2026-12-18T10:15:30.123Z",
  "status": 409,
  "error": "Conflict",
  "message": "Case was modified by another user; please refresh and try again",
  "path": "/api/cases/12"
}
```

| HTTP Status | Trigger in Spring Boot vs ML FastAPI |
|---|---|
| **`400 Bad Request`** | Spring Boot validation failures (`MethodArgumentNotValidException`, `ApiException.badRequest`, bad CSV headers/types, invalid period/source, missing transition note, `PATCH` missing `version`, `POST /api/pairs/{id}/decision` on non-`REVIEW` pair). **Contract note:** Spring Boot uses `400`, not `422`, for request/CSV validation. |
| **`401 Unauthorized`** | Missing/expired/invalid Bearer JWT (`SecurityConfig` `authenticationEntryPoint`) or wrong login email/password (`AuthService`). |
| **`403 Forbidden`** | Role denied (`SecurityConfig` `accessDeniedHandler` / `@PreAuthorize`), `PREPARER` attempting `RESOLVED_*`, or deactivated user logging in (`AuthService`). |
| **`404 Not Found`** | Missing client, batch, run, pair, case, user, or route (`ApiException.notFound`). |
| **`409 Conflict`** | Stale `version` on `PATCH /api/cases/{id}` (`ApiException.conflict` or `OptimisticLockingFailureException`), or duplicate email on `POST /api/admin/users`. |
| **`422 Unprocessable Entity`** | Returned by **Python FastAPI** (`ml/scoring_service.py`) on unknown `modelChoice`, invalid `zoneAccept`/`zoneReject` order, or Pydantic schema validation errors. |

---

## 3. REST API Contract (Spring Boot `:8080`)

### Auth, Health, Clients & Settings

| Method & Path | Roles | Request | Response |
|---|---|---|---|
| `GET /actuator/health` | Public | — | `{"status":"UP"}` |
| `POST /api/auth/login` | Public | `{"email","password"}` | `{"token":"<jwt>","role":"PREPARER"}` |
| `GET /api/clients` | Authenticated | — | `[{"id":1,"name":"Acme Retail Ltd"}]` |
| `GET /api/settings` | Authenticated | — | `{"matchTolerance":1.00,"zoneAccept":0.90,"zoneReject":0.30,"dueDaysDefault":7,"dueDaysByCause":{...}}` |
| `PUT /api/settings` | `ADMIN`, `MANAGER` | `{"matchTolerance","zoneAccept","zoneReject","dueDaysDefault"}` (`@JsonAlias` snake_case supported) | Same `SettingsPayload` |

### CSV Imports & Import Errors (`ImportController.java`)

| Method & Path | Roles | Request | Response |
|---|---|---|---|
| `GET /api/imports?clientId=` | Authenticated | Optional `clientId` | `[{"importId","clientId","source","period","fileSha256","rowCount","validRows","errorCount","createdAt"}]` |
| `POST /api/imports` | `ADMIN`, `MANAGER`, `PREPARER` | `multipart/form-data`: `file`, `source` (`BOOKS`\|`SUPPLIER`), `clientId`, `period` (`YYYY-MM`) | `{"importId","rowCount","validRows","errorCount","duplicate"}` |
| `GET /api/imports/{id}/errors` | Authenticated | Path `id` | `[{"rowNumber","field","message"}]` |

- Required CSV headers (case-insensitive): `id, vendor, invoice, date, amount`.
- `Normalizer` rules: `id` unique integer per file; `vendor` <= 60 chars, trimmed uppercase; `invoice` <= 60 chars, uppercase alphanumeric only; `date` strict `uuuu-MM-dd`; `amount` strictly `> 0`, `<= 2` decimals, no scientific notation, `<= 9999999999999.99`.

### Reconciliations, Pairs, Decisions & Insights (`ReconciliationController.java`)

| Method & Path | Roles | Request | Response |
|---|---|---|---|
| `GET /api/reconciliations?clientId=` | Authenticated | Optional `clientId` | `[{"reconciliationId","clientId","clientName","period","mode","modelVersion","modelChoice","createdAt","accepted","review","rejected","unmatched"}]` |
| `POST /api/reconciliations` | `ADMIN`, `MANAGER`, `PREPARER` | `{"clientId","period","modelChoice"?}` (`@JsonAlias("modelId")`) | `{"reconciliationId","accepted","review","rejected","unmatched","mode","modelVersion","modelChoice"}` |
| `GET /api/reconciliations/{id}/pairs?zone=` | Authenticated | Optional `zone`: `ACCEPT` \| `REVIEW` \| `REJECT` \| `UNMATCHED` | `[{"pairId","booksRecord":{id,vendor,invoice,date,amount},"supplierRecord":{...}\|null,"score","zone","reasons","signals","modelVersion"}]` |
| `POST /api/pairs/{id}/decision` | `ADMIN`, `MANAGER`, `REVIEWER` | `{"decision":"ACCEPT"\|"REJECT","note"?}` | Updated `PairItem` (if `REJECT`, auto-creates `ExceptionCase` rows for books/supplier) |
| `GET /api/runs/{id}/insights` | Authenticated | Path `id` | `{"runSummary":{...},"anomalies":{"duplicateInvoices","highValueOutliers","weekendPostings","offCyclePostings","contradictionOverrides"},"vendorScorecards":[...]}` |

- Note on `zone=REJECT` vs `zone=UNMATCHED`: DB stores unmatched books rows in `match_pairs` with `supplier_record_id = NULL` and `zone = 'REJECT'`. `GET /pairs?zone=REJECT` returns only rows with `supplier_record_id IS NOT NULL`; `GET /pairs?zone=UNMATCHED` returns rows with `supplier_record_id IS NULL`.

### Cases & Events (`CaseController.java`)

| Method & Path | Roles | Request | Response |
|---|---|---|---|
| `GET /api/cases?status=&sort=&clientId=` | Authenticated | `sort`: `priority` (default) \| `duedate` (`due_date`) \| `age` | `[{"caseId","vendor","invoice","valueAmount","ageDays","status","dueDate","ownerId","cause","nextStep","priorityScore"}]` |
| `GET /api/cases/{id}` | Authenticated | Path `id` | `{"caseId","clientId","firstPeriod","vendor","invoice","valueAmount","ageDays","status","dueDate","ownerId","cause","nextStep","explanation","version","priorityScore","record":{id,vendor,invoice,date,amount},"events":[{"id","eventType","actorId","note","createdAt"}]}` |
| `POST /api/cases/{id}/events` | Authenticated | `{"type":"NOTE","note":"..."}` (only `NOTE` allowed) | `{"id","eventType","actorId","note","createdAt"}` |
| `PATCH /api/cases/{id}` | Authenticated (`PREPARER` cannot resolve) | `{"status"?,"ownerId"?,"version":<int>,"note"?}` (`version` required!) | Full `CaseDetailResponse` with incremented `version` and appended `OWNER_CHANGED` / `STATUS_CHANGED` events |

### ML Info, AI Copilot & Admin Users (`MlController.java`, `AdminController.java`)

| Method & Path | Roles | Request | Response |
|---|---|---|---|
| `GET /api/ml/info` | Authenticated | — | Proxies Python `GET /model-info` + adds `online`, `status` (`ACTIVE`\|`RULES_ONLY_FALLBACK`), `mode`, `serviceUrl`, `activeSettings` |
| `POST /api/ai/analyze` | Authenticated | `{"pairId"?,"caseId"?,"booksRecord"?,"supplierRecord"?,"score"?,"zone"?,"reasons"?,"signals"?}` | `{"diagnosis","recommended_action","suggested_note","vendor_email_draft","mode","contradiction_detected"}` |
| `GET /api/admin/users` | `ADMIN` | — | `[{"id","email","role","active"}]` |
| `POST /api/admin/users` | `ADMIN` | `{"email","password","role","active"?}` | `201 Created` `{"id","email","role","active"}` |
| `PATCH /api/admin/users/{id}` & `PUT /api/admin/users/{id}` | `ADMIN` | `{"role"?,"active"?,"password"?}` | Updated `UserSummary` (cannot self-deactivate or strip own `ADMIN`) |
| `GET /api/users/options` | Authenticated | — | `[{"id","email","role"}]` (active users only, for case assignee dropdown) |

---

## 4. Java `<->` Python ML Contract (`LiveMlClient` -> `ml/scoring_service.py`)

Base URL: `ML_SERVICE_URL=http://localhost:8000` (timeout `ML_TIMEOUT_MS=30000`, bumped to `60000` ms read timeout in `LiveMlClient` when `books.size() > 1000`).

### Endpoints

1. **`GET /health`**
   - Returns `200`: `{"status":"ok"|"degraded","modelLoaded":true,"modelVersion":"scorer-v3-hgb-20261213","model_version":"scorer-v3-hgb-20261213","modelType":"...","artifactsReady":true,"artifacts":{...}}`.
2. **`GET /model-info`**
   - Returns `ModelInfo` (`modelVersion`, `modelType`, `defaultModelId`: `"hist_gradient_boosting"`, `availableModels` list of 3 models, `features` (38 v3 features), `zoneAccept`, `zoneReject`, `precision`, `recall`, `f1`, `falseAcceptRate`, `validationMetrics`, `testMetrics`, `featureImportances`, `featureSetVersion`: `"v3"`).
3. **`POST /score-and-assign`**
   - **Batching (`LiveMlClient`):** Single `"ALL"` block if `books <= 100 && suppliers <= 100`; otherwise vendor-bucketed by 2-char prefix (+ numeric suffix if present), subdivided at `1500` records per side, chunked to max `250` blocks / `10,000` records per HTTP call (up to 4 parallel threads; Python FastAPI caps at `15,000` total records and `5,000` per block side).
   - **Request JSON:**
     ```json
     {
       "blocks": [
         {
           "blockId": "ALL",
           "books": [{"id":"1","vendor":"VND-101","invoice":"INV/1001","date":"2026-11-05","amount":"1000.00"}],
           "suppliers": [{"id":"10","vendor":"VND-101","invoice":"INV-1001","date":"2026-11-05","amount":"1000.00"}]
         }
       ],
       "zoneAccept": 0.90,
       "zoneReject": 0.30,
       "modelChoice": "hist_gradient_boosting"
     }
     ```
     (`modelChoice` options: `hist_gradient_boosting` | `random_forest` | `logistic_regression`, plus aliases `hgb`, `rf`, `logreg`, `lr`.)
   - **Response JSON:**
     ```json
     {
       "modelVersion": "scorer-v3-hgb-20261213",
       "modelId": "hist_gradient_boosting",
       "zoneAccept": 0.9,
       "zoneReject": 0.3,
       "results": [
         {
           "blockId": "ALL",
           "booksId": "1",
           "supplierId": "10",
           "score": 0.9998,
           "zone": "ACCEPT",
           "contributions": [{"feature":"...","value":1.0,"contribution":0.12}],
           "featureSignals": {
             "invoiceSimilarity": 1.0,
             "invoiceExact": true,
             "amountGap": 0.0,
             "amountGapFraction": 0.0,
             "dateGapDays": 0,
             "vendorMatch": "EXACT",
             "samePeriod": true,
             "contradictionTriggered": false,
             "contradictionReason": null
           },
           "reasons": "Exact normalized invoice match; exact vendor; exact amount; same date",
           "modelVersion": "scorer-v3-hgb-20261213"
         }
       ]
     }
     ```
   - **Contradiction Guardrail (`_evaluate_contradiction_v3`):** High-scoring `ACCEPT` candidates are downgraded to `REVIEW` with `contradictionTriggered=true` and `CONTRADICTION_WARNING` if any of these fire:
     1. Not `vendor_exact`, not `vendor_alias_like`, and `vendor_token_set_ratio < 0.70`
     2. `inv_damerau_sim < 0.55` (unless OCR-exact, digits-exact, or suffix-match)
     3. `date_gap_days > 35` (unless `date_day_month_swap`)
     4. `amount_gap_fraction > 0.35` (unless `tax_variant_indicator`)
     5. `credit_note_sign_match` is false.
   - **Graceful Fallback (`MlMatcherService.java`):** If `LiveMlClient` throws (offline, timeout, 5xx, invalid JSON), `MlMatcherService` checks `OfflineMlLoader` (`ML_SCORES_FILE`) and otherwise runs `RuleMatcher` (`ExactMatchPass` -> `ToleranceMatchPass` -> `TypoMatchPass`), returning `mode = "RULES_ONLY"`, `modelVersion = "rules-only"`, `score = null`.
4. **`POST /classify-causes`**
   - Java chunks up to `2,000` items; Python caps at `5,000`.
   - `LiveMlClient.classifyCauses` ignores predictions with `probability < 0.45` or `UNKNOWN`, preserving deterministic fallback causes (`AMOUNT_GAP`, `MISSING_IN_SUPPLIER_DATA`, `MISSING_IN_BOOKS`).
5. **`POST /ai-assist/analyze`**
   - `AiAssistService` enriches `pairId` or `caseId` from MySQL first (grounding all numbers/dates) before calling FastAPI; if FastAPI is offline, `AiAssistService.buildFallbackAnalysis` returns `mode = "RULES_FALLBACK_COPILOT"`.

---

## 5. Docker Compose, Ports, `.env.example` & Synthetic Fixtures

### Canonical `docker-compose.yml` Baseline (from Repo Root)

```yaml
services:
  db:
    image: mysql:8.0
    command: --default-authentication-plugin=mysql_native_password
    environment:
      MYSQL_ROOT_PASSWORD: ${DB_PASSWORD}
      MYSQL_DATABASE: deltrix
    ports: ["3307:3306"]
    volumes: [dbdata:/var/lib/mysql]
    healthcheck:
      test:
        [
          "CMD-SHELL",
          'mysqladmin ping -h 127.0.0.1 -u root -p"$$MYSQL_ROOT_PASSWORD" --silent',
        ]
      interval: 5s
      timeout: 5s
      retries: 12
      start_period: 20s
volumes:
  dbdata:
```

> **Why host port `3307`?** Host `3307` maps to container `3306` so Docker MySQL never collides with a local Windows MySQL installation on `3306`. Keep `3307:3306` across `.env`, `application.properties`, `application-test.properties`, and `docker-compose.yml`.
> If the team later adds `ml`, `backend`, and `frontend` services to `docker-compose.yml`, keep `db` on `3307:3306` (`db` hostname `db:3306` inside the Compose network) and expose `8000`, `8080`, and `5173`.

### Service Port Map

| Service | Host Port | Container / Internal Port | Health / Entry |
|---|---|---|---|
| MySQL 8.0 (`db`) | `3307` | `3306` | `mysqladmin ping` |
| ML FastAPI (`ml`) | `8000` | `8000` | `GET /health` |
| Spring Boot (`backend`) | `8080` | `8080` | `GET /actuator/health` |
| React Vite (`frontend`) | `5173` | `5173` (preview `4173`) | `http://localhost:5173` |

### `.env.example` (Never Commit Real Secrets to `.env`)

```dotenv
DB_USER=root
DB_PASSWORD=change-me
DB_URL=jdbc:mysql://localhost:3307/deltrix?rewriteBatchedStatements=true
JWT_SECRET=change-me-use-a-long-random-secret-at-least-32-chars
ML_SERVICE_URL=http://localhost:8000
ML_TIMEOUT_MS=30000
ML_SCORES_FILE=
MATCH_TOLERANCE=1.00
ZONE_ACCEPT=0.90
ZONE_REJECT=0.30
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
```

### Synthetic Fixtures to Copy (`sample-data/synthetic/`)
- `sample-data/synthetic/books.csv`
- `sample-data/synthetic/supplier.csv`
- `sample-data/synthetic/answer_key.csv`
- `sample-data/synthetic/README.md` (covers `clean`, `format_variant`, `rounding`, `date_shift`, `typo_invoice`, `amount_gap`, `lookalike`, `missing_supplier`, `supplier_only`, `duplicate_supplier`)

---

## 6. Frontend Runtime & Arithmetic Contracts

- **Live API Mode Only (`USE_MOCK = false`):** `frontend/src/api/config.js` must export `export const USE_MOCK = false;` and `API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8080'`. `frontend/src/mocks/` is for layout prototyping only and is never shipped active on `main`.
- **Node & Package Manager:** Requires Node.js `>= 22.12.0` (or `>= 20.19.0`) for `vite@8.4.0`; on Windows PowerShell invoke `npm.cmd install`, `npm.cmd run lint`, and `npm.cmd run build`.
- **Exact Arithmetic (`BigDecimal` / `Decimal`):** Money amounts (`DECIMAL(15,2)`), match tolerances, variances, priority scores, and ML scores (`DECIMAL(5,4)`) must use `java.math.BigDecimal` in Java and `decimal.Decimal` in Python — never `float` or `double`.
