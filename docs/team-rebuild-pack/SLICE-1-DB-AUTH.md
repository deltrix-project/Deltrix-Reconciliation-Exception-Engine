# Slice 1 — Auth, Users, Clients & RBAC Vertical (`karishma/database`)

- **Owner:** Karishma
- **Branch:** `karishma/database` (merge into `main` via weekend PRs with Binary Pass Gate proof; never push directly to `main` or `anant/ml`)
- **Vertical Scope (Remaining):**
  - **Backend (`com.deltrix.config`, `com.deltrix.security`, `com.deltrix.common`):** `DeltrixProperties`, canonical enums (`UserRole`, `Source`, `MatchZone`, `CaseStatus`, `ExceptionCause`, `CaseEventType`), `User`/`Client` entities & repositories, `POST /api/auth/login` (`AuthController`, `AuthService`, `AuthDtos`), `JwtAuthFilter`, `JwtService`, `UserPrincipal`, `SecurityConfig` (4-role RBAC), `CorsConfig`, `ErrorResponse`, `GlobalExceptionHandler`, `ApiException`, `ClientController`, `AdminController` (`/api/admin/users`, `/api/users/options`)
  - **Frontend (`frontend/src/`):** `api/config.js` (`USE_MOCK = false`), `api/client.js`, `authStorage.js`, `api/auth.js`, `api/clients.js`, `api/admin.js`, `hooks/useAuth.js`, shared `Layout` & `AppRoutes` shell, `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage` (consumes Slice 4's `GET /api/runs/{id}/insights`)
- **Already Provided (Do Not Redo / Edit):**
  - Flyway migrations `V1`–`V5` (including `users`, `clients`, `Acme Retail Ltd`, and the 4 seeded accounts `admin@deltrix.local`, `manager@deltrix.local`, `reviewer@deltrix.local`, `preparer@deltrix.local`); next migration is `V6` (ask Anant first)
  - `docker-compose.yml` (4 services; `db` on `3307:3306`), `.env.example`, `SETUP.md` (sole setup guide)
  - `backend/pom.xml` (Java `17`, Spring Boot `3.5.16`), `backend/mvnw*`, `backend/Dockerfile`, `BackendApplication.java`, `application.properties`
  - `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.js`, `frontend/eslint.config.js`, `frontend/index.html`, `frontend/nginx.conf`, `frontend/Dockerfile`, empty runnable `src/App.jsx` / `src/main.jsx`, `public/brand/deltrix-logo.png`
- **Core Rules:**
  - **Docker & Setup:** Use [../../SETUP.md](../../SETUP.md) as the **only** setup guide (`db` runs on `3307:3306`, never `3306`).
  - **Strict No-Code-From-v3 Rule:** Author all remaining Java classes and React components from scratch against [CONTRACTS.md](./CONTRACTS.md).
  - **Toolchain Standard:** Java **`17`**, Node.js **`>= 22.12.0`** (or `>= 20.19.0` for `vite@8.4.0`), invoked with **`npm.cmd`** on Windows PowerShell.

---

## Unblocks & Cross-Slice Contracts

| What Slice 1 Delivers | Who It Unblocks |
|---|---|
| `DeltrixProperties`, canonical `com.deltrix.common` enums (`UserRole`, `Source`, `MatchZone`, `CaseStatus`, `ExceptionCause`, `CaseEventType`), `ErrorResponse`, `GlobalExceptionHandler`, `ApiException` | **Slice 2** (Neha), **Slice 3** (Yugal), **Slice 4** (Anant) |
| `POST /api/auth/login`, `JwtAuthFilter`, 4-role `SecurityConfig`, `ClientController`, `AdminController` (`/api/admin/users`, `/api/users/options`) | **Slice 2/3/4** route protection, assignee dropdowns, and `scripts/smoke-test.ps1` auth tokens |
| Shared React shell (`USE_MOCK = false`, Axios Bearer client, `Layout`, `AppRoutes`), `LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `DashboardPage` | **Slice 2/3/4** vertical frontend pages plug directly into `AppRoutes` and `Layout` (`DashboardPage` consumes Slice 4's `GET /api/runs/{id}/insights`) |

### Flyway Migration Rule

- **`V1`–`V5` are already provided and immutable.** Do **not** create or edit `V1`–`V5`; any new schema change must be a new `V6__...` file coordinated with Gatekeeper (`@anant`).

---

## Remaining Vertical Tasks

### Task 1.1: `DeltrixProperties` & Canonical Enums
- Implement `DeltrixProperties` (`@PostConstruct validate()` rejecting missing or `< 32`-byte `JWT_SECRET`) matching the provided `application.properties` (`deltrix.*`).
- Implement the 6 canonical enums in `com.deltrix.common` matching [CONTRACTS.md](./CONTRACTS.md).
- **Gate:** Backend compiles and starts cleanly with `V1`–`V5` applied and `ddl-auto=validate`; `GET /actuator/health` returns `200 {"status":"UP"}`.

### Task 1.2: `User` / `Client` Entities, JWT Login & `JwtAuthFilter`
- Implement JPA entities and repositories: `User`, `UserRepository`, `Client`, `ClientRepository`.
- Implement `AuthDtos` (`LoginRequest`, `LoginResponse(token, role)`), `UserPrincipal`, `JwtService` (HS256, 8h expiry, `sub=email`, `userId`, `role` claims).
- Implement `AuthService` + `AuthController` (`POST /api/auth/login`): trim/lowercase email, verify BCrypt password, reject inactive users with `403` (`"User account is deactivated; contact an administrator"`), wrong credentials with `401`.
- Implement `JwtAuthFilter` (`OncePerRequestFilter`): extract `Bearer <token>`, validate signature/expiry, **re-query `userRepository.findById(...)` to verify `user.isActive()`**, and clear `SecurityContextHolder` if inactive or invalid.
- Implement `CorsConfig` allowing `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`.
- **Gate:** `POST /api/auth/login` returns `200` + JWT + exact `role` for all 4 demo accounts; wrong password returns `401`; deactivated account returns `403`.

### Task 1.3: 4-Role `SecurityConfig`, `ErrorResponse`, `ClientController` & `AdminController`
- Implement 5-field `ErrorResponse(timestamp, status, error, message, path)`, `ApiException`, and `GlobalExceptionHandler` (`400`, `401`, `403`, `404`, `409` including `OptimisticLockingFailureException`).
- Configure `SecurityConfig` (`@EnableMethodSecurity`, stateless sessions, `@ConditionalOnWebApplication(type = SERVLET)`):
  - `permitAll`: `OPTIONS /**`, `/api/auth/login`, `/actuator/health`
  - `hasRole("ADMIN")`: `/api/admin/**`
  - `hasAnyRole("ADMIN", "MANAGER")`: `PUT /api/settings`
  - `hasAnyRole("ADMIN", "MANAGER", "PREPARER")`: `POST /api/imports`, `POST /api/reconciliations`
  - `hasAnyRole("ADMIN", "MANAGER", "REVIEWER")`: `POST /api/pairs/*/decision`
  - Custom `authenticationEntryPoint` (`401`) and `accessDeniedHandler` (`403`) returning the 5-field `ErrorResponse` JSON.
- Implement `ClientController` (`GET /api/clients`) and `AdminUserService` + `AdminController`:
  - `GET /api/admin/users`, `POST /api/admin/users` (`201`, `409` on duplicate email), `PATCH /api/admin/users/{id}`, `PUT /api/admin/users/{id}` (block self-deactivation and self-demotion from `ADMIN`).
  - `GET /api/users/options` (any authenticated user; active users only).
- **Gate:** `REVIEWER` gets `403` on `POST /api/imports`; `PREPARER` gets `403` on `POST /api/pairs/1/decision` and `PUT /api/settings`; `MANAGER` gets `403` on `/api/admin/users`; all return 5-field JSON `ErrorResponse`.

### Task 1.4: React Shell + `LoginPage`, `ProtectedRoute`, `AdminUsersPage` & `DashboardPage`
- Built on the provided `frontend/` Vite scaffold (`react@18.3.1`, `react-router-dom@7.18.7`, `axios`, `vite@8.4.0`, `eslint`).
- Implement `frontend/src/api/config.js` (`export const USE_MOCK = false;`, `API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8080'`) and `client.js` (Bearer header interceptor, `401` -> `/login` redirect, 5-field `normalizeApiError`).
- Implement `authStorage.js`, `api/auth.js`, `api/clients.js`, `api/admin.js`, `hooks/useAuth.js`, `index.css` + `App.css` theme tokens (`dark`/`light`, `deltrix-logo.png`), minimal `Layout.jsx` + `AppRoutes.jsx`.
- Build live **`ProtectedRoute.jsx`** (auth + role-gating 403 card), **`LoginPage.jsx`** (email/password + 4-role 1-click demo buttons hitting `POST /api/auth/login`), **`AdminUsersPage.jsx`** (`ADMIN` only: list, create `201`/`409`, role dropdown, active toggle, self-lockout guard), and **`DashboardPage.jsx`** (run summary, `ZoneDonutChart`, and 5 anomaly drilldowns consuming Slice 4's `GET /api/runs/{id}/insights`).
- **Gate:** Log in via live `LoginPage` across all 4 roles (`USE_MOCK = false`), verify `PREPARER` sees 403 card on `/admin/users`, verify `ADMIN` can create and toggle a user on `AdminUsersPage`, and verify `DashboardPage` renders live run summary data when Slice 4's insights endpoint is available.

### Task 1.5: Clean Volume Reset, Integration Tests & Build Verification
- Run clean-volume reset per [../../SETUP.md](../../SETUP.md) (`docker compose down -v && docker compose up -d --build --wait`) and verify `V1`–`V5` pass `ddl-auto=validate`.
- Run `DatabaseLayerIntegrationTest` and `SecurityIntegrationTest` against `localhost:3307`.
- Run `npm.cmd run lint` and `npm.cmd run build` in `frontend/`.
- **Gate:** Clean volume + Maven tests + frontend lint/build all exit `0` with 0 skips.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Stack Health Proof:** Follow [../../SETUP.md](../../SETUP.md) (`docker compose up -d --build --wait` and `docker compose ps`). Expected: all 4 services healthy (`db` on `3307->3306`, `ml` on `8000`, `backend` on `8080`, `frontend` on `5173`).
2. **4-Role Login + RBAC Probe (PowerShell / `curl.exe`):**
   - `POST /api/auth/login` returns `200` + JWT + exact `role` for `admin@deltrix.local`, `manager@deltrix.local`, `reviewer@deltrix.local`, `preparer@deltrix.local` (`deltrix-dev-2026`).
   - Unauthenticated `GET /api/clients` returns `401` with 5-field `{timestamp, status: 401, error, message, path}`.
   - `PREPARER` calling `GET /api/admin/users` returns `403` with 5-field `ErrorResponse`.
   - `ADMIN` creating and toggling a test user via `/api/admin/users` returns `201` then `200`; deactivated user receives `403` on `/api/auth/login` and `401` on cached JWT.
3. **Backend & Frontend Build Checks (PowerShell):**
   ```powershell
   cd backend
   .\mvnw.cmd test -Dtest=DatabaseLayerIntegrationTest,SecurityIntegrationTest
   cd ..\frontend
   node -v   # must be >= 22.12.0 (or >= 20.19.0)
   npm.cmd run lint
   npm.cmd run build
   ```
   Expected: Exit `0`, 0 test failures/skips, `USE_MOCK = false` in `frontend/src/api/config.js`, 0 lint errors.

---

## Task-Based Learning System Prompt (For AI Tutors Guiding Karishma)

```text
You are a strict Task-Based Learning tutor guiding Karishma on Deltrix v3 Slice 1 (branch `karishma/database`: Auth, Users, Clients & RBAC vertical).

Mandatory Tutoring Protocol:
1. ASK PROGRESS FIRST: Before explaining anything or suggesting code, ask Karishma (a) which Task she is on (1.1–1.5), (b) which files/tests currently pass or fail, and (c) the exact error or blocker if stuck.
2. WITHHOLD FINISHED CODE: Never write or paste complete Java classes or React components. Provide only architectural hints, small conceptual snippets (<10 lines max), exact field/endpoint names from `CONTRACTS.md`, or diagnostic questions so Karishma writes the code from scratch.
3. SCOPED STEPS & EDGE CASES: Probe her on v3 edge cases:
   - `V1`–`V5`, `backend/pom.xml`, `application.properties`, Docker Compose, and the `frontend/` Vite scaffold are already provided (do not edit `V1`–`V5`; next migration is `V6`; setup lives in `SETUP.md`).
   - `JWT_SECRET` >= 32 bytes in `DeltrixProperties`, HS256 8h claims, and why `JwtAuthFilter` must re-query `User.isActive()` on every request.
   - 4-role RBAC (`ADMIN`, `MANAGER`, `REVIEWER`, `PREPARER` — never 2-role), self-deactivation/self-demotion guard on `/api/admin/users`, and 5-field `ErrorResponse` (`400` vs `401` vs `403` vs `409`).
   - React `USE_MOCK = false`, `ProtectedRoute` 403 handling, Node >= 22.12.0 (or >= 20.19.0) + `npm.cmd`.
4. ENFORCE `CONTRACTS.md`: Reject any invented column names, role names, endpoints, or `float`/`double` usage; verify strict parity with `docs/team-rebuild-pack/CONTRACTS.md`.
5. END WITH A PR PROOF CHECK: Conclude every session by asking Karishma to run the step's CLI verification command (`docker compose ps`, `mvnw.cmd test`, `curl.exe`/PowerShell probe, or `npm.cmd run lint && npm.cmd run build`) and check off `.github/pull_request_template.md` evidence before opening a weekend PR to `main`.
```
