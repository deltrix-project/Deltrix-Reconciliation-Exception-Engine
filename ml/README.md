# Deltrix ML Service

FastAPI scoring, root-cause classification, and post-prediction AI copilot service (`ml/scoring_service.py`), plus offline synthetic data generation, training, and evaluation scripts.

> **Important:** All datasets and evaluation metrics are **synthetic data**. Do not treat benchmark numbers as real supplier feed performance.

- **Documentation:** See [docs/ml.md](../docs/ml.md) for the verified pipeline diagram, committed `ml/artifacts/v3/latest.json` registry, synthetic test benchmarks, guardrails, and copilot fallback chain. See [docs/evaluation_v3.md](../docs/evaluation_v3.md) for the full evaluation report and plots.
- **Pinned runtime:** Python `3.12` and `ml/requirements.txt` (`scikit-learn==1.4.2` required so committed `.joblib` artifacts load cleanly). Docker installs `libgomp1` for `HistGradientBoostingClassifier`.
- **Active committed artifacts (`ml/artifacts/v3/`):**
  - `scorer-v3-hgb-20261213.joblib` (default champion)
  - `scorer-v3-rf-20261213.joblib`
  - `scorer-v3-logreg-20261213.joblib`
  - `cause-v3-20261213.joblib`
  - `latest.json`, `benchmarks_v3.json`
- **Serve locally:**

```powershell
$env:DELTRIX_ARTIFACT_DIR = "ml\artifacts\v3"
.\ml\.venv\Scripts\python.exe -m uvicorn ml.scoring_service:app --host 127.0.0.1 --port 8000
```

- **Run tests:**

```powershell
.\ml\.venv\Scripts\python.exe -m pytest ml\tests -v
```

- **Offline scoring CLI:**

```powershell
.\ml\.venv\Scripts\python.exe -m ml.score_offline
```

- **Regenerate v3 synthetic dataset & retrain (optional, not required to run the app):**

```powershell
powershell -ExecutionPolicy Bypass -File ml\run_v3_pipeline.ps1 -Seed 42 -BooksCount 60000 -Difficulty realistic
```

*(Note: `backend/src/main/java/com/deltrix/ml/LiveMlClient.java` already implements multi-vendor blocking and `POST /classify-causes` integration.)*
