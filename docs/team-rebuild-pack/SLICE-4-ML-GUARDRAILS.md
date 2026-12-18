# Slice 4 — Frozen ML Service, Contradiction Guardrails & Smoke Harness (`anant/ml`)

- **Owner / Gatekeeper:** Anant (Locked Gatekeeper)
- **Branch:** `anant/ml` (**Frozen** — no teammate edits; Anant owns `:8000`, `ml/`, and weekend PR gatekeeper sign-off into `main`)
- **Budget:** ~15–20 hours total across Dec 18, 2026 – Feb 1, 2027 (mostly packaging, contract support, and E2E verification)
- **Frozen Artifacts & Code (`ml/`, `20261213` build):**
  - `ml/scoring_service.py` (FastAPI service on `:8000`)
  - `ml/features_v3.py`, `ml/features.py`, `ml/assign_matches.py`, `ml/cause_classifier.py`, `ml/decision_zones.py`, `ml/group_detector.py`, `ml/gemini_copilot.py`, `ml/score_offline.py`
  - `ml/artifacts/v3/latest.json`, `benchmarks_v3.json`, `scorer-v3-hgb-20261213.joblib`, `scorer-v3-rf-20261213.joblib`, `scorer-v3-logreg-20261213.joblib`, `cause-v3-20261213.joblib`, and their `*_metadata.json` files (`*20261210*` artifacts are quarantined/superseded)
  - `ml/requirements.txt` (`scikit-learn==1.4.2`, `fastapi==0.165.2`, `uvicorn==0.56.0`, `rapidfuzz==3.14.7`, `scipy==1.13.1`, `joblib==1.4.2`, `pandas==2.2.2`, `numpy==1.26.4`, `httpx==0.28.1`)
- **Non-Negotiable Rule:** Nobody except Anant edits `anant/ml`, `ml/scoring_service.py`, `ml/features_v3.py`, `ml/train_v3.py`, or `ml/artifacts/v3/*20261213*.joblib`. Teammates consume `:8000` via `LiveMlClient` and the frozen contract in `CONTRACTS.md`.

---

## Unblocks

| What Slice 4 Delivers | Who It Unblocks |
|---|---|
| Running FastAPI ML service on `http://localhost:8000` (or `ml` Docker service) | **Slice 2** (`LiveMlClient`, `MlMatcherService`, `AiAssistService`) & **Slice 3** (`CaseService` cause enrichment, `ModelCardModal`) |
| `scripts/smoke-test.ps1` + `RULES_ONLY` fallback test | Whole team weekly integration gates & Feb 1 freeze verification |

---

## Day-by-Day Execution Plan

### Days 1–5 (Task 4.1): Package Frozen ML Artifacts & Verify `:8000` Startup
- Copy frozen `ml/` runtime scripts, `ml/requirements.txt`, `ml/artifacts/v3/`, `ml/tests/`, and `sample-data/synthetic/` into the team repo.
- Create Python virtualenv, install `pip install -r ml/requirements.txt` (`scikit-learn==1.4.2` must match pickled `.joblib` artifacts).
- Start FastAPI (`$env:DELTRIX_ARTIFACT_DIR = "ml\artifacts\v3"; python -m uvicorn ml.scoring_service:app --host 127.0.0.1 --port 8000`) — or via Compose `ml` service on `8000:8000`.
- Verify `GET http://localhost:8000/health` returns `modelLoaded: true`, `modelVersion: "scorer-v3-hgb-20261213"`, `artifactsReady: true`.
- Verify `GET http://localhost:8000/model-info` returns all 3 `availableModels` and 38 `features`.
- **Day 5 Gate:** `/health`, `/model-info`, and `pytest ml/tests -v` pass `21 / 21`.

### Days 6–15 (Task 4.2): Contract Support for Slice 2 & Slice 3
- Support Slice 2 on `LiveMlClient` block structure (`ALL` vs 2-char vendor prefix buckets), `Decimal` amount strings, `reasons` extraction, `featureSignals` JSON mapping, and `modelChoice` (`hist_gradient_boosting` | `random_forest` | `logistic_regression`).
- Support Slice 3 on `cause_classifier` alignment (`CAUSE_CONFIDENCE_THRESHOLD = 0.45` matching `LiveMlClient.classifyCauses`), contradiction flags (`contradictionTriggered`, `contradictionReason`), and `/ai-assist/analyze` (`APPLIED_AI_COPILOT` vs backend `RULES_FALLBACK_COPILOT`).
- **Day 15 Gate:** Slice 2 `LiveMlClient` successfully scores `sample-data/synthetic/books.csv` + `supplier.csv` against `:8000` with `mode="ML_LIVE"`.

