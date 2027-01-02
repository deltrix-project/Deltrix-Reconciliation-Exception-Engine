# 04 — Final Integration & Verification Checklist (Post-Merge)

> **Trigger:** Run immediately after Neha merges `com.deltrix.matching` classes and `DeltrixProperties.getMl()` into `origin/main`.

---

## 1. Merge & Rebuild Sequence

```mermaid
flowchart LR
    classDef step fill:#1e293b,stroke:#38bdf8,color:#f8fafc,stroke-width:2px;
    classDef pass fill:#065f46,stroke:#34d399,color:#ecfdf5,stroke-width:2px;

    A["git fetch origin
git merge origin/main"]:::step --> B["Align CaseService.getCase()
with AiAssistService:67"]:::step
    B --> C["Verify POST /api/ai/analyze
in MlController.java"]:::step
    C --> D["docker compose up -d --build backend"]:::step
    D --> E["Smoke Tests & PR Ready"]:::pass
```

---

## 2. Exact Verification Commands

```powershell
cd C:\ANANT\Deltrix-Reconciliation-Exception-Engine
git fetch origin
git merge origin/main

# Rebuild backend + ml containers
docker compose up -d --build backend
docker ps --filter "name=deltrix-team-"

# Clean up any leftover quarantine folder
if (Test-Path "$env:TEMP\deltrix_ml_quarantine") {
    Remove-Item "$env:TEMP\deltrix_ml_quarantine" -Recurse -Force
}
```

---

## 3. Acceptance Criteria
- [ ] `docker compose up -d --build backend` exits `0` with all 6 `com.deltrix.ml` files active.
- [ ] `GET /api/ml/info` returns `200 OK` with v3 metadata.
- [ ] `POST /api/ai/analyze` matches `frontend/src/api/ai.js` contract.
- [ ] `GET /api/settings` & `PUT /api/settings` pass smoke test.
- [ ] `backend/src/test/java/com/deltrix/ml/` unit/integration tests added and green.
