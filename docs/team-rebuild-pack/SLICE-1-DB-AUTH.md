# Slice 1 — Database, Flyway Migrations, Auth & RBAC (`karishma/database`)

- **Owner:** Karishma
- **Branch:** `karishma/database` (merge into `main` via weekend PRs with Binary Pass Gate proof; never push directly to `main` or `anant/ml`)
- **Budget:** ~30–32 hours total (1 hour/weekday, Dec 18, 2026 – Feb 1, 2027)
- **Primary Packages:** `backend/src/main/resources/db/migration/`, `backend/src/main/java/com/deltrix/config/`, `com.deltrix.security/`, `com.deltrix.common/`
- **Core Rule:** Docker-First Runtime only. Do **not** install or use a local Windows MySQL service on `3306`. Everything runs against `docker compose` service `db` (`mysql:8.0` on host port `3307:3306`).

---

## Unblocks

| What Slice 1 Delivers | Who It Unblocks |
|---|---|
| Healthy Docker `db` (`3307`) + Flyway `V1`–`V4` schema | **Slice 2** (`import_batches`, `source_records`, `import_errors`, `reconciliation_runs`, `match_pairs`) & **Slice 3** (`exceptions`, `case_events`) |
| `Client`, `Setting`, `SettingsService`, `User`, `UserRepository` | **Slice 2** (`ImportService`, `ReconciliationService`, `LiveMlClient`) & **Slice 3** (`CaseService`, `CarryOverService`) |
| `POST /api/auth/login`, `JwtAuthFilter`, `SecurityConfig` (4-role RBAC), `ErrorResponse` | **Slice 3** (`LoginPage`, `ProtectedRoute`, `AdminUsersPage`, `401/403` handling) & **Slice 4** (`smoke-test.ps1` auth token) |

---

## Day-by-Day Execution Plan

### Days 1–5 (Phase 0 & Task 1.1): Docker Compose DB + Spring Boot Skeleton + Flyway `V1`–`V2`
- Copy `docker-compose.yml` and `.env.example` -> `.env` (`DB_PASSWORD`, `JWT_SECRET` >= 32 chars).
- Start MySQL via `docker compose up -d --wait` and verify `db` healthcheck (`mysqladmin ping`) is `healthy` on host port **`3307`**.
- Scaffold Maven project (`backend/pom.xml` pinned to `spring-boot-starter-parent:3.5.16`, Java `17`) with `web`, `validation`, `data-jpa`, `actuator`, `flyway-core`, `flyway-mysql`, `mysql-connector-j`, `spring-boot-starter-security`, `jjwt-api/impl/jackson:0.12.6`, `commons-csv:1.10.0`.
- Configure `application.properties` (`spring.jpa.hibernate.ddl-auto=validate`, `rewriteBatchedStatements=true`, `max-file-size=25MB`, `deltrix.*` properties).
- Add frozen `V1__init.sql` (9 core tables) and `V2__seed_defaults.sql` (`settings`, `Acme Retail Ltd`, `preparer@deltrix.local`, `reviewer@deltrix.local`).
- **Day 5 Gate:** `docker compose ps` shows `db` healthy (`3307->3306`); `./mvnw.cmd spring-boot:run` applies `V1`–`V2` cleanly; `GET /actuator/health` returns `200 {"status":"UP"}`.

### Days 6–10 (Task 1.2): Flyway `V3`–`V4` + Base Entities + Clients & Settings APIs
- Add frozen `V3__import_errors_and_decision_note.sql` (note backticks on `` `row_number` `` — reserved keyword in MySQL 8.0) and `V4__roles_active_and_model_choice.sql` (`users.active`, widened `model_version VARCHAR(80)`, `model_choice VARCHAR(60)`, `admin@deltrix.local`, `manager@deltrix.local`).
- Implement `DeltrixProperties` with `@PostConstruct validate()` rejecting missing or `< 32`-byte `JWT_SECRET`.
- Implement entities & repositories: `User`, `UserRepository`, `Client`, `ClientRepository`, `Setting`, `SettingRepository`, plus enums `UserRole`, `Source`, `MatchZone`, `CaseStatus`, `ExceptionCause`, `CaseEventType`.
- Implement `ClientController` (`GET /api/clients`) and `SettingsService` + `SettingsController` (`GET /api/settings`, `PUT /api/settings` restricted to `ADMIN`, `MANAGER`).
- **Day 10 Gate:** Clean boot with `spring.jpa.hibernate.ddl-auto=validate` passes all 10 tables; `flyway_schema_history` shows `V1`–`V4` success.

