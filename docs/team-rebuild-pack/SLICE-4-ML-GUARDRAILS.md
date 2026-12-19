# Slice 4 — Settings, Insights, AI Bridge & Frozen ML Vertical (`anant/ml` + Gatekeeper)

- **Owner / Gatekeeper:** Anant (Locked Gatekeeper on `main` and `anant/ml`)
- **Branch:** `anant/ml` (**Frozen `ml/`** — no teammate edits; Anant owns `:8000`, `ml/`, infra baseline, `V3` `settings`, `InsightsService` (sole owner), `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, and weekend PR sign-off into `main`)
- **Budget:** ~23–27 hours total across Dec 18, 2026 – Feb 1, 2027 (Phase 0 freeze + Settings/Insights/AI bridge + Gatekeeper PR reviews; `DashboardPage` moved to Slice 1 and `VendorsPage` moved to Slice 3 to balance workload across Slices 1–3)
- **Vertical Scope:**
  - **Tables & Seeds (`V3`):** `settings` + 5 seeded keys (`match_tolerance`, `zone_accept`, `zone_reject`, `due_days_default`, `due_days_by_cause`)
  - **Backend (`com.deltrix.common`, `com.deltrix.matching.InsightsService`, `com.deltrix.ml`):** `Setting`, `SettingRepository`, `SettingsService`, `SettingsController` (`GET /api/settings`, `PUT /api/settings`), `InsightsService` (`GET /api/runs/{id}/insights`), `MlController` (`GET /api/ml/info`, `POST /api/ai/analyze`), `AiAssistService` (grounded DB enrichment + `RULES_FALLBACK_COPILOT`)
  - **Frontend (`frontend/src/`):** `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`, `api/settings.js`, `api/ml.js`, `api/ai.js` (`DashboardPage` assigned to Slice 1; `VendorsPage` assigned to Slice 3)
  - **Frozen ML & Phase 0 Drop-In Baseline (Anant Only):** `ml/` (`:8000`, `20261213` artifacts, pinned `ml/requirements.txt`, 5-rule contradiction guardrail), `docker-compose.yml` (`3307:3306` + `mysqladmin ping` healthcheck), `.env.example`, `scripts/reset-db.ps1`, `scripts/smoke-test.ps1`, `sample-data/synthetic/*`, and `frontend/public/brand/deltrix-logo.png`
- **Non-Negotiable Rules:**
  - **ML Freeze:** Nobody except Anant edits `ml/` or pushes to `anant/ml`.
  - **Strict No-Code-From-v3 Rule:** Author Slice 4's Java (`Settings*`, `InsightsService`, `MlController`, `AiAssistService`), Flyway `V3` SQL, and React components (`DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`) from scratch against [CONTRACTS.md](./CONTRACTS.md) — never copy finished v3 Java/React/Flyway source files.
  - **Toolchain & `ml/requirements.txt` Audit Rule:** Standardize Python on **`3.11.x`**. Always inspect `ml/requirements.txt` directly (`Get-Content ml\requirements.txt`) before `pip install` and reconcile any doc-vs-lockfile discrepancies (see Audit Warning below). Keep Java **`17`** + repo `backend/pom.xml` Spring Boot parent (`3.5.16`), and Node.js **`>= 22.12.0`** (or `>= 20.19.0`) with **`npm.cmd`** and `USE_MOCK = false`.

---

## Week-by-Week Staged Upload Plan (Anant Only — Clean Commit History)

Rather than dumping all prebuilt assets into `main` on Day 1, **Anant (`anant/ml` -> `main`)** stages his prebuilt files **week-by-week** right as teammates need them, keeping every weekend PR small, cohesive, and deadlock-free:

| Week / Phase | Dates | What Anant Uploads / Builds (`anant/ml` -> `main`) | Why Nothing Breaks & Clean PR Scope |
|---|---|---|---|
| **Week 1 (Phase 0)** | **Dec 18 – Dec 24, 2026** | `docker-compose.yml` (`3307:3306`, `mysql:8.0`, `mysqladmin ping`), full `.env.example`, `scripts/reset-db.ps1`, `frontend/public/brand/deltrix-logo.png` | Unblocks Karishma's `V1`–`V2`, Maven boot, and `Layout.jsx` logo with zero Python/ML noise yet (`chore(infra): align docker-compose 3307, .env.example, reset-db, and brand asset`). |
| **Week 2 (Wave 1)** | **Dec 25, 2026 – Jan 5, 2027** | `V3__settings_and_seeds.sql` + `Setting`, `SettingsService`, `SettingsController`; `sample-data/synthetic/*` (`books.csv`, `supplier.csv`, `answer_key.csv`, `README.md`) | Unblocks Neha's `Normalizer` / `ImportService` CSV tests and Yugal's `CaseService` SLA thresholds (`feat(settings): add V3 settings API and synthetic CSV fixtures`). `:8000` is not called yet in Wave 1. |
| **Week 3 (Wave 2A)** | **Jan 6 – Jan 11, 2027** | Pinned `ml/requirements.txt` (Python `3.11.x`), frozen `ml/` runtime (`scoring_service.py`, `features.py`, `features_v3.py`, `assign_matches.py`, `cause_classifier.py`, `decision_zones.py`, `group_detector.py`, `gemini_copilot.py`, `score_offline.py`, `ml/tests/*`), and all `ml/artifacts/v3/*20261213*` + `latest.json` + `benchmarks_v3.json` (exclude `*20261210*`) | Landed together in one PR so `/model-info` (`3` models) and `/classify-causes` pass `pytest ml\tests -v` (`21/21`) cleanly right as Neha starts `LiveMlClient` and Yugal wires `CauseClassificationPort` (`feat(ml): freeze v3 scoring service, 20261213 artifacts, and pinned requirements`). |
| **Week 4 (Wave 2B)** | **Jan 12 – Jan 17, 2027** | `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner.jsx`, `ThresholdSettingsPanel.jsx`, `scripts/smoke-test.ps1` | Lands right alongside Neha's `ReconciliationRun` / `MatchPair` (`V5`) so `GET /api/runs/{id}/insights` (consumed by Slice 1's `DashboardPage` and Slice 3's `VendorsPage`) and dual-mode `smoke-test.ps1` run against live runs (`feat(insights): add InsightsService, AI bridge, DegradedBanner, and smoke-test`). |
| **Week 5 (Wave 3)** | **Jan 18 – Jan 26, 2027** | `ModelCardModal.jsx`, `AiCopilotCard.jsx` (plugged into `EvidencePanel` & `ReviewQueuePage`), plus guardrail & dual-mode `smoke-test.ps1` verification | Completes the full live UI and end-to-end `ML_LIVE` + `RULES_ONLY` + contradiction checks (`feat(ui): add ModelCardModal and AiCopilotCard`). |
| **Week 6 (Freeze)** | **Jan 27 – Feb 1, 2027** | Freeze verification only: `reset-db.ps1` -> `mvnw.cmd test` -> `pytest ml\tests -v` -> `smoke-test.ps1` (`ML_LIVE` + `RULES_ONLY`) -> `npm.cmd run lint && npm.cmd run build` | Hard freeze **Feb 1, 2027** with clean proof attached on `main`. |

> **Python `3.11.x` & `ml/requirements.txt` Verification Rule:** Before Week 3's ML PR merges, the starter repo's `ml/requirements.txt` is unpinned and omits `httpx`. In Week 3, Anant replaces it with pinned Python `3.11.x` versions (`scikit-learn==1.4.2`, `scipy==1.13.1`, `joblib==1.4.2`, `pandas==2.2.2`, `numpy==1.26.4`, `fastapi`, `uvicorn`, `rapidfuzz`, `httpx`, `pytest`); teammates must inspect `Get-Content ml\requirements.txt` before `pip install`.

---

## Unblocks & Cross-Slice Interface Boundaries

| What Slice 4 Delivers | Who It Unblocks | Contract / Boundary |
|---|---|---|
| Aligned `docker-compose.yml` (`3307:3306` + `mysqladmin ping` healthcheck), `.env.example`, `scripts/reset-db.ps1`, `V3` `settings` + `SettingsService`/`SettingsController` | **Slice 1, 2, 3** | Provides clean DB infra and typed `BigDecimal`/int settings (`match_tolerance`, `zone_accept`, `zone_reject`, `due_days_default`, `due_days_by_cause`) |
| Frozen `:8000` FastAPI service (`20261213` artifacts, `/health`, `/model-info`, `/score-and-assign`, `/classify-causes`, `/ai-assist/analyze`) | **Slice 2** (`LiveMlClient`, `MlMatcherService`) & **Slice 3** (`classifyCauses` -> `CaseService`) | Contract in `CONTRACTS.md` Section 4; `classifyCauses` returns probabilities consumed by `CauseClassificationPort` (`>= 0.45` threshold); 5-rule `_evaluate_contradiction_v3` downgrades conflicting `ACCEPT`s to `REVIEW` |
| `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel` | **Slice 1** (`DashboardPage`), **Slice 2** (`ResultsPage` hosts `DegradedBanner`/`AiCopilotCard`, `UploadPage` hosts `ThresholdSettingsPanel`) & **Slice 3** (`VendorsPage`, `ReviewQueuePage` hosts `AiCopilotCard`) | `GET /api/runs/{id}/insights`, `GET /api/ml/info`, `POST /api/ai/analyze` (`RULES_FALLBACK_COPILOT` when `:8000` is down) |
| `scripts/smoke-test.ps1` + Gatekeeper PR review | **Whole Team** | Verifies `ML_LIVE` and stopped-ML `RULES_ONLY` fallback on every wave & Feb 1 freeze |

### Non-Overlapping Flyway Migration Rule

- Slice 4 owns **`V3__*`** (`settings` table + 5 seeded keys).
- Merge `V3` alongside Slice 1 (`V1`–`V2`) in Phase 0 / Wave 1 so Slice 2 (`V4`–`V5`) and Slice 3 (`V6`) can depend on `settings` cleanly.

---

## Day-by-Day Vertical Execution Plan

### Week 1 (Phase 0 — Dec 18–24): Infra Parity & Brand Asset
- Land Week 1 baseline files (`docker-compose.yml` `3307:3306` + `mysqladmin ping`, full `.env.example`, `scripts/reset-db.ps1`, `frontend/public/brand/deltrix-logo.png`) on `anant/ml` and merge to `main`.
- **Week 1 Gate:** `docker compose up -d --wait` leaves `db` healthy on `3307`; `scripts/reset-db.ps1` runs cleanly.

### Week 2 (Wave 1 — Dec 25–Jan 5): `V3` Settings & Synthetic CSV Fixtures
- Author `V3__settings_and_seeds.sql` + `Setting`, `SettingRepository`, `SettingsService`, `SettingsController` (`GET /api/settings`, `PUT /api/settings` restricted to `ADMIN`, `MANAGER`).
- Upload `sample-data/synthetic/` (`books.csv`, `supplier.csv`, `answer_key.csv`, `README.md`) so Neha can test `Normalizer` and `ImportService` in Wave 1.
- **Week 2 Gate:** `V3` applies cleanly after `V1`–`V2`; `GET/PUT /api/settings` passes 4-role RBAC.

### Week 3 (Wave 2A — Jan 6–11): Freeze ML Runtime (`:8000`), `20261213` Artifacts & Pinned `requirements.txt`
- Upload frozen `ml/` runtime scripts, `ml/tests/*`, `ml/artifacts/v3/*20261213*` + `latest.json` + `benchmarks_v3.json` (exclude `*20261210*`), and pinned `ml/requirements.txt` (Python `3.11.x`) together in one clean PR.
- Create Python `3.11.x` virtualenv, verify `Get-Content ml\requirements.txt`, start `:8000` (`$env:DELTRIX_ARTIFACT_DIR = "ml\artifacts\v3"; python -m uvicorn ml.scoring_service:app --host 127.0.0.1 --port 8000`), and support Slice 2 (`LiveMlClient`) & Slice 3 (`CauseClassificationPort` `>= 0.45`).
- **Week 3 Gate:** ML `/health` returns `modelLoaded: true` (`scorer-v3-hgb-20261213`), `/model-info` lists all 3 models, and `pytest ml\tests -v` passes `21 / 21`.

### Week 4 (Wave 2B — Jan 12–17): `InsightsService`, `MlController`, `AiAssistService`, `DegradedBanner` & `smoke-test.ps1`
- Implement `InsightsService.java` (`GET /api/runs/{id}/insights`: `runSummary`, 5 `anomalies` buckets `duplicateInvoices`, `highValueOutliers`, `weekendPostings`, `offCyclePostings`, `contradictionOverrides`, `vendorScorecards` `0`–`100` & `LOW`/`MEDIUM`/`HIGH`/`CRITICAL` using `BigDecimal`).
- Implement `MlController` (`GET /api/ml/info`, `POST /api/ai/analyze`) and `AiAssistService` (MySQL grounding + `RULES_FALLBACK_COPILOT` when `:8000` is offline).
- Build **`DegradedBanner.jsx`**, **`ThresholdSettingsPanel.jsx`**, and upload **`scripts/smoke-test.ps1`** (exposes `GET /api/runs/{id}/insights` for Slice 1's `DashboardPage` and Slice 3's `VendorsPage`).
- **Week 4 Gate:** `GET /api/runs/{id}/insights`, `GET /api/ml/info`, `POST /api/ai/analyze`, and `DegradedBanner` work with `:8000` UP and with `:8000` stopped (`RULES_ONLY`).

### Week 5 (Wave 3 — Jan 18–26): `ModelCardModal`, `AiCopilotCard` & Dual-Mode Smoke Gates
- Build **`ModelCardModal.jsx`** and **`AiCopilotCard.jsx`** (integrated into `EvidencePanel` and `ReviewQueuePage`) with `USE_MOCK = false`.
- Run `scripts/smoke-test.ps1` **twice** (`ML_LIVE` with `:8000` UP, and `RULES_ONLY` with `:8000` DOWN on a fresh period like `2026-12`).
- **Week 5 Gate:** Both `smoke-test.ps1` runs pass `11 / 11`, and Slice 4 modals/components pass `npm.cmd run lint && npm.cmd run build` (Node `>= 22.12.0`).

### Week 6 (Freeze & Viva — Jan 27–Feb 1): Clean-Volume Verification & Viva Defense
- Run `python -m ml.score_offline` on `sample-data/synthetic/`, clean-volume `scripts/reset-db.ps1`, full `mvnw.cmd test`, `pytest ml\tests -v`, and dual-mode `smoke-test.ps1` on `main`.
- Rehearse sealed test-set benchmarks and architecture/guardrail viva Q&A with all 4 teammates ahead of the **Feb 1, 2027** hard freeze.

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
4. **Why `RULES_ONLY` fallback (`MlMatcherService`)?** Month-end close cannot halt if `:8000` restarts or times out (`ML_TIMEOUT_MS=30000`, `60000` >1000 books). Java degrades to `RuleMatcher` and surfaces `DegradedBanner` (`RULES-ONLY FALLBACK`).
5. **Why positive-only CSV ingestion vs negative credit-note ML features?** Backend CSV ingestion (`Normalizer.parsePositiveAmount`) enforces positive amounts (`> 0`) as a ledger guardrail, while the ML service separately models signed credit-note features on `/score-and-assign`.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **Docker & ML Health + Unit Tests (PowerShell):**
   ```powershell
   docker compose ps
   python --version   # must be 3.11.x
   Get-Content ml\requirements.txt
   curl.exe -s http://localhost:8000/health
   python -m pytest ml\tests -v
   ```
   Expected: `db` healthy on `3307`; `"modelLoaded": true`, `"modelVersion": "scorer-v3-hgb-20261213"`, `21 / 21` pytest passed.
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
1. ASK PROGRESS FIRST: Before explaining anything or suggesting edits, ask Anant (a) which Day/Task he is on (4.1–4.4 or Gatekeeper PR review), (b) current status of `docker compose ps`, `:8000/health`, and `ml/tests`, and (c) the exact error/log if blocked.
2. WITHHOLD FINISHED CODE: Never write or paste complete Java classes (`Settings*`, `InsightsService`, `MlController`, `AiAssistService`), Flyway `V3` SQL, React components (`DegradedBanner`, `ModelCardModal`, `AiCopilotCard`, `ThresholdSettingsPanel`), or Python ML modules. Provide only architectural guidance, contract field checks, or small pseudocode/signatures (<10 lines max) while keeping `ml/` frozen.
3. 60–90 MINUTE SCOPED STEPS & EDGE CASES: Scope each session to one 60–90 min goal and probe Anant on v3 edge cases:
   - Python `3.11.x` virtualenv + inspecting `ml/requirements.txt` directly (unpinned vs `scikit-learn==1.4.2` artifact compatibility) before `pip install`.
   - `docker-compose.yml` alignment (`3307:3306`, `mysqladmin ping`), `.env.example`, `V3` non-overlapping `settings` slot, and `PUT /api/settings` `ADMIN`/`MANAGER` RBAC (`@JsonAlias` snake_case).
   - `InsightsService` 5 anomaly buckets + `vendorScorecards` (`BigDecimal` scoring), `AiAssistService` MySQL grounding + `RULES_FALLBACK_COPILOT`, and `DegradedBanner` visibility when `modelVersion` includes `rules-only`.
   - 5-rule `_evaluate_contradiction_v3`, `cause-v3-20261213` (`>= 0.45`), and Gatekeeper checks (non-overlapping `V1`–`V6` Flyway numbering, no quarantined files, `USE_MOCK=false`, `Node >= 22.12.0` + `npm.cmd`).
4. ENFORCE `CONTRACTS.md`: Verify `422` (FastAPI) vs `400` (Spring Boot), `BigDecimal`/`Decimal`, `20261213` artifacts, and zero edits to `CONTRACTS.md` or quarantined paths.
5. END WITH A PR PROOF CHECK: Conclude every session by asking Anant to run the step's CLI verification (`curl.exe .../health`, `python -m pytest ml\tests -v`, `python -m ml.score_offline`, `scripts\smoke-test.ps1` in both `ML_LIVE` and `RULES_ONLY`, or `npm.cmd run lint && npm.cmd run build`) and verify `.github/pull_request_template.md` proof.
```
