# 01 — Infrastructure, Docker Compose & Build Setup Handoff

> **Status:** Complete  
> **Scope:** `docker-compose.yml`, `backend/Dockerfile`, `ml/Dockerfile`, `frontend/Dockerfile`

---

## 1. Container Topology

```mermaid
flowchart TB
    classDef fe fill:#1e3a8a,stroke:#60a5fa,color:#eff6ff,stroke-width:2px;
    classDef be fill:#065f46,stroke:#34d399,color:#ecfdf5,stroke-width:2px;
    classDef ml fill:#581c87,stroke:#c084fc,color:#faf5ff,stroke-width:2px;
    classDef db fill:#7c2d12,stroke:#fb923c,color:#fff7ed,stroke-width:2px;

    User(("Browser / Analyst")) --> FE["frontend (React + Nginx)"]:::fe
    FE -->|/api/*| BE["backend (Spring Boot 3 / Java 17)
eclipse-temurin:17-jre"]:::be
    BE -->|JDBC / Flyway V1-V5| DB[("PostgreSQL")]:::db
    BE -->|HTTP REST| ML["ml (Python 3.12-slim)
scoring_service.py + v3 artifacts"]:::ml
```

---

## 2. Build Stages Verified
- **Python `ml` image:** `python:3.12-slim` builds cleanly with `libgomp1`, `requirements.txt`, non-root `app` user, and `ml/` artifacts copied to `/app/ml/`.
- **Java `backend` image:** Multi-stage build using `eclipse-temurin:17-jdk` (Maven wrapper `./mvnw -B -DskipTests package`) copied to `eclipse-temurin:17-jre` runtime stage.
  - Note: Maven compilation runs on **59 source files** when all 6 `com.deltrix.ml` files are present, and **56 source files** when the 4 blocked ML files are quarantined.

---

## 3. Key Rebuild & Health Commands

```powershell
cd C:\ANANT\Deltrix-Reconciliation-Exception-Engine
docker compose up -d --build backend
docker ps --filter "name=deltrix-team-backend-1"
```