### Days 11–18 (Task 1.3): JWT Auth (`POST /api/auth/login`) & `JwtAuthFilter`
- Implement `AuthDtos` (`LoginRequest`, `LoginResponse(token, role)`), `UserPrincipal`, `JwtService` (HS256, 8h expiry, `sub=email`, `userId`, `role` claims).
- Implement `AuthService`: lowercase/trim email, BCrypt password verification (`BCryptPasswordEncoder`), reject inactive users with `403` (`"User account is deactivated; contact an administrator"`), wrong credentials with `401`.
- Implement `AuthController` (`POST /api/auth/login`).
- Implement `JwtAuthFilter` (`OncePerRequestFilter`): extracts `Bearer <token>`, parses claims, **re-queries `userRepository.findById(...)` to verify `user.isActive()`**, clears `SecurityContextHolder` if inactive or invalid.
- Implement `CorsConfig` allowing `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`.
- **Day 18 Gate:** `POST /api/auth/login` returns `200` + JWT + exact `role` for all 4 demo accounts (`deltrix-dev-2026`); wrong password returns `401`; deactivated account returns `403`.

### Days 19–25 (Task 1.4): Route RBAC, Standard `ErrorResponse` & Admin Users API
- Implement `ErrorResponse(timestamp, status, error, message, path)`, `ApiException`, and `GlobalExceptionHandler` (`400`, `401`, `403`, `404`, `409` for `OptimisticLockingFailureException`).
- Configure `SecurityConfig` (`@EnableMethodSecurity`, stateless sessions, `@ConditionalOnWebApplication(type = SERVLET)` so CLI Flyway runs work):
  - `permitAll`: `OPTIONS /**`, `/api/auth/login`, `/actuator/health`
  - `hasRole("ADMIN")`: `/api/admin/**`
  - `hasAnyRole("ADMIN", "MANAGER")`: `PUT /api/settings`
  - `hasAnyRole("ADMIN", "MANAGER", "PREPARER")`: `POST /api/imports`, `POST /api/reconciliations`
  - `hasAnyRole("ADMIN", "MANAGER", "REVIEWER")`: `POST /api/pairs/*/decision`
  - Custom `authenticationEntryPoint` (`401`) and `accessDeniedHandler` (`403`) writing the 5-field `ErrorResponse` JSON.
- Implement `AdminUserService` + `AdminController`:
  - `GET /api/admin/users`, `POST /api/admin/users` (`201`, `409` on duplicate email), `PATCH /api/admin/users/{id}`, `PUT /api/admin/users/{id}` (block self-deactivation & self-demotion from `ADMIN`).
  - `GET /api/users/options` (any authenticated user; active users only).
- **Day 25 Gate:** `REVIEWER` gets `403` on `POST /api/imports`; `PREPARER` gets `403` on `POST /api/pairs/1/decision` and `PUT /api/settings`; `MANAGER` gets `403` on `/api/admin/users`; all return 5-field JSON `ErrorResponse`.

### Days 26–32: Clean Docker Volume Reset & Integration Test Gate
- Verify `scripts/reset-db.ps1` and `docker compose down -v && docker compose up -d --wait` apply `V1`–`V4` from scratch on an empty volume.
- Run `DatabaseLayerIntegrationTest` and `SecurityIntegrationTest` against `deltrix_test` on `localhost:3307`.
- **Day 32 Gate:** Clean volume reset + `mvnw.cmd test -Dtest=DatabaseLayerIntegrationTest,SecurityIntegrationTest` passes 100% with 0 skips.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Docker Healthcheck Proof:**
   ```powershell
   docker compose down -v
   docker compose up -d --wait
   docker compose ps
   ```
   Expected: `db` status is `Up ... (healthy)` on `0.0.0.0:3307->3306/tcp`.
2. **4-Role Login + RBAC Probe (PowerShell):**
   - `POST /api/auth/login` returns `200` for `admin@deltrix.local`, `manager@deltrix.local`, `reviewer@deltrix.local`, `preparer@deltrix.local` (`deltrix-dev-2026`).
   - Unauthenticated `GET /api/clients` returns `401` with `{timestamp, status: 401, error, message, path}`.
   - `PREPARER` calling `GET /api/admin/users` returns `403` with `{timestamp, status: 403, error, message, path}`.
   - `ADMIN` creating and toggling a test user via `/api/admin/users` returns `201` then `200`, and deactivated user receives `403` on `/api/auth/login`.
3. **Maven Tests:**
   ```powershell
   cd backend
   .\mvnw.cmd test -Dtest=DatabaseLayerIntegrationTest,SecurityIntegrationTest
   ```
   Expected: Exit `0`, 0 failures, 0 skipped.
