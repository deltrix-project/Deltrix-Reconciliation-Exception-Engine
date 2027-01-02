# 03 — Simulation Guide: ML Scoring, AI Copilot & Degraded Mode

> **Scope:** End-to-end simulation of Slice 4 runtime behavior once upstream blockers merge.

---

## 1. Happy Path vs. Degraded Fallback Simulation

```mermaid
flowchart TD
    classDef fe fill:#1e3a8a,stroke:#60a5fa,color:#eff6ff,stroke-width:2px;
    classDef be fill:#065f46,stroke:#34d399,color:#ecfdf5,stroke-width:2px;
    classDef ml fill:#581c87,stroke:#c084fc,color:#faf5ff,stroke-width:2px;
    classDef warn fill:#92400e,stroke:#fbbf24,color:#fffbeb,stroke-width:2px;

    UI["Frontend UI
AiCopilotCard.jsx / ModelCardModal.jsx"]:::fe --> API["Backend API
POST /api/ai/analyze
GET /api/ml/info"]:::be
    API --> SVC["AiAssistService / LiveMlClient"]:::be
    SVC --> PY{"Python ML Service
scoring_service.py (v3)"}:::ml
    PY -->|200 OK| OK["Return Match Score,
Cause Classification & Explanation"]:::be
    PY -->|Timeout / 5xx / Down| FB["Degraded Mode (502 / Fallback)
Show DegradedBanner.jsx"]:::warn
    OK --> UI
    FB --> UI
```

---

## 2. Python ML Artifacts Included in Snapshot
- `ml/artifacts/v3/cause-v3-20261213.joblib` (+ metadata)
- `ml/artifacts/v3/scorer-v3-20261213.joblib` (+ metadata)
- `ml/artifacts/v3/scorer-v3-hgb-20261213.joblib` (+ metadata)
- `ml/artifacts/v3/scorer-v3-logreg-20261213.joblib` (+ metadata)
- `ml/artifacts/v3/scorer-v3-rf-20261213.joblib` (+ metadata)
- `ml/artifacts/v3/latest.json` & `benchmarks_v3.json`

---

## 3. Simulation Scenarios Matrix
| Scenario | Trigger | Expected Backend Behavior | Expected UI State |
| :--- | :--- | :--- | :--- |
| **S1: Model Info Fetch** | Open Model Card modal | `GET /api/ml/info` returns `200 OK` with v3 metadata | `ModelCardModal.jsx` renders metrics |
| **S2: AI Copilot Analysis** | Click Analyze on Exception Case | `POST /api/ai/analyze` invokes `AiAssistService` + `LiveMlClient` | `AiCopilotCard.jsx` renders cause & suggestion |
| **S3: ML Service Down** | Stop `ml` container | Timeout / `502` handled gracefully without crashing backend | `DegradedBanner.jsx` displays degraded warning |
| **S4: Threshold Update** | Save in Settings | `PUT /api/settings` persists updated thresholds | `ThresholdSettingsPanel.jsx` confirms save |