### Days 16–25 (Task 4.3): Smoke Test (`smoke-test.ps1`) + Live & `RULES_ONLY` Fallback Gates
- Maintain `scripts/smoke-test.ps1` (health check -> login -> upload `BOOKS` -> upload `SUPPLIER` -> duplicate check -> `POST /api/reconciliations` -> `GET /pairs?zone=ACCEPT|REVIEW|REJECT|UNMATCHED` -> `GET /api/cases?sort=priority`).
- Run `smoke-test.ps1` **twice**:
  1. **ML Online (`:8000` UP):** Confirm `mode=ML_LIVE`, `accepted >= 1`, `review >= 1` (`INV-2001` vs `INV-2009`), `unmatched >= 1` (`INV-3001`), and worklist case created.
  2. **ML Stopped (`:8000` DOWN):** Stop ML container/process, run `smoke-test.ps1` again (using a new period like `2026-12`), confirm `mode=RULES_ONLY`, `modelVersion=rules-only`, and HTTP `200` on reconciliation.
- Run offline scorer CLI check: `python -m ml.score_offline` on `sample-data/synthetic/`.
- **Day 25 Gate:** Both `ML_LIVE` and stopped-ML `RULES_ONLY` smoke runs pass `11 / 11` checks.

### Days 26–32 (Task 4.4): Model Card Metrics & C-DAC Viva Prep Notes
- Document exact sealed test-set numbers from `ml/artifacts/v3/benchmarks_v3.json` and `scorer-v3-hgb-20261213_metadata.json` for viva defense (see below).
- Rehearse architecture + guardrail Q&A with all 4 teammates ahead of the Feb 1, 2027 freeze.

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
1. **Why 38 features (`features_v3.py`) instead of 9?** Captures OCR confusion (`O/0`, `I/1`, `S/5`), Damerau-Levenshtein transpositions, GST tax-variant ratios, day/month date swaps, credit-note sign matching, and block-level affinity/rarity features so the champion reaches `95.58%` recall at `0.00%` false-accept rate (vs `55.57%` recall for deterministic rules).
2. **Why isotonic calibration & cost-sensitive thresholds?** `wrong_auto_accept` carries cost `50.0` vs `1.0` for `manual_review` (`scorer-v3-hgb-20261213_metadata.json`). Isotonic calibration ensures predicted probabilities reflect true match odds so `zoneAccept=0.90` / `zoneReject=0.30` (or tuned `0.88`/`0.20`) cleanly separate safe auto-accepts from human review.
3. **Why does the Contradiction Guardrail exist (`_evaluate_contradiction_v3`)?** Even if a classifier outputs score `>= zoneAccept`, contradictory signals (non-alias vendor mismatch, `<55%` invoice similarity, `>35d` date gap without day/month swap, `>35%` non-tax amount gap, or credit-note sign mismatch) force an automatic downgrade to `REVIEW` with `contradictionTriggered=true`.
4. **Why `RULES_ONLY` fallback (`MlMatcherService`)?** Accounting close cannot halt if the Python container restarts or times out (`ML_TIMEOUT_MS=30000`). Java falls back to `ExactMatchPass` -> `ToleranceMatchPass` -> `TypoMatchPass` and visibly labels the run `RULES_ONLY` / `rules-only`.
5. **Why positive-only CSV ingestion vs negative credit-note ML features?** Backend CSV ingestion (`Normalizer.parsePositiveAmount`) enforces positive invoice amounts (`amount > 0`) as a strict ledger guardrail, while the ML service separately supports negative credit-note features directly on `/score-and-assign`.

---

## Binary Pass Gate (Must Attach Proof to PR)

1. **ML Service Health & Unit Tests:**
   ```powershell
   curl.exe -s http://localhost:8000/health
   python -m pytest ml\tests -v
   ```
   Expected: `"modelLoaded": true`, `"modelVersion": "scorer-v3-hgb-20261213"`, `21 / 21` pytest passed.
2. **Offline Scorer CLI Check:**
   ```powershell
   python -m ml.score_offline
   ```
   Expected: Exit `0` (`ACCEPT=4, REVIEW=2, REJECT=2` on `sample-data/synthetic/`).
3. **Live & Fallback Smoke Test:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\smoke-test.ps1
   ```
   Expected: Passes with `mode=ML_LIVE` when `:8000` is running, AND passes with `mode=RULES_ONLY` when `:8000` is stopped.
