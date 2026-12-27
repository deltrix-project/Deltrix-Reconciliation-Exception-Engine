# Slice 4 — Settings, Insights, AI Bridge & Frozen ML Vertical (`anant/ml` + Gatekeeper)

- **Owner / Gatekeeper:** Anant (Locked Gatekeeper on `main` and `anant/ml`)
- **Branch:** `anant/ml` (**Frozen `ml/`** — no teammate edits; Anant owns `:8000`, `ml/`, `InsightsService` (sole owner), `MlController`, `AiAssistService`, `Setting*`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, and weekend PR sign-off into `main`)
- **Vertical Scope (Remaining):**
  - **Backend (`com.deltrix.common`, `com.deltrix.matching.InsightsService`, `com.deltrix.ml`):** `Setting`, `SettingRepository`, `SettingsService`, `SettingsController` (`GET /api/settings`, `PUT /api/settings`), `InsightsService` (`GET /api/runs/{id}/insights`), `MlController` (`GET /api/ml/info`, `POST /api/ai/analyze`), `AiAssistService` (grounded DB enrichment + `RULES_FALLBACK_COPILOT`)
  - **Frontend (`frontend/src/`):** `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, `api/settings.js`, `api/ml.js`, `api/ai.js` (`DashboardPage` assigned to Slice 1; `VendorsPage` assigned to Slice 3)
- **Already Provided (Do Not Redo / Edit):**
  - Flyway migrations `V1`–`V5` (including `settings` + 5 seeded keys in `V1`–`V2` and `reconciliation_runs.unmatched_count` in `V5`); next migration is `V6` (ask Anant first)
  - Frozen Python `3.12` ML service (`ml/`, `ml/Dockerfile` `python:3.12-slim` + `libgomp1`, pinned `ml/requirements.txt`, `20261213` artifacts, `latest.json`, `benchmarks_v3.json`, `ml/tests/*`, 5-rule contradiction guardrail, tied-pair ambiguity rule)
  - Root `docker-compose.yml` (4 services: `db` on `3307:3306`, `ml` on `8000:8000`, `backend` on `8080:8080`, `frontend` on `5173:80`), Dockerfiles, `.dockerignore`, `.gitattributes`, `.env.example`, `SETUP.md` (sole setup guide), `scripts/reset-db.ps1`, `scripts/smoke-test.ps1`, `sample-data/synthetic/*`, and `frontend/public/brand/deltrix-logo.png`
- **Non-Negotiable Rules:**
  - **ML Freeze:** Nobody except Anant edits `ml/` or pushes to `anant/ml`.
  - **Strict No-Code-From-v3 Rule:** Author Slice 4's Java (`Settings*`, `InsightsService`, `MlController`, `AiAssistService`) and React components (`DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`) from scratch against [CONTRACTS.md](./CONTRACTS.md) — never copy finished v3 Java/React source files.
  - **Setup & Toolchain:** Use [../../SETUP.md](../../SETUP.md) as the **only** setup guide. Python **`3.12`** (pinned in `ml/requirements.txt`), Java **`17`** + provided `backend/pom.xml` (`3.5.16`), and Node.js **`>= 22.12.0`** (or `>= 20.19.0`) with **`npm.cmd`** and `USE_MOCK = false`.

---

## Unblocks & Cross-Slice Interface Boundaries

| What Slice 4 Delivers | Who It Unblocks | Contract / Boundary |
|---|---|---|
| `SettingsService` / `SettingsController` (`GET/PUT /api/settings`) | **Slice 1, 2, 3** | Typed `BigDecimal`/int settings (`match_tolerance`, `zone_accept`, `zone_reject`, `due_days_default`, `due_days_by_cause`) |
| Provided `:8000` FastAPI service (`Python 3.12`, `20261213` artifacts, `/health`, `/model-info`, `/score-and-assign`, `/classify-causes`, `/ai-assist/analyze`) | **Slice 2** (`LiveMlClient`, `MlMatcherService`) & **Slice 3** (`classifyCauses` -> `CaseService`) | Contract in `CONTRACTS.md` Section 4; `classifyCauses` returns probabilities consumed by `CauseClassificationPort` (`>= 0.45` threshold); 5-rule `_evaluate_contradiction_v3` downgrades conflicting `ACCEPT`s to `REVIEW`; tied-pair rule routes `>= 2` equal-top candidates (`> reject_threshold`, within `1e-12`) to `REVIEW` with `supplierId: null` |
| `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel` | **Slice 1** (`DashboardPage`), **Slice 2** (`ResultsPage` hosts `DegradedBanner`/`AiCopilotCard`, `UploadPage` hosts `ThresholdSettingsPanel`) & **Slice 3** (`VendorsPage`, `ReviewQueuePage` hosts `AiCopilotCard`) | `GET /api/runs/{id}/insights`, `GET /api/ml/info`, `POST /api/ai/analyze` (`RULES_FALLBACK_COPILOT` when `:8000` is down) |
| `scripts/smoke-test.ps1` + Gatekeeper PR review | **Whole Team** | Verifies `ML_LIVE` and stopped-ML `RULES_ONLY` fallback on every wave & Feb 1 freeze |

### Flyway Migration Rule

- **`V1`–`V5` are already provided and immutable** (including `settings` + 5 seeded keys in `V1`–`V2`). Next migration is **`V6`** — coordinate with Gatekeeper `@anant` before adding any schema change.

---

## Remaining Vertical Tasks

### Task 4.1: Settings CRUD (`Setting*`)
- Implement `Setting`, `SettingRepository`, `SettingsService`, `SettingsController` (`GET /api/settings`, `PUT /api/settings` restricted to `ADMIN`, `MANAGER`, supporting `@JsonAlias` snake_case) backed by the provided `settings` table (`V1`–`V2`).
- **Gate:** `GET/PUT /api/settings` passes 4-role RBAC (`PREPARER`/`REVIEWER` receive `403` on `PUT`).

### Task 4.2: `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner` & `ThresholdSettingsPanel`
- Implement `InsightsService.java` (`GET /api/runs/{id}/insights`: `runSummary`, 5 `anomalies` buckets `duplicateInvoices`, `highValueOutliers`, `weekendPostings`, `offCyclePostings`, `contradictionOverrides`, `vendorScorecards` `0`–`100` & `LOW`/`MEDIUM`/`HIGH`/`CRITICAL` using `BigDecimal`).
- Implement `MlController` (`GET /api/ml/info`, `POST /api/ai/analyze`) and `AiAssistService` (MySQL grounding + `RULES_FALLBACK_COPILOT` when `:8000` is offline).
- Build **`DegradedBanner.jsx`** and **`ThresholdSettingsPanel.jsx`** (consumed by Slice 1's `DashboardPage`, Slice 2's `UploadPage`/`ResultsPage`, and Slice 3's `VendorsPage`).
- **Gate:** `GET /api/runs/{id}/insights`, `GET /api/ml/info`, `POST /api/ai/analyze`, and `DegradedBanner` work with `:8000` UP and with `:8000` stopped (`RULES_ONLY`).

### Task 4.3: `ModelCardModal`, `AiCopilotCard` & Dual-Mode Smoke Gates
- Build **`ModelCardModal.jsx`** and **`AiCopilotCard.jsx`** (integrated into `EvidencePanel` and `ReviewQueuePage`) with `USE_MOCK = false`.
- Run `scripts/smoke-test.ps1` **twice** (`ML_LIVE` with `:8000` UP, and `RULES_ONLY` with `:8000` DOWN on a fresh period).
- **Gate:** Both `smoke-test.ps1` runs pass `11 / 11`, and Slice 4 modals/components pass `npm.cmd run lint && npm.cmd run build` (Node `>= 22.12.0`).

### Task 4.4: Freeze Verification & Viva Defense (by Feb 1, 2027)
- Run clean-volume stack reset per [../../SETUP.md](../../SETUP.md), full `mvnw.cmd test`, `pytest ml/tests -v` (Python `3.12`), `python -m ml.score_offline`, and dual-mode `smoke-test.ps1` on `main`.
- Rehearse sealed test-set benchmarks and architecture/guardrail/tied-pair viva Q&A with all 4 teammates ahead of the **Feb 1, 2027** hard freeze.

---

## Model Card Metrics & Viva Defense Notes (`benchmarks_v3.json`)

### Sealed Test Set Comparison (`ml/artifacts/v3/benchmarks_v3.json`)

| Method | Precision | Recall | F1 | False Accept Rate | PR-AUC | ROC-AUC | Brier | ms / 1k |
|---|---|---|---|---|---|---|---|---|
| **`hist_gradient_boosting` (Champion)** | **1.00000** | **0.95582** | **0.97741** | **0.00000** | **0.99822** | **0.99990** | **0.001892** | 4.016 |
| `random_forest` | 1.00000 | 0.87681 | 0.93436 | 0.00000 | 0.99443 | 0.99938 | 0.002635 | 1.844 |
| `logistic_regression` | 0.99681 | 0.53016 | 0.69218 | 0.00319 | 0.98603 | 0.99922 | 0.004540 | 0.421 |
| `rules_baseline` | 1.00000 | 0.55565 | 0.71436 | 0.00000 | — | — | — | 5.948 |

### Viva Talking Points
1. **Why 38 features (`features_v3.py`) instead of 9?** Captures OCR confusion (`O/0`, `I/1`, `S/5`), Damerau-Levenshtein transpositions, GST tax-variant ratios, day/month swaps, credit-note sign matching, and block-level affinity/rarity so the champion reaches `95.58%` recall at `0.00%` false-accept rate (vs `55.57%` recall for deterministic rules).
2. **Why isotonic calibration & cost-sensitive thresholds?** `wrong_auto_accept` carries cost `50.0` vs `1.0` for `manual_review` (`scorer-v3-hgb-20261213_metadata.json`), aligning `zoneAccept=0.90` / `zoneReject=0.30` with true match odds.
3. **Why does the 5-rule Contradiction Guardrail exist (`_evaluate_contradiction_v3`)?** High-scoring `ACCEPT` candidates are downgraded to `REVIEW` (`contradictionTriggered=true`) if any check fires: non-alias vendor mismatch (`<0.70`), `<55%` invoice Damerau similarity (without OCR/digits/suffix match), `>35d` date gap (without day/month swap), `>35%` non-tax amount gap, or `credit_note_sign_match` failure.
4. **Why does the Tied-Pair / Ambiguous Equal-Score Rule exist (`ml/assign_matches.py`, `ml/scoring_service.py`)?** When `>= 2` supplier candidates above `reject_threshold` tie within `1e-12` for a books row, excluding that row from bipartite optimization prevents an arbitrary tie-break from creating an automatic match; it routes to `REVIEW` with `supplierId: null` and `"ambiguous equal-score candidates (<N>)"`.
5. **Why `RULES_ONLY` fallback (`MlMatcherService`)?** Month-end close cannot halt if `:8000` restarts or times out (`ML_TIMEOUT_MS=30000`, `60000` >1000 books). Java degrades to `RuleMatcher` and surfaces `DegradedBanner` (`RULES-ONLY FALLBACK`).
6. **Why positive-only CSV ingestion vs negative credit-note ML features?** Backend CSV ingestion (`Normalizer.parsePositiveAmount`) enforces positive amounts (`> 0`) as a ledger guardrail, while the ML service separately models signed credit-note features on `/score-and-assign`.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Docker & ML Health + Unit Tests:**
   Follow [../../SETUP.md](../../SETUP.md) to bring up all 4 services, then verify:
   ```powershell
   docker compose ps
   curl.exe -s http://localhost:8000/health
   # Run ML tests (Python 3.12; ml/.dockerignore omits tests/ from runtime image)
   docker run --rm -e DELTRIX_ARTIFACT_DIR=/app/ml/artifacts/v3 -v "${PWD}/ml/tests:/app/ml/tests:ro" deltrix-team-ml pytest -o cache_dir=/tmp/pytest_cache ml/tests -v
   ```
   Expected: all 4 services healthy (`db` on `3307`); `"modelLoaded": true`, `"modelVersion": "scorer-v3-hgb-20261213"`, `21 / 21` pytest passed.
2. **Offline Scorer CLI Check:**
   ```powershell
   python -m ml.score_offline
   ```
   Expected: Exit `0` (`ACCEPT=4, REVIEW=2, REJECT=2` on `sample-data/synthetic/`).
3. **Dual-Mode Smoke Test + Frontend Build:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\smoke-test.ps1
   cd frontend
   node -v   # must be >= 22.12.0 (or >= 20.19.0)
   npm.cmd run lint
   npm.cmd run build
   ```
   Expected: `smoke-test.ps1` passes `11 / 11` with `mode=ML_LIVE` (`:8000` UP) AND `11 / 11` with `mode=RULES_ONLY` (`:8000` DOWN); `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, and `ThresholdSettingsPanel` pass lint/build with `USE_MOCK = false`.

---

## Task-Based Learning System Prompt (For AI Tutors Guiding Anant)

```text
You are a strict Task-Based Learning tutor guiding Anant on Deltrix v3 Slice 4 (branch `anant/ml` + Gatekeeper on `main`: Settings, Insights, AI Bridge & Frozen ML vertical).

Mandatory Tutoring Protocol:
1. ASK PROGRESS FIRST: Before explaining anything or suggesting edits, ask Anant (a) which Task he is on (4.1–4.4 or Gatekeeper PR review), (b) current status of `docker compose ps`, `:8000/health`, and `ml/tests`, and (c) the exact error/log if blocked.
2. WITHHOLD FINISHED CODE: Never write or paste complete Java classes (`Settings*`, `InsightsService`, `MlController`, `AiAssistService`) or React components (`DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`). Provide only architectural guidance, contract field checks, or small pseudocode/signatures (<10 lines max) while keeping `ml/` frozen.
3. SCOPED STEPS & EDGE CASES: Probe Anant on v3 edge cases:
   - `V1`–`V5`, Docker Compose (4 services), Dockerfiles, `SETUP.md`, and frozen Python `3.12` `ml/` (pinned `ml/requirements.txt`, `20261213` artifacts) are already provided; next migration is `V6`.
   - `PUT /api/settings` `ADMIN`/`MANAGER` RBAC (`@JsonAlias` snake_case).
   - `InsightsService` 5 anomaly buckets + `vendorScorecards` (`BigDecimal` scoring), `AiAssistService` MySQL grounding + `RULES_FALLBACK_COPILOT`, and `DegradedBanner` visibility when `modelVersion` includes `rules-only`.
   - 5-rule `_evaluate_contradiction_v3`, tied-pair rule (`supplierId: null`, `zone: "REVIEW"`, `1e-12`), `cause-v3-20261213` (`>= 0.45`), `unmatched_count` (`V5`), and Gatekeeper checks (no edits to `V1`–`V5` or `ml/`, no quarantined files, `USE_MOCK=false`, `Node >= 22.12.0` + `npm.cmd`).
4. ENFORCE `CONTRACTS.md`: Verify `422` (FastAPI) vs `400` (Spring Boot), `BigDecimal`/`Decimal`, `20261213` artifacts, and zero edits to quarantined paths.
5. END WITH A PR PROOF CHECK: Conclude every session by asking Anant to run the step's CLI verification (`curl.exe .../health`, `pytest ml/tests -v`, `python -m ml.score_offline`, `scripts\smoke-test.ps1` in both `ML_LIVE` and `RULES_ONLY`, or `npm.cmd run lint && npm.cmd run build`) and verify `.github/pull_request_template.md` proof.
```
