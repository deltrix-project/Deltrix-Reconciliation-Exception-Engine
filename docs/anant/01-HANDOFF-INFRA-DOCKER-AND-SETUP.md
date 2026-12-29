# 01 — Handoff: Infrastructure, Docker Compose, Setup & Scaffolds

**Block:** 01 of 06  
**Branch / Commit:** `anant/ml` @ `422181f`  
**Owner:** Anant Rajendra Baviskar (`arbaviskar02`)  
**Status:** Complete & Verified (`docker compose up -d --build --wait` exited `0`)

---

## 1. Scope & Purpose

This block provides a **one-command, reproducible 4-container environment** so every teammate can clone the repo, copy `.env.example` to `.env`, and immediately boot MySQL `8.0`, the frozen Python `3.12` ML FastAPI service, an empty runnable Spring Boot `3.5.16` backend, and an empty runnable React `18` / Vite `8` frontend.

**Single setup guide rule:** Root `SETUP.md` is the **only** setup guide in the repository.

---

## 2. Uploaded Files Inventory

### A. Root Configuration & Dotfiles
| File | Action | Purpose |
|---|---|---|
| `docker-compose.yml` | Modified | Upgraded from DB-only to full 4-service stack (`name: deltrix-team`, `restart: unless-stopped`, required-env guards `:?`) |
| `.env.example` | Modified | Added local-dev header, shared local-dev `DB_PASSWORD` / `JWT_SECRET` values, and `VITE_API_BASE_URL=http://localhost:8080` |
| `.dockerignore` | Added | Excludes local caches/secrets/artifacts from root Docker context |
| `.gitattributes` | Added | Consistent line-ending rules across Windows/Linux teammates |
| `.gitignore` | Kept (identical) | Ignores `.env`, `node_modules/`, `target/`, `ml/.venv/`, `ml/data/`, `*.joblib` (with `!ml/artifacts/v3/*.joblib` and `*.json` exceptions) |
| `SETUP.md` | Added | Sole setup guide (prerequisites, first-time boot, port table, rebuild command, team rules) |

### B. Backend Scaffold (Empty Runnable Spring Boot `3.5.16`, Java `17`)
| File | Action | Purpose |
|---|---|---|
| `backend/Dockerfile` | Added | Multi-stage `eclipse-temurin:17-jdk` build + `eclipse-temurin:17-jre` runtime (`curl`, non-root `spring` user, `/actuator/health` healthcheck) |
| `backend/.dockerignore` | Added | Clean Maven build context |
| `backend/pom.xml` | Added | Spring Boot parent `3.5.16`, Java `17`, dependencies: `web`, `validation`, `data-jpa`, `actuator`, `flyway-core`, `flyway-mysql`, `commons-csv:1.10.0`, `spring-boot-starter-security`, `jjwt-api/impl/jackson:0.12.6`, `mysql-connector-j`, `spring-boot-starter-test`, `spring-security-test` |
| `backend/mvnw` (`+x`), `backend/mvnw.cmd`, `backend/.mvn/wrapper/maven-wrapper.properties` | Added | Reproducible Maven wrapper (`mvnw` marked executable `100755`) |
| `backend/src/main/java/com/deltrix/BackendApplication.java` | Added | Minimal `@SpringBootApplication` + `@ConfigurationPropertiesScan` entrypoint |
| `backend/src/main/resources/application.properties` | Added | Imports optional `.env`, `ddl-auto=validate`, `batch_size=500`, `25MB` multipart limits, `deltrix.*` bindings, empty `${DB_PASSWORD:}` default fallback |

### C. Frontend Scaffold (Empty Runnable React `18.3.1` + Vite `8.4.0`)
| File | Action | Purpose |
|---|---|---|
| `frontend/Dockerfile` | Added | Multi-stage `node:22-alpine` (`npm ci && npm run build`) + `nginx:1.27-alpine` (`wget` healthcheck) |
| `frontend/.dockerignore` | Added | Clean Vite build context |
| `frontend/nginx.conf` | Added | SPA fallback & static serving on container port `80` |
| `frontend/package.json` & `frontend/package-lock.json` | Added | Pinned deps: `react@^18.3.1`, `react-dom@^18.3.1`, `react-router-dom@^7.18.7`, `axios@^1.22.0`, `vite@^8.4.0`, `eslint@^10.15.0` |
| `frontend/vite.config.js`, `frontend/eslint.config.js`, `frontend/index.html` | Added | Build/lint/entry configuration |
| `frontend/src/App.jsx`, `frontend/src/main.jsx` | Added | Minimal runnable starter shell |
| `frontend/public/brand/deltrix-logo.png` | Kept (identical) | Canonical brand logo asset |

