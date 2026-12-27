"""Focused M17 checks for generation, pair features, and the scoring API."""

import csv
import importlib.util
import json
from pathlib import Path
from decimal import Decimal

import joblib
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ml.features import FEATURE_NAMES, build_pair_features, normalize_identifier
from ml.scoring_service import ML_DIR, create_app


REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = REPO_ROOT / "ml" / "generate_v2.py"


def run_generator(output_dir: Path, books_count: int = 40) -> None:
    """Run the script in an isolated module namespace with temporary CLI args."""
    spec = importlib.util.spec_from_file_location("generate_v2_test_run", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    import sys

    old_argv = sys.argv
    try:
        sys.argv = [str(GENERATOR), "--books-count", str(books_count), "--output-dir", str(output_dir)]
        spec.loader.exec_module(module)
    finally:
        sys.argv = old_argv


def read_csv(path: Path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_generator_is_seeded_and_writes_contract(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    run_generator(first)
    run_generator(second)

    expected = {"books.csv", "supplier.csv", "answer_key.csv"}
    assert {path.name for path in first.iterdir()} == expected
    assert {name: (first / name).read_bytes() for name in expected} == {
        name: (second / name).read_bytes() for name in expected
    }

    books = read_csv(first / "books.csv")
    suppliers = read_csv(first / "supplier.csv")
    answer_key = read_csv(first / "answer_key.csv")
    assert len(books) == 40
    assert len(suppliers) >= len(books)
    assert {"id", "vendor", "invoice", "date", "amount"} <= set(books[0])
    assert {"books_id", "supplier_id", "truth", "scenario"} <= set(answer_key[0])
    assert len({row["id"] for row in suppliers}) == len(suppliers)
    assert {row["scenario"] for row in answer_key} >= {"clean", "duplicate_supplier"}


def test_features_normalize_and_use_exact_decimal_amounts():
    book = {"vendor": " vnd-101 ", "invoice": "INV/1001", "date": "2026-10-01", "amount": "100.00"}
    supplier = {"vendor": "VND101", "invoice": "inv-1001", "date": "2026-10-04", "amount": "99.40"}

    assert normalize_identifier(book["invoice"]) == "INV1001"
    features = build_pair_features(book, supplier)
    assert tuple(features) == FEATURE_NAMES
    assert features["invoice_exact"] == 1
    assert features["amount_gap_rupees"].as_tuple().exponent == -2
    assert features["amount_gap_rupees"] == Decimal("0.60")
    assert features["date_gap_days"] == 3
    assert features["vendor_exact"] == 1
    assert sum(features[key] for key in ("vendor_exact", "vendor_one_char_off", "vendor_different")) == 1


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [("amount", "NaN", "finite"), ("date", "2026-02-30", "YYYY-MM-DD"), ("invoice", " ", "invoice")],
)
def test_features_reject_invalid_required_values(field, value, message):
    book = {"vendor": "VND-101", "invoice": "INV-1", "date": "2026-10-01", "amount": "10.00"}
    supplier = dict(book)
    book[field] = value
    with pytest.raises(ValueError, match=message):
        build_pair_features(book, supplier)


class FakeModel:
    """Small deterministic model stand-in; tests service flow without artifacts."""

    coef_ = np.ones((1, len(FEATURE_NAMES)))

    def predict_proba(self, rows):
        probabilities = []
        for row in rows:
            # Exact invoice pairs get a high score; different invoice gets a low score.
            positive = row[1] == 1
            probabilities.append([0.001 if positive else 0.999, 0.999 if positive else 0.001])
        return np.asarray(probabilities)


@pytest.fixture
def service_client(tmp_path):
    model_path = tmp_path / "fake.joblib"
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(json.dumps({"model_version": "test-model", "feature_names": list(FEATURE_NAMES)}), encoding="utf-8")
    # create_app uses joblib.load; patch it narrowly so no committed model files are needed.
    import ml.scoring_service as service

    original_load = service.joblib.load
    service.joblib.load = lambda path: FakeModel()
    try:
        with TestClient(create_app(model_path, metadata_path)) as client:
            yield client
    finally:
        service.joblib.load = original_load


def test_service_health_model_info_and_assignment(service_client):
    client = service_client
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["modelLoaded"] is True
    assert health["modelVersion"] == "test-model"
    assert health["artifactsReady"] is True

    info = client.get("/model-info").json()
    assert info["modelVersion"] == "test-model"
    assert info["features"] == list(FEATURE_NAMES)
    assert info["zoneAccept"] == 0.9
    assert info["zoneReject"] == 0.3

    body = {"blocks": [{"blockId": "b1", "books": [
        {"id": "1", "vendor": "VND-101", "invoice": "INV-1", "date": "2026-10-01", "amount": "100.00"},
        {"id": "2", "vendor": "VND-101", "invoice": "INV-2", "date": "2026-10-01", "amount": "200.00"},
    ], "suppliers": [
        {"id": "10", "vendor": "VND101", "invoice": "INV-1", "date": "2026-10-01", "amount": "100.00"},
    ]}]}
    response = client.post("/score-and-assign", json=body)
    assert response.status_code == 200
    payload = response.json()
    assert payload["modelVersion"] == "test-model"
    rows = payload["results"]
    assert len(rows) == 2
    assert rows[0]["supplierId"] == "10"
    assert rows[0]["zone"] == "ACCEPT"
    assert rows[0]["modelVersion"] == "test-model"
    assert rows[0]["featureSignals"]["invoiceExact"] is True
    assert rows[0]["featureSignals"]["vendorMatch"] == "EXACT"
    assert "Exact normalized invoice match" in rows[0]["reasons"]
    assert rows[1]["supplierId"] is None
    assert rows[1]["zone"] == "REJECT"


def _build_synthetic_v1_artifacts(target_dir: Path):
    """Fit small deterministic v1 models in tmp_path when gitignored m08 artifacts are absent."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression

    rng = np.random.default_rng(42)
    X_pos = np.tile(np.array([1.0, 1.0, 0.0, 0.0, 2.0, 1.0, 0.0, 0.0, 1.0]), (40, 1))
    X_pos = np.clip(X_pos + rng.normal(0.0, 0.02, X_pos.shape), 0.0, 10.0)
    X_pos[:, 4] = rng.uniform(0.0, 30.0, size=40)
    X_pos[:10, 5] = 0.0
    X_pos[:10, 6] = 1.0
    X_neg = np.tile(np.array([0.2, 0.0, 0.5, 250.0, 2.0, 1.0, 0.0, 0.0, 0.0]), (40, 1))
    X_neg = np.maximum(0.0, X_neg + rng.normal(0.0, 0.02, X_neg.shape))
    X = np.vstack([X_pos, X_neg])
    y = np.array([1] * 40 + [0] * 40)

    lr = LogisticRegression(random_state=42).fit(X, y)
    hgb = HistGradientBoostingClassifier(
        max_iter=20, max_leaf_nodes=8, min_samples_leaf=1, random_state=42
    ).fit(X, y)

    target_dir.mkdir(parents=True, exist_ok=True)
    lr_path = target_dir / "logistic_regression.joblib"
    hgb_path = target_dir / "hist_gradient_boosting.joblib"
    meta_path = target_dir / "logistic_regression_metadata.json"
    joblib.dump(lr, lr_path)
    joblib.dump(hgb, hgb_path)
    meta_path.write_text(
        json.dumps(
            {
                "model_version": "M08-logistic-v1",
                "feature_names": list(FEATURE_NAMES),
                "training_date": "2026-12-09",
                "algorithm": "scikit-learn LogisticRegression",
                "comparison": {
                    "logistic_regression": {"precision": 1.0, "recall": 1.0, "f1": 1.0},
                    "rules": {"precision": 1.0, "recall": 0.8},
                },
                "optional_gradient_boosting": {
                    "model_version": "M09-hist-gradient-boosting-v1",
                    "algorithm": "HistGradientBoostingClassifier",
                    "metrics": {"precision": 1.0, "recall": 1.0},
                    "feature_importances": {name: 1.0 / len(FEATURE_NAMES) for name in FEATURE_NAMES},
                },
            }
        ),
        encoding="utf-8",
    )
    return lr_path, hgb_path


def test_real_artifact_loads_and_exposes_model_info_and_dynamic_thresholds():
    from ml.scoring_service import create_app

    m08_dir = ML_DIR / "artifacts" / "m08"
    if (m08_dir / "hist_gradient_boosting.joblib").is_file():
        app = create_app(artifact_dir=m08_dir)
        expected_version = "M09-hist-gradient-boosting-v1"
        expected_thresholds = {"zoneAccept": 0.9, "zoneReject": 0.3}
    else:
        app = create_app()
        expected_version = "scorer-v3-hgb-20261213"
        expected_thresholds = {"zoneAccept": 0.88, "zoneReject": 0.2}

    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["status"] == "ok"
        assert health["modelLoaded"] is True
        assert health["artifactsReady"] is True
        assert health["modelVersion"] == expected_version

        info = client.get("/model-info").json()
        assert info["modelVersion"] == expected_version
        assert info["precision"] is not None
        assert info["recall"] is not None
        assert info["f1"] is not None
        assert info["falseAcceptRate"] is not None
        assert info["featureImportances"]
        assert info["activeThresholds"] == expected_thresholds

        # Dynamic threshold tuning check: verify overriding zoneAccept/zoneReject changes zone classification
        body_accept_override = {
            "zoneAccept": 0.999999,
            "zoneReject": 0.30,
            "blocks": [
                {
                    "blockId": "VND-101",
                    "books": [
                        {"id": "1", "vendor": "VND-101", "invoice": "INV-1001", "date": "2026-10-01", "amount": "100.00"}
                    ],
                    "suppliers": [
                        {"id": "10", "vendor": "VND-101", "invoice": "INV-1009", "date": "2026-10-05", "amount": "110.00"}
                    ],
                }
            ],
        }
        resp = client.post("/score-and-assign", json=body_accept_override)
        assert resp.status_code == 200
        row = resp.json()["results"][0]
        assert row["zone"] in ("REVIEW", "REJECT")
        assert row["featureSignals"]["amountGap"] == 10.0
        assert row["featureSignals"]["dateGapDays"] == 4

        # Raising zoneReject to 0.98 pushes a mismatched pair into REJECT
        body_reject_override = {
            "zoneAccept": 0.99,
            "zoneReject": 0.98,
            "blocks": [
                {
                    "blockId": "VND-101",
                    "books": [
                        {"id": "1", "vendor": "VND-101", "invoice": "INV-1001", "date": "2026-10-01", "amount": "100.00"}
                    ],
                    "suppliers": [
                        {"id": "10", "vendor": "VND-101", "invoice": "INV-9999", "date": "2026-10-20", "amount": "180.00"}
                    ],
                }
            ],
        }
        resp2 = client.post("/score-and-assign", json=body_reject_override)
        assert resp2.status_code == 200
        assert resp2.json()["results"][0]["zone"] == "REJECT"


def test_contradiction_guardrail_downgrades_high_score_to_review(tmp_path):
    from ml.scoring_service import CONTRADICTION_WARNING, create_app

    m08_dir = ML_DIR / "artifacts" / "m08"
    if (m08_dir / "hist_gradient_boosting.joblib").is_file():
        art_dir = m08_dir
    else:
        art_dir = tmp_path / "m08_fixture"
        _build_synthetic_v1_artifacts(art_dir)

    with TestClient(create_app(artifact_dir=art_dir)) as client:
        # Case A: large date gap (>14 days) despite identical invoice and amount
        date_body = {
            "blocks": [
                {
                    "blockId": "VND-101",
                    "books": [
                        {"id": "1", "vendor": "VND-101", "invoice": "INV-1001", "date": "2026-10-01", "amount": "100.00"}
                    ],
                    "suppliers": [
                        {"id": "10", "vendor": "VND-101", "invoice": "INV-1001", "date": "2026-10-25", "amount": "100.00"}
                    ],
                }
            ]
        }
        date_row = client.post("/score-and-assign", json=date_body).json()["results"][0]
        assert date_row["zone"] == "REVIEW"
        assert date_row["featureSignals"]["contradictionTriggered"] is True
        assert CONTRADICTION_WARNING in date_row["reasons"]

        # Case B: vendor 1-char mismatch despite identical invoice, date, amount
        vendor_body = {
            "blocks": [
                {
                    "blockId": "VND-101",
                    "books": [
                        {"id": "1", "vendor": "VND-101", "invoice": "INV-1001", "date": "2026-10-01", "amount": "100.00"}
                    ],
                    "suppliers": [
                        {"id": "10", "vendor": "VND-102", "invoice": "INV-1001", "date": "2026-10-01", "amount": "100.00"}
                    ],
                }
            ]
        }
        vendor_row = client.post("/score-and-assign", json=vendor_body).json()["results"][0]
        assert vendor_row["zone"] == "REVIEW"
        assert vendor_row["featureSignals"]["contradictionTriggered"] is True
        assert CONTRADICTION_WARNING in vendor_row["reasons"]


def test_ai_assist_analyze_for_review_pair_and_exception():
    from ml.scoring_service import create_app

    with TestClient(create_app()) as client:
        pair_resp = client.post(
            "/ai-assist/analyze",
            json={
                "pairId": 1003,
                "booksRecord": {"vendor": "VND-109", "invoice": "INV-8821", "date": "2026-11-11", "amount": "3120.00"},
                "supplierRecord": {"vendor": "VND-109", "invoice": "INV-8827", "date": "2026-11-14", "amount": "3120.00"},
                "score": 0.745,
                "zone": "REVIEW",
                "tolerance": "1.00",
            },
        )
        assert pair_resp.status_code == 200
        pair_data = pair_resp.json()
        assert "INV-8821" in pair_data["diagnosis"]
        assert "INV-8827" in pair_data["diagnosis"]
        assert pair_data["recommended_action"]
        assert pair_data["suggested_note"]
        assert "VND-109" in pair_data["vendor_email_draft"]

        case_resp = client.post(
            "/ai-assist/analyze",
            json={
                "caseId": 502,
                "vendor": "VND-107",
                "invoice": "INV-3092",
                "valueAmount": "8500.00",
                "cause": "AMOUNT_GAP",
                "dueDate": "2026-12-11",
                "ageDays": 19,
                "record": {"vendor": "VND-107", "invoice": "INV-3092", "date": "2026-10-18", "amount": "8500.00"},
            },
        )
        assert case_resp.status_code == 200
        case_data = case_resp.json()
        assert "8500.00" in case_data["diagnosis"]
        assert "INV-3092" in case_data["vendor_email_draft"]
        assert case_data["recommended_action"]
        assert case_data["suggested_note"]


def test_fast_vectorized_block_matches_exact_block(tmp_path):
    from ml.scoring_service import DEFAULT_GRADIENT_MODEL, _score_vendor_block_exact, _score_vendor_block_fast

    m08_lr = ML_DIR / "artifacts" / "m08" / "logistic_regression.joblib"
    if m08_lr.is_file() and DEFAULT_GRADIENT_MODEL.is_file():
        model_paths = (m08_lr, DEFAULT_GRADIENT_MODEL)
    else:
        model_paths = _build_synthetic_v1_artifacts(tmp_path / "m08_fast")

    for path in model_paths:
        model = joblib.load(path)
        books = [
            {"id": "1", "vendor": "VND-101", "invoice": "INV-1001", "date": "2026-10-01", "amount": Decimal("100.00")},
            {"id": "2", "vendor": "VND-101", "invoice": "INV-1002", "date": "2026-10-02", "amount": Decimal("250.00")},
            {"id": "3", "vendor": "VND-101", "invoice": "INV-9999", "date": "2026-10-03", "amount": Decimal("500.00")},
        ]
        suppliers = [
            {"id": "10", "vendor": "VND101", "invoice": "INV/1001", "date": "2026-10-01", "amount": Decimal("100.00")},
            {"id": "11", "vendor": "VND101", "invoice": "INV-1009", "date": "2026-10-02", "amount": Decimal("250.00")},
        ]
        exact_assign, exact_amb, exact_best = _score_vendor_block_exact(books, suppliers, model, reject_threshold=0.30)
        fast_assign, fast_amb, fast_best, _ = _score_vendor_block_fast(books, suppliers, model, reject_threshold=0.30)

        assert set(exact_assign) == set(fast_assign)
        for k in exact_assign:
            assert exact_assign[k][0] == fast_assign[k][0]
            assert abs(exact_assign[k][1] - fast_assign[k][1]) < 1e-4
        assert exact_amb == fast_amb
        for k in exact_best:
            assert exact_best[k][0] == fast_best[k][0]
            assert abs(exact_best[k][1] - fast_best[k][1]) < 1e-4


def test_service_reports_ambiguous_duplicate_candidates_for_review(service_client):
    body = {"blocks": [{"blockId": "dup", "books": [
        {"id": "1", "vendor": "VND-101", "invoice": "INV-1", "date": "2026-10-01", "amount": "100.00"},
    ], "suppliers": [
        {"id": "10", "vendor": "VND-101", "invoice": "INV-1", "date": "2026-10-01", "amount": "100.00"},
        {"id": "11", "vendor": "VND101", "invoice": "INV/1", "date": "2026-10-01", "amount": "100.00"},
    ]}]}
    row = service_client.post("/score-and-assign", json=body).json()["results"][0]
    assert row["supplierId"] is None
    assert row["zone"] == "REVIEW"
    assert "ambiguous equal-score candidates (2)" in row["reasons"]


def test_service_rejects_duplicate_ids(service_client):
    record = {"id": "same", "vendor": "VND-101", "invoice": "INV-1", "date": "2026-10-01", "amount": "100.00"}
    body = {"blocks": [{"blockId": "dup-id", "books": [record, dict(record)], "suppliers": []}]}
    response = service_client.post("/score-and-assign", json=body)
    assert response.status_code == 422
    assert "IDs must be present and unique" in response.text
