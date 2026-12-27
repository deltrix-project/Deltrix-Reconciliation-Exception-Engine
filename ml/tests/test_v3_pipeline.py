"""Comprehensive pytest suite for Deltrix ML v3 pipeline and service."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import joblib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import HistGradientBoostingClassifier

from ml.cause_classifier import (
    ALLOWED_CAUSES,
    CAUSE_FEATURE_NAMES,
    build_cause_features,
    map_scenario_to_cause,
    rule_classify_cause,
)
from ml.check_leakage_v3 import verify_splits
from ml.features import FEATURE_NAMES as V1_FEATURE_NAMES, build_pair_features as build_v1_pair_features
from ml.features_v3 import (
    FEATURE_NAMES_V3,
    build_block_features_v3,
    build_pair_features_v3,
    generate_candidates_v3,
)
from ml.generate_v3 import DIFFICULTY_PROFILES, generate_dataset
from ml.group_detector import detect_group_payments
from ml.scoring_service import create_app
from ml.split_dataset_v3 import build_v3_splits
from ml.train_v3 import prepare_split_features, tune_thresholds_on_slice


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_v3_generator_reproducibility_schema_and_realism(tmp_path):
    d1 = tmp_path / "run1"
    d2 = tmp_path / "run2"
    m1 = generate_dataset(books_count=1200, seed=101, output_dir=d1, difficulty="realistic")
    m2 = generate_dataset(books_count=1200, seed=101, output_dir=d2, difficulty="realistic")

    assert m1["files"] == m2["files"]
    expected_files = {"books.csv", "supplier.csv", "answer_key.csv", "answer_key_extra.csv", "vendors.csv", "manifest.json"}
    assert {p.name for p in d1.iterdir()} == expected_files
    for fname in expected_files:
        assert (d1 / fname).read_bytes() == (d2 / fname).read_bytes()

    books = _read_csv(d1 / "books.csv")
    sups = _read_csv(d1 / "supplier.csv")
    ak = _read_csv(d1 / "answer_key.csv")
    ake = _read_csv(d1 / "answer_key_extra.csv")
    vendors = _read_csv(d1 / "vendors.csv")

    assert len(books) == 1200
    assert len({r["id"] for r in books}) == len(books)
    assert len({r["id"] for r in sups}) == len(sups)
    assert len(vendors) >= 150
    for v in vendors:
        aliases = v["aliases"].split("|") if v["aliases"] else []
        assert 1 <= len(aliases) <= 4

    b_ids = {r["id"] for r in books}
    s_ids = {r["id"] for r in sups}
    for row in ak:
        if row["books_id"]:
            assert row["books_id"] in b_ids
        if row["supplier_id"]:
            assert row["supplier_id"] in s_ids
    assert len(ake) == len(ak)

    # Amounts are exact two-decimal values; dates span 2025-2026 with month-end & weekday effects
    amt_re = re.compile(r"^-?\d+\.\d{2}$")
    gst_re = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
    month_end_cnt = 0
    weekend_cnt = 0
    for r in books:
        assert amt_re.match(r["amount"])
        assert Decimal(r["amount"]).as_tuple().exponent == -2
        d = date.fromisoformat(r["date"])
        assert date(2025, 1, 1) <= d <= date(2026, 12, 31)
        if d.day >= 26:
            month_end_cnt += 1
        if d.weekday() >= 5:
            weekend_cnt += 1
        assert not gst_re.search(r["vendor"])
        assert "@" not in r["vendor"]

    # Month-end days (6/30 ~20% of days) should exceed 25% of rows due to spike
    assert month_end_cnt / len(books) > 0.25
    # Weekend postings should be rare (<10%)
    assert weekend_cnt / len(books) < 0.10

    # Every configured realistic scenario should appear
    observed_scenarios = {r["scenario"] for r in ak}
    for sc in DIFFICULTY_PROFILES["realistic"]:
        assert sc in observed_scenarios
    assert {"supplier_only", "duplicate_supplier", "duplicate_books"} <= observed_scenarios


def test_v3_features_edge_cases_symmetry_and_v1_compatibility():
    b_clean = {"id": "1", "vendor": "Sharma Traders Pvt Ltd", "invoice": "FY26/INV/00153", "date": "2026-03-07", "amount": "1000.00"}
    s_alias = {"id": "2", "vendor": "Sharma Traders Private Limited", "invoice": "00153", "date": "2026-07-03", "amount": "1180.00"}

    pf = build_pair_features_v3(b_clean, s_alias)
    v1 = build_v1_pair_features(b_clean, s_alias)
    for k in V1_FEATURE_NAMES:
        assert pf[k] == v1[k]

    assert pf["vendor_alias_like"] == 1
    assert pf["inv_suffix_match"] == 1
    assert pf["inv_digits_exact"] == 0
    assert pf["date_day_month_swap"] == 1
    assert pf["tax_variant_indicator"] == 1
    assert isinstance(pf["amount_gap_rupees"], Decimal)
    assert pf["amount_gap_rupees"] == Decimal("180.00")

    pf_digits = build_pair_features_v3(
        {"id": "1", "vendor": "Sharma Traders Pvt Ltd", "invoice": "INV/00153", "date": "2026-03-07", "amount": "1000.00"},
        {"id": "2", "vendor": "Sharma Traders Private Limited", "invoice": "00153", "date": "2026-03-07", "amount": "1000.00"},
    )
    assert pf_digits["inv_digits_exact"] == 1

    # Symmetry checks on reversed records
    pf_rev = build_pair_features_v3(s_alias, b_clean)
    for sym_key in ("amount_gap_fraction", "amount_gap_rupees", "date_gap_days", "inv_levenshtein_sim", "inv_damerau_sim", "tax_variant_indicator", "credit_note_sign_match"):
        assert pf[sym_key] == pf_rev[sym_key]

    # Edge cases: empty strings, unicode, negative amounts, equal records
    b_edge = {"id": "3", "vendor": "Rao & Sons — Bengaluru", "invoice": "", "date": "2026-05-01", "amount": "-250.00"}
    s_edge = {"id": "4", "vendor": "Rao and Sons", "invoice": "CN-001", "date": "2026-05-01", "amount": "-250.00"}
    pf_edge = build_pair_features_v3(b_edge, s_edge)
    assert pf_edge["is_negative_amount"] == 1
    assert pf_edge["credit_note_sign_match"] == 1
    assert pf_edge["invoice_similarity"] == Decimal("0")

    pf_eq = build_pair_features_v3(b_clean, dict(b_clean))
    assert pf_eq["invoice_exact"] == 1
    assert pf_eq["inv_damerau_sim"] == 1.0
    assert pf_eq["vendor_exact"] == 1


def test_v3_block_context_features_match_pair_and_never_use_answer_key():
    books = [
        {"id": "1", "vendor": "Anand Logistics LLP", "invoice": "INV-1001", "date": "2026-10-01", "amount": "500.00"},
        {"id": "2", "vendor": "Anand Logistics LLP", "invoice": "INV-1002", "date": "2026-10-05", "amount": "1200.00"},
    ]
    suppliers = [
        {"id": "10", "vendor": "Anand Logistics Limited Liability Partnership", "invoice": "INV-1001", "date": "2026-10-02", "amount": "500.00"},
        {"id": "11", "vendor": "Anand Logistics LLP", "invoice": "INV-1002", "date": "2026-10-05", "amount": "1200.00"},
    ]
    cands = generate_candidates_v3(books, suppliers)
    assert (0, 0) in cands
    assert (1, 1) in cands

    pairs_idx, mat, pair_dicts = build_block_features_v3(books, suppliers, cands)
    assert len(pairs_idx) == len(mat) == len(pair_dicts)
    assert len(mat[0]) == len(FEATURE_NAMES_V3)
    for (bi, si), pd_row in zip(pairs_idx, pair_dicts):
        direct = build_pair_features_v3(books[bi], suppliers[si])
        for k, v in direct.items():
            assert pd_row[k] == v


def test_v3_splits_leakage_checker_catches_violations(tmp_path):
    raw_dir = tmp_path / "raw"
    splits_dir = tmp_path / "splits"
    generate_dataset(books_count=400, seed=77, output_dir=raw_dir, difficulty="realistic")
    build_v3_splits(raw_dir, splits_dir, seed=77)
    rep = verify_splits(splits_dir)
    assert rep["status"] == "PASS"
    assert rep["family_overlap"] == 0
    assert rep["vendor_overlap"] == 0
    assert rep["composite_key_overlap"] == 0

    # Inject a deliberate vendor/family leak from train into val_vendor and verify it fails
    train_books = _read_csv(splits_dir / "train" / "books.csv")
    val_v_path = splits_dir / "val_vendor" / "books.csv"
    val_v_rows = _read_csv(val_v_path)
    leaked_row = dict(train_books[0])
    val_v_rows.append(leaked_row)
    with val_v_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(val_v_rows[0].keys()))
        writer.writeheader()
        writer.writerows(val_v_rows)

    with pytest.raises(AssertionError):
        verify_splits(splits_dir)


def test_group_detector_and_threshold_tuning_fixtures():
    unmatched_books = [
        {"id": "b1", "vendor": "Sharma Traders Pvt Ltd", "invoice": "INV-100", "date": "2026-10-10", "amount": "1500.00"},
        {"id": "b2", "vendor": "Mehta Packaging LLP", "invoice": "INV-201", "date": "2026-10-12", "amount": "400.00"},
        {"id": "b3", "vendor": "Mehta Packaging LLP", "invoice": "INV-202", "date": "2026-10-13", "amount": "600.00"},
    ]
    unmatched_sups = [
        {"id": "s1", "vendor": "Sharma Traders Private Limited", "invoice": "INV-100/P1", "date": "2026-10-11", "amount": "900.00"},
        {"id": "s2", "vendor": "Sharma Traders Private Limited", "invoice": "INV-100/P2", "date": "2026-10-12", "amount": "600.00"},
        {"id": "s3", "vendor": "Mehta Packaging Limited Liability Partnership", "invoice": "CONSOL-201", "date": "2026-10-14", "amount": "1000.00"},
    ]
    groups = detect_group_payments(unmatched_books, unmatched_sups)
    assert "b1" in groups and groups["b1"].group_type == "split_payment"
    assert set(groups["b1"].supplier_ids) == {"s1", "s2"}
    assert "b2" in groups and "b3" in groups
    assert groups["b2"].group_type == "many_to_one"
    assert groups["b2"].supplier_ids == ("s3",)

    # Synthetic threshold tuning fixture
    prep = {
        "books": [
            {"id": "1", "vendor": "V1", "invoice": "I1", "date": "2026-10-01", "amount": "100.00"},
            {"id": "2", "vendor": "V1", "invoice": "I2", "date": "2026-10-01", "amount": "200.00"},
        ],
        "suppliers": [
            {"id": "10", "vendor": "V1", "invoice": "I1", "date": "2026-10-01", "amount": "100.00"},
            {"id": "11", "vendor": "V1", "invoice": "I2", "date": "2026-10-01", "amount": "200.00"},
        ],
        "pairs_idx": [(0, 0), (0, 1), (1, 0), (1, 1)],
        "pair_ids": [("1", "10"), ("1", "11"), ("2", "10"), ("2", "11")],
        "truth": {("1", "10"), ("2", "11")},
        "single_truth": {("1", "10"), ("2", "11")},
    }
    probs = np.array([0.97, 0.05, 0.12, 0.96], dtype=np.float64)
    cost_cfg = {
        "wrong_auto_accept": 50.0,
        "manual_review": 1.0,
        "missed_true_match_reject": 5.0,
        "min_auto_accept_precision": 0.995,
        "sensitivity_scenarios": [],
    }
    best, _ = tune_thresholds_on_slice(prep, probs, cost_cfg)
    assert best["precision"] == 1.0
    assert best["recall_1to1"] == 1.0
    assert best["accept_threshold"] <= 0.96


def test_v3_service_with_fitted_tree_and_cause_classifier(tmp_path):
    # Build a small synthetic v3 tree model fixture and cause classifier fixture
    rng = np.random.default_rng(7)
    X_pos = np.tile(np.array([1.0, 1.0, 0.0, 0.0, 1.0] + [0.5] * (len(FEATURE_NAMES_V3) - 5)), (40, 1)) + rng.normal(0, 0.05, (40, len(FEATURE_NAMES_V3)))
    X_neg = np.tile(np.array([0.1, 0.0, 0.8, 500.0, 40.0] + [0.0] * (len(FEATURE_NAMES_V3) - 5)), (40, 1)) + rng.normal(0, 0.05, (40, len(FEATURE_NAMES_V3)))
    X_fit = np.vstack([X_pos, X_neg])
    y_fit = np.array([1] * 40 + [0] * 40)
    tree_model = HistGradientBoostingClassifier(max_iter=15, max_leaf_nodes=8, random_state=7)
    tree_model.fit(X_fit, y_fit)

    # Fit a small cause classifier over all 9 classes
    X_c = rng.normal(0, 1, (45, len(CAUSE_FEATURE_NAMES)))
    y_c = np.repeat(np.arange(len(ALLOWED_CAUSES)), 5)
    cause_model = HistGradientBoostingClassifier(max_iter=10, max_leaf_nodes=6, random_state=7)
    cause_model.fit(X_c, y_c)

    art_dir = tmp_path / "v3_art"
    art_dir.mkdir()
    joblib.dump(tree_model, art_dir / "scorer.joblib")
    joblib.dump(cause_model, art_dir / "cause.joblib")
    (art_dir / "scorer_meta.json").write_text(
        json.dumps(
            {
                "model_version": "scorer-v3-test",
                "feature_set_version": "v3",
                "training_date": "2026-12-10",
                "algorithm": "scikit-learn hist_gradient_boosting",
                "feature_names": list(FEATURE_NAMES_V3),
                "background_medians": {n: 0.0 for n in FEATURE_NAMES_V3},
                "decision_policy": {"accept_threshold": 0.85, "reject_threshold": 0.25},
            }
        ),
        encoding="utf-8",
    )
    (art_dir / "cause_meta.json").write_text(
        json.dumps({"model_version": "cause-v3-test", "classes": list(ALLOWED_CAUSES)}),
        encoding="utf-8",
    )
    (art_dir / "latest.json").write_text(
        json.dumps(
            {
                "scorer_model": "scorer.joblib",
                "scorer_metadata": "scorer_meta.json",
                "cause_model": "cause.joblib",
                "cause_metadata": "cause_meta.json",
            }
        ),
        encoding="utf-8",
    )

    with TestClient(create_app(artifact_dir=art_dir)) as client:
        info = client.get("/model-info").json()
        assert info["modelVersion"] == "scorer-v3-test"
        assert info["featureSetVersion"] == "v3"
        assert info["thresholds"] == {"zoneAccept": 0.85, "zoneReject": 0.25}

        # Multi-vendor block with alias + split payment + bad extra field check
        score_resp = client.post(
            "/score-and-assign",
            json={
                "blocks": [
                    {
                        "blockId": "MULTI-VEND",
                        "books": [
                            {"id": "b1", "vendor": "Sharma Traders Pvt Ltd", "invoice": "INV-1001", "date": "2026-10-10", "amount": "1000.00"},
                            {"id": "b2", "vendor": "Anand Logistics LLP", "invoice": "INV-2001", "date": "2026-10-12", "amount": "1500.00"},
                        ],
                        "suppliers": [
                            {"id": "s1", "vendor": "Sharma Traders Private Limited", "invoice": "INV-1001", "date": "2026-10-10", "amount": "1000.00"},
                            {"id": "s2", "vendor": "Anand Logistics LLP", "invoice": "INV-2001/P1", "date": "2026-10-13", "amount": "900.00"},
                            {"id": "s3", "vendor": "Anand Logistics LLP", "invoice": "INV-2001/P2", "date": "2026-10-14", "amount": "600.00"},
                        ],
                    }
                ]
            },
        )
        assert score_resp.status_code == 200
        payload = score_resp.json()
        assert payload["modelVersion"] == "scorer-v3-test"
        res_by_id = {r["booksId"]: r for r in payload["results"]}
        assert "contributions" in res_by_id["b1"]
        assert all({"feature", "value", "contribution"} <= set(c) for c in res_by_id["b1"]["contributions"])
        # Contributions sorted descending by abs value
        abs_c = [abs(c["contribution"]) for c in res_by_id["b1"]["contributions"]]
        assert abs_c == sorted(abs_c, reverse=True)
        # Split payment b2 must be routed to REVIEW (never ACCEPT)
        assert res_by_id["b2"]["zone"] == "REVIEW"
        assert res_by_id["b2"]["supplierId"] is None
        assert "split payment" in res_by_id["b2"]["reasons"]

        # extra=forbid validation -> 422
        bad_resp = client.post("/score-and-assign", json={"blocks": [], "unexpected": 1})
        assert bad_resp.status_code == 422

        # Size guard -> 413 when block exceeds limit
        oversized_books = [
            {"id": str(i), "vendor": "V1", "invoice": f"INV-{i}", "date": "2026-10-01", "amount": "10.00"}
            for i in range(5001)
        ]
        r413 = client.post("/score-and-assign", json={"blocks": [{"blockId": "BIG", "books": oversized_books, "suppliers": []}]})
        assert r413.status_code == 413

        # /classify-causes endpoint
        c_resp = client.post(
            "/classify-causes",
            json={
                "items": [
                    {
                        "recordId": "b2",
                        "side": "BOOKS",
                        "record": {"id": "b2", "vendor": "Anand Logistics LLP", "invoice": "INV-2001", "date": "2026-10-12", "amount": "1500.00"},
                        "bestCandidate": {"id": "s2", "vendor": "Anand Logistics LLP", "invoice": "INV-2001/P1", "date": "2026-10-13", "amount": "900.00"},
                        "score": 0.42,
                        "zone": "REVIEW",
                    }
                ]
            },
        )
        assert c_resp.status_code == 200
        c_data = c_resp.json()
        assert c_data["modelVersion"] == "cause-v3-test"
        assert c_data["results"][0]["cause"] in ALLOWED_CAUSES
        assert 0.0 <= c_data["results"][0]["probability"] <= 1.0

        # Unknown extra field on /classify-causes -> 422
        c_bad = client.post("/classify-causes", json={"items": [], "extraField": True})
        assert c_bad.status_code == 422

    # Missing model directory -> 503 on both /score-and-assign and /classify-causes
    missing_dir = tmp_path / "does_not_exist"
    with TestClient(create_app(artifact_dir=missing_dir, cause_model_path=missing_dir / "c.joblib")) as missing_client:
        r503 = missing_client.post("/score-and-assign", json={"blocks": []})
        assert r503.status_code == 503
        c503 = missing_client.post("/classify-causes", json={"items": []})
        assert c503.status_code == 503


def test_v3_three_selectable_models_empty_blocks_and_zero_candidates():
    from ml.scoring_service import DEFAULT_V3_ARTIFACT_DIR

    if not (DEFAULT_V3_ARTIFACT_DIR / "latest.json").is_file():
        pytest.skip("v3 trained artifacts not present yet")

    with TestClient(create_app()) as client:
        info = client.get("/model-info").json()
        assert info["featureSetVersion"] == "v3"
        assert info["defaultModelId"] in {"hist_gradient_boosting", "random_forest", "logistic_regression"}
        avail = {m["modelId"]: m for m in info["availableModels"]}
        assert {"hist_gradient_boosting", "random_forest", "logistic_regression"} <= set(avail)
        for mid in ("hist_gradient_boosting", "random_forest", "logistic_regression"):
            m = avail[mid]
            assert m["precision"] is not None
            assert m["recall"] is not None
            assert m["f1"] is not None
            assert m["falseAcceptRate"] is not None
            assert m["inferenceSpeedMsPer1k"] is not None

        sample_block = {
            "blockId": "VND-TEST",
            "books": [
                {"id": "1", "vendor": "Sharma Traders Pvt Ltd", "invoice": "INV-1001", "date": "2026-10-10", "amount": "1000.00"},
                {"id": "2", "vendor": "Sharma Traders Pvt Ltd", "invoice": "INV-9999", "date": "2026-10-12", "amount": "250.00"},
            ],
            "suppliers": [
                {"id": "10", "vendor": "Sharma Traders Private Limited", "invoice": "INV-1001", "date": "2026-10-10", "amount": "1000.00"},
            ],
        }
        for mid in ("hist_gradient_boosting", "random_forest", "logistic_regression"):
            resp = client.post("/score-and-assign", json={"modelChoice": mid, "blocks": [sample_block]})
            assert resp.status_code == 200
            data = resp.json()
            assert data["modelId"] == mid
            assert len(data["results"]) == 2
            assert data["results"][0]["zone"] == "ACCEPT"

        # Unknown modelChoice -> 422
        bad_model = client.post("/score-and-assign", json={"modelChoice": "unknown_model_xyz", "blocks": [sample_block]})
        assert bad_model.status_code == 422

        # Empty blocks + empty books + zero supplier candidates edge cases
        empty_resp = client.post("/score-and-assign", json={"blocks": []})
        assert empty_resp.status_code == 200
        assert empty_resp.json()["results"] == []

        zero_cand_resp = client.post(
            "/score-and-assign",
            json={
                "blocks": [
                    {
                        "blockId": "ZERO-CAND",
                        "books": [{"id": "b1", "vendor": "Only Books Co", "invoice": "INV-1", "date": "2026-10-01", "amount": "100.00"}],
                        "suppliers": [],
                    },
                    {"blockId": "EMPTY-BOOKS", "books": [], "suppliers": []},
                ]
            },
        )
        assert zero_cand_resp.status_code == 200
        z_rows = zero_cand_resp.json()["results"]
        assert len(z_rows) == 1
        assert z_rows[0]["zone"] == "REJECT"
        assert z_rows[0]["supplierId"] is None


def test_v3_fast_inference_under_2s_for_1500_rows():
    import time
    from ml.scoring_service import DEFAULT_V3_ARTIFACT_DIR

    if not (DEFAULT_V3_ARTIFACT_DIR / "latest.json").is_file():
        pytest.skip("v3 trained artifacts not present yet")

    books = []
    suppliers = []
    for i in range(750):
        v = f"Vendor {i // 30:02d} Pvt Ltd"
        inv = f"INV-2026-{i:04d}"
        amt = f"{100 + (i % 50) * 17}.00"
        dt = f"2026-10-{(i % 28) + 1:02d}"
        books.append({"id": f"b-{i}", "vendor": v, "invoice": inv, "date": dt, "amount": amt})
        if i % 10 == 0:
            # 10% noisy/gap records routed to REVIEW/REJECT
            suppliers.append({"id": f"s-{i}", "vendor": v, "invoice": f"X-{inv}", "date": dt, "amount": f"{120 + (i % 50) * 17}.00"})
        else:
            suppliers.append({"id": f"s-{i}", "vendor": v, "invoice": inv, "date": dt, "amount": amt})

    # Partition by vendor cluster as backend LiveMlClient does
    by_blk: dict[str, dict[str, list[dict[str, str]]]] = {}
    for b in books:
        k = b["vendor"][:9]
        by_blk.setdefault(k, {"books": [], "suppliers": []})["books"].append(b)
    for s in suppliers:
        k = s["vendor"][:9]
        by_blk.setdefault(k, {"books": [], "suppliers": []})["suppliers"].append(s)
    blocks = [{"blockId": k, "books": v["books"], "suppliers": v["suppliers"]} for k, v in by_blk.items()]

    with TestClient(create_app()) as client:
        # Warm up first
        _ = client.post("/score-and-assign", json={"blocks": [blocks[0]]})
        t0 = time.perf_counter()
        resp = client.post("/score-and-assign", json={"blocks": blocks})
        elapsed = time.perf_counter() - t0
        assert resp.status_code == 200
        res = resp.json()["results"]
        assert len(res) == 750
        assert elapsed < 2.0, f"1,500-row scoring took {elapsed:.3f}s (>= 2.0s limit)"


def test_gemini_copilot_mock_and_deterministic_fallback(monkeypatch):
    import urllib.error
    from ml import gemini_copilot

    payload = {
        "pairId": 77,
        "booksRecord": {"vendor": "VND-101", "invoice": "INV-100", "date": "2026-10-10", "amount": "500.00"},
        "supplierRecord": {"vendor": "VND-101", "invoice": "INV-101", "date": "2026-10-10", "amount": "500.00"},
        "score": 0.72,
        "zone": "REVIEW",
    }

    with TestClient(create_app()) as client:
        # Blank API key -> deterministic synthesis fallback
        monkeypatch.setenv("GEMINI_API_KEY", "")
        fb = client.post("/ai-assist/analyze", json=payload)
        assert fb.status_code == 200
        assert fb.json()["mode"] == "APPLIED_AI_COPILOT"

        # Configured API key -> calls Gemini v1beta endpoint with strict prompt & header
        captured = {}

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return json.dumps({
                    "candidates": [{
                        "content": {
                            "parts": [{
                                "text": json.dumps({
                                    "diagnosis": "1-char invoice digit difference with identical vendor and amount.",
                                    "recommended_action": "CONFIRM_TYPO",
                                    "suggested_note": "Confirmed INV-100 vs INV-101 typo against supplier portal.",
                                    "vendor_email_draft": "Dear Supplier, please confirm invoice INV-100 / INV-101.",
                                })
                            }]
                        }
                    }]
                }).encode("utf-8")

        def _fake_urlopen(req, timeout=8):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

        monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-123")
        monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
        monkeypatch.setattr(gemini_copilot.urllib.request, "urlopen", _fake_urlopen)

        live_resp = client.post("/ai-assist/analyze", json=payload)
        assert live_resp.status_code == 200
        live_json = live_resp.json()
        assert live_json["mode"] == "GEMINI_COPILOT (gemini-2.5-flash)"
        assert "1-char invoice digit difference" in live_json["diagnosis"]
        assert captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        assert captured["headers"].get("x-goog-api-key") == "test-fake-key-123"
        sys_txt = captured["body"]["system_instruction"]["parts"][0]["text"]
        assert "NEVER predict" in sys_txt and "off-topic" in sys_txt

        # Network error -> falls back seamlessly without 500
        def _failing_urlopen(req, timeout=8):
            raise urllib.error.URLError("unreachable")

        monkeypatch.setattr(gemini_copilot.urllib.request, "urlopen", _failing_urlopen)
        err_fb = client.post("/ai-assist/analyze", json=payload)
        assert err_fb.status_code == 200
        assert err_fb.json()["mode"] == "APPLIED_AI_COPILOT"