### D. ML Container Configuration
| File | Action | Purpose |
|---|---|---|
| `ml/Dockerfile` | Added | `python:3.12-slim` + `libgomp1` (required by `HistGradientBoostingClassifier`), non-root `app` user, `/health` check asserting `status == 'ok'` and `modelLoaded is True` |
| `ml/.dockerignore` | Added | Excludes `.venv/`, `data/`, `tests/`, `.env*`, `*.ps1`, `README.md`, `__pycache__/` from runtime image |

### E. Synthetic Fixtures & PowerShell Scripts (Already Present from Earlier Waves)
- `sample-data/synthetic/books.csv` (`8` lines), `supplier.csv` (`9` lines), `answer_key.csv` (`10` lines), `README.md` (`31` lines)
- `scripts/reset-db.ps1`, `scripts/smoke-test.ps1`

### F. Cleanup Performed (Setup Compatibility Fix)
Removed 4 pre-existing incomplete dummy stubs left from an earlier commit (still preserved in git history on `main`) because they prevented `backend` from compiling (`10` errors: missing `DeltrixProperties`, `ApiException`, `ExceptionCause`):
- `backend/src/main/java/com/deltrix/common/Setting.java`
- `backend/src/main/java/com/deltrix/common/SettingRepository.java`
- `backend/src/main/java/com/deltrix/common/SettingsController.java`
- `backend/src/main/java/com/deltrix/common/SettingsService.java`

---

## 3. Service Port & Network Topology (`docker-compose.yml`)

| Service | Container Name | Image / Build | Host → Container Port | Internal URL (from Compose) | Healthcheck |
|---|---|---|---|---|---|
| `db` | `deltrix-team-db-1` | `mysql:8.0` (`mysql_native_password`) | `3307:3306` | `db:3306` | `mysqladmin ping` (5s interval, 12 retries) |
| `ml` | `deltrix-team-ml-1` | `./ml/Dockerfile` (`python:3.12-slim`) | `8000:8000` | `http://ml:8000` | Python check on `127.0.0.1:8000/health` (`modelLoaded is True`) |
| `backend` | `deltrix-team-backend-1` | `./backend/Dockerfile` (`temurin:17-jre`) | `8080:8080` | `http://backend:8080` | `curl -fsS .../actuator/health` (`"status":"UP"`) |
| `frontend` | `deltrix-team-frontend-1` | `./frontend/Dockerfile` (`nginx:1.27-alpine`) | `5173:80` | `http://frontend:80` | `wget -q --spider http://127.0.0.1:80/` |

**Startup Dependency Chain:** `db (healthy)` + `ml (healthy)` → `backend (healthy)` → `frontend (healthy)`.  
**Why host port `3307`?** Avoids collisions with any local Windows MySQL installation on `3306`.

---

## 4. Verification Differences: `STARTER` vs `OLD`

| Setup File | Difference |
|---|---|
| `.env.example` | `STARTER` adds header comment and concrete local-dev `DB_PASSWORD` / `JWT_SECRET` (LF line endings) |
| `docker-compose.yml` | `STARTER` adds `name: deltrix-team` |
| `backend/src/main/resources/application.properties` | `STARTER` changes `${DB_PASSWORD:Deltrix2026}` → `${DB_PASSWORD:}` so no password is hardcoded |
| All other 12 setup files | Byte-identical |

---

## 5. Runtime Verification Proof

```text
docker compose up -d --build --wait   # exit 0
docker compose ps:
- deltrix-team-db-1       Up (healthy)   0.0.0.0:3307->3306/tcp
- deltrix-team-ml-1       Up (healthy)   0.0.0.0:8000->8000/tcp
- deltrix-team-backend-1  Up (healthy)   0.0.0.0:8080->8080/tcp  {"status":"UP"}
- deltrix-team-frontend-1 Up (healthy)   0.0.0.0:5173->80/tcp    HTTP 200
```

**Security Note:** `.env` was created locally only for verification, is ignored by `.gitignore:39:.env`, and is confirmed absent from git history and `HEAD`.
