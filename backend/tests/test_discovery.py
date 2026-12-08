import io
import json
from unittest.mock import MagicMock
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.dataset_store import dataset_store
from app.services.discovery_engine import DiscoveryEngine, discovery_engine
from app.services.providers.base import BaseLLMProvider

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_store():
    dataset_store.clear()
    yield
    dataset_store.clear()


@pytest.fixture(autouse=True)
def mock_default_llm(monkeypatch):
    """Ensures unit tests run 100% offline and do not depend on external live LLM APIs."""
    from app.services.ai_agent import ai_agent
    mock_provider = MagicMock(spec=BaseLLMProvider)
    mock_provider.provider_name = "mock_provider"
    mock_provider.generate_text.return_value = ""
    monkeypatch.setattr(ai_agent, "provider", mock_provider)
    monkeypatch.setattr(discovery_engine.agent_service, "provider", mock_provider)



@pytest.fixture
def discovery_df():
    """Generates a rich, deterministic dataset containing:

    - Strong correlation (age <-> purchase_amount)
    - Meaningful group differences (region = East has much higher purchase)
    - Cyclical time patterns (timestamps across hours)
    - Interactions
    - Data quality issues (constant column, identical column, extreme outlier, missing values)
    """
    np.random.seed(42)
    n = 60

    ages = np.linspace(20, 60, n)
    # Strong correlation with age (r ~ 0.98)
    purchases = ages * 5.0 + np.random.normal(0, 3, n)

    # Regions: East has higher spending_score (+82.9% like user example)
    regions = ["East"] * 20 + ["West"] * 20 + ["North"] * 20
    spending_score = [250.0 if r == "East" else 80.0 for r in regions]


    # Service type and time_of_day for interactions
    service_types = ["Standard", "Express"] * 30
    time_of_day = ["Morning"] * 15 + ["Evening"] * 15 + ["Morning"] * 15 + ["Evening"] * 15
    wait_time = []
    for s, t in zip(service_types, time_of_day):
        if s == "Express" and t == "Evening":
            wait_time.append(60.0)  # non-additive interaction
        elif s == "Express":
            wait_time.append(10.0)
        elif t == "Evening":
            wait_time.append(25.0)
        else:
            wait_time.append(15.0)

    # Datetime across hours (e.g. 9 AM, 12 PM, 6 PM)
    hours = [9, 12, 18] * 20
    dates = [f"2026-03-{10 + (i % 5):02d} {hours[i]:02d}:00:00" for i in range(n)]

    # Data quality items
    constant_col = ["FIXED_VALUE"] * n
    duplicate_col = list(ages)
    missing_col = [np.nan if i < 25 else float(i) for i in range(n)]  # 41.6% missing
    outlier_col = list(purchases)
    outlier_col[0] = 50000.0  # Massive extreme outlier


    # Add a tiny group category to test filtering
    dept = ["Engineering"] * 28 + ["Sales"] * 29 + ["TinyGrp"] * 3

    return pd.DataFrame({
        "customer_age": ages,
        "purchase_amount": purchases,
        "region": regions,
        "spending_score": spending_score,
        "service_type": service_types,
        "time_of_day": time_of_day,
        "waiting_time": wait_time,
        "timestamp": dates,
        "const_feat": constant_col,
        "age_copy": duplicate_col,
        "incomplete_data": missing_col,
        "metric_with_outlier": outlier_col,
        "department": dept,
    })


# 1. Test Correlation Discovery
def test_correlation_discovery(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=10)

    corr_findings = [f for f in response.findings if f.type == "correlation"]
    assert len(corr_findings) >= 1
    # Check that age <-> purchase_amount correlation is discovered
    age_purch_corr = next((f for f in corr_findings if "customer_age" in f.columns and "purchase_amount" in f.columns), None)
    assert age_purch_corr is not None
    assert age_purch_corr.metric["correlation"] > 0.7
    assert age_purch_corr.metric["direction"] == "Positive"
    assert age_purch_corr.metric["strength"] == "Strong"
    assert "sample_size" in age_purch_corr.metric
    assert "p_value" in age_purch_corr.metric
    assert "causes" not in age_purch_corr.explanation.lower()
    assert age_purch_corr.caution is not None



# 2. Test Group Difference Discovery
def test_group_difference_discovery(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=15)

    grp_findings = [f for f in response.findings if f.type == "group_difference"]
    print("ACTUAL GRP FINDINGS:", [f.metric for f in grp_findings])
    assert len(grp_findings) >= 1
    # Check East group difference
    east_finding = next((f for f in grp_findings if f.metric.get("group") == "East"), None)

    assert east_finding is not None


    assert east_finding.metric["percentage_difference"] > 20.0
    assert east_finding.metric["group_size"] == 20



# 3. Test Time Pattern Discovery
def test_time_pattern_discovery(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=15)

    time_findings = [f for f in response.findings if f.type == "time_pattern"]
    assert len(time_findings) >= 1
    t = time_findings[0]
    assert "temporal_unit" in t.metric
    assert "peak_segment" in t.metric
    assert "spread_percentage" in t.metric


# 4. Test Outlier & Data Quality Discovery
def test_data_quality_discovery(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=15)

    dq_findings = [f for f in response.findings if f.type == "data_quality"]
    assert len(dq_findings) >= 2



    # Check high missingness found
    null_dq = next((f for f in dq_findings if "incomplete_data" in f.columns), None)
    assert null_dq is not None
    assert null_dq.metric["missing_percentage"] > 25.0


    # Check constant column found
    const_dq = next((f for f in dq_findings if "const_feat" in f.columns), None)
    assert const_dq is not None
    assert const_dq.metric["unique_count"] == 1

    # Check duplicate columns found
    dup_dq = next((f for f in dq_findings if "age_copy" in f.columns and "customer_age" in f.columns), None)
    assert dup_dq is not None
    assert dup_dq.metric["is_exact_duplicate"] is True


# 5. Test Duplicate Correlation Removal (No A<->B and B<->A duplicate pairs)
def test_duplicate_correlation_removal(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=20)

    corr_findings = [f for f in response.findings if f.type == "correlation"]
    seen_pairs = set()
    for f in corr_findings:
        pair = frozenset(f.columns)
        assert pair not in seen_pairs, f"Duplicate correlation pair found: {f.columns}"
        seen_pairs.add(pair)


# 6. Test Missing Value Handling
def test_missing_value_handling():
    # DataFrame with sporadic NaNs in both numeric and categorical columns
    df = pd.DataFrame({
        "x": [1.0, 2.0, np.nan, 4.0, 5.0, 6.0, 7.0, 8.0, np.nan, 10.0],
        "y": [2.1, np.nan, 6.2, 8.1, 10.3, 12.0, np.nan, 16.2, 18.0, 20.1],
        "cat": ["A", "A", "B", "B", np.nan, "A", "B", "A", "B", "A"],
    })
    summary = dataset_store.add_dataset(df, filename="nans.csv")
    engine = DiscoveryEngine()
    # Must not raise or return NaN metrics
    response = engine.discover(summary.dataset_id, max_findings=5)
    assert response.summary.findings_returned >= 1
    for f in response.findings:
        for k, v in f.metric.items():
            if isinstance(v, float):
                assert not np.isnan(v), f"Metric {k} was NaN in finding {f.id}"


# 7. Test Tiny Group Filtering
def test_tiny_group_filtering(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=20)

    # "TinyGrp" only has 3 rows in a 60 row dataset (< 2% + small) or should be filtered if too small
    grp_findings = [f for f in response.findings if f.type == "group_difference"]
    for f in grp_findings:
        # Group size must be >= 3 and not an isolated single row
        assert f.metric.get("group_size", 0) >= 3


# 8. Test LLM Candidate-ID Validation (Reject hallucinated IDs)
def test_llm_candidate_id_validation(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")

    # Mock provider returning hallucinated candidate_id
    mock_provider = MagicMock(spec=BaseLLMProvider)
    mock_provider.provider_name = "mock_gemma"
    hallucinated_response = json.dumps({
        "selected_findings": [
            {
                "candidate_id": "INVENTED_ID_999",  # Does NOT exist
                "title": "Hallucinated Finding",
                "importance": "high",
                "explanation": "This ID was completely invented.",
            }
        ]
    })
    mock_provider.generate_text.return_value = hallucinated_response

    mock_agent = MagicMock()
    mock_agent.provider = mock_provider

    engine = DiscoveryEngine(agent_service=mock_agent)
    response = engine.discover(summary.dataset_id, max_findings=5)

    # Validated response should NOT contain the invented candidate ID
    finding_ids = [f.id for f in response.findings]
    assert "INVENTED_ID_999" not in finding_ids
    # Should cleanly fall back to deterministic findings
    assert len(response.findings) >= 1
    assert all(not f.id.startswith("INVENTED") for f in response.findings)


# 9. Test LLM Failure Fallback (Malformed JSON or Exception)
def test_llm_failure_fallback(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")

    # Case A: Provider throws exception
    mock_provider_err = MagicMock(spec=BaseLLMProvider)
    mock_provider_err.provider_name = "mock_err"
    mock_provider_err.generate_text.side_effect = RuntimeError("Rate limit or connection error")

    mock_agent_err = MagicMock()
    mock_agent_err.provider = mock_provider_err

    engine_err = DiscoveryEngine(agent_service=mock_agent_err)
    res_err = engine_err.discover(summary.dataset_id, max_findings=5)
    assert res_err.summary.findings_returned >= 1
    assert len(res_err.findings) >= 1

    # Case B: Provider returns non-JSON garbage
    mock_provider_bad = MagicMock(spec=BaseLLMProvider)
    mock_provider_bad.provider_name = "mock_bad"
    mock_provider_bad.generate_text.return_value = "Sorry, as an AI language model I cannot parse this."

    mock_agent_bad = MagicMock()
    mock_agent_bad.provider = mock_provider_bad

    engine_bad = DiscoveryEngine(agent_service=mock_agent_bad)
    res_bad = engine_bad.discover(summary.dataset_id, max_findings=5)
    assert res_bad.summary.findings_returned >= 1
    assert len(res_bad.findings) >= 1


# 10. Test Empty / Small Dataset Handling
def test_empty_and_small_dataset_handling():
    # Empty DataFrame
    empty_df = pd.DataFrame({"col_a": [], "col_b": []})
    summary_empty = dataset_store.add_dataset(empty_df, filename="empty.csv")
    engine = DiscoveryEngine()
    res_empty = engine.discover(summary_empty.dataset_id)
    assert res_empty.summary.rows == 0
    assert res_empty.summary.findings_returned == 0

    # 1-row DataFrame
    one_row_df = pd.DataFrame({"age": [25], "score": [100.0]})
    summary_one = dataset_store.add_dataset(one_row_df, filename="one.csv")
    res_one = engine.discover(summary_one.dataset_id)
    assert res_one.summary.rows == 1
    # No crashes, returns cleanly with 0 or minimal valid findings
    assert isinstance(res_one.findings, list)


# 11. Test API Endpoints
def test_discovery_api_endpoints(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    dataset_id = summary.dataset_id

    # POST /api/v1/discovery (body payload)
    res1 = client.post("/api/v1/discovery", json={"dataset_id": dataset_id, "max_findings": 4})
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["dataset_id"] == dataset_id
    assert "summary" in data1
    assert data1["summary"]["candidates_examined"] > 0
    assert len(data1["findings"]) <= 4
    assert len(data1["findings"]) > 0

    # POST /api/v1/datasets/{dataset_id}/discovery (path param)
    res2 = client.post(f"/api/v1/datasets/{dataset_id}/discovery?max_findings=3")
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["dataset_id"] == dataset_id
    assert len(data2["findings"]) <= 3

    # 404 for non-existent dataset
    res_404 = client.post("/api/v1/discovery", json={"dataset_id": "non-existent-uuid"})
    assert res_404.status_code == 404


# 12. Test Duplicate Columns Excluded from Downstream Sweeps
def test_duplicate_columns_excluded_from_other_sweeps(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=20)

    # age_copy duplicates customer_age: must appear in data_quality, never in non-dq findings
    non_dq_cols = [col for f in response.findings if f.type != "data_quality" for col in f.columns]
    assert "age_copy" not in non_dq_cols
    assert any(f.type == "data_quality" and "age_copy" in f.columns for f in response.findings)


# 13. Test ID-Like Columns Excluded from Numeric/Time Sweeps
def test_id_like_columns_excluded_from_numeric_and_time_sweeps():
    n = 40
    df = pd.DataFrame({
        "order_id": list(range(1, n + 1)),
        "user_uuid": list(range(1000, 1000 + n)),
        "timestamp": [f"2026-03-{(i % 20) + 1:02d} {9 + (i % 12):02d}:00:00" for i in range(n)],
        "amount": [100.0 if (9 + (i % 12)) >= 18 else 40.0 for i in range(n)],
    })
    summary = dataset_store.add_dataset(df, filename="orders.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=10)

    all_cols = [col for f in response.findings for col in f.columns]
    assert "order_id" not in all_cols
    assert "user_uuid" not in all_cols


# 14. Test LLM Shrink Protection Backfills to Requested Count
def test_llm_shrink_protection_backfills_to_max_findings(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")

    mock_provider = MagicMock(spec=BaseLLMProvider)
    mock_provider.provider_name = "mock_gemini"
    # Return only 1 valid finding (plus 1 hallucinated ID) even though max_findings=6
    engine_probe = DiscoveryEngine()
    dup_copies, dup_pairs = engine_probe._detect_duplicate_columns(discovery_df)
    num, cat, dt = engine_probe._classify_columns(discovery_df, exclude_cols=dup_copies)
    cands = engine_probe._discover_correlations(discovery_df, num)
    first_id = cands[0]["id"]

    mock_provider.generate_text.return_value = json.dumps({
        "selected_findings": [
            {
                "candidate_id": first_id,
                "title": "Custom LLM Title",
                "importance": "high",
                "explanation": "Custom LLM explanation.",
                "caution": "Custom caution.",
            },
            {
                "candidate_id": "FAKE_ID_123",
                "title": "Should be ignored",
            },
        ]
    })

    mock_agent = MagicMock()
    mock_agent.provider = mock_provider

    engine = DiscoveryEngine(agent_service=mock_agent)
    response = engine.discover(summary.dataset_id, max_findings=6)

    assert len(response.findings) == 6
    assert "FAKE_ID_123" not in [f.id for f in response.findings]
    first_finding = next(f for f in response.findings if f.id == first_id)
    assert first_finding.title == "Custom LLM Title"


# 15. Test Cross-Type Score Normalization in Ranking
def test_cross_type_score_normalization():
    engine = DiscoveryEngine()
    candidates = [
        {"id": "dq_1", "type": "data_quality", "columns": ["a"], "discovery_score": 80.0},
        {"id": "dq_2", "type": "data_quality", "columns": ["b"], "discovery_score": 78.0},
        {"id": "dq_3", "type": "data_quality", "columns": ["c"], "discovery_score": 76.0},
        {"id": "dq_4", "type": "data_quality", "columns": ["d"], "discovery_score": 60.0},
        {"id": "grp_1", "type": "group_difference", "columns": ["cat1", "m1"], "discovery_score": 25.0},
        {"id": "grp_2", "type": "group_difference", "columns": ["cat2", "m2"], "discovery_score": 55.0},
    ]
    ranked = engine._rank_candidates(candidates)
    ranked_ids = [c["id"] for c in ranked]

    # Top 1 per type guaranteed first (dq_1, grp_2), and weak dq_4 (60.0, z=-1.7) should not jump ahead of strong dq_2/dq_3
    assert ranked_ids[0] == "dq_1"
    assert ranked_ids[1] == "grp_2"
    assert ranked_ids.index("dq_2") < ranked_ids.index("dq_4")
    assert ranked_ids.index("dq_3") < ranked_ids.index("dq_4")


# 16. Test Top-5 Diversity Lock-In
def test_top5_diversity_lock_in(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=5)

    assert len(response.findings) == 5
    distinct_types = {f.type for f in response.findings}
    assert len(distinct_types) >= 4


# 17. Test rank_reason Explainability & Backfill Reason
def test_rank_reason_populated_and_backfill_reason(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine_probe = DiscoveryEngine()
    dup_copies, _ = engine_probe._detect_duplicate_columns(discovery_df)
    num, _, _ = engine_probe._classify_columns(discovery_df, exclude_cols=dup_copies)
    first_id = engine_probe._discover_correlations(discovery_df, num)[0]["id"]

    mock_provider = MagicMock(spec=BaseLLMProvider)
    mock_provider.provider_name = "mock_gemini"
    mock_provider.generate_text.return_value = json.dumps({
        "selected_findings": [
            {
                "candidate_id": first_id,
                "title": "Selected by LLM",
                "importance": "high",
                "explanation": "LLM explanation.",
                "caution": "LLM caution.",
            }
        ]
    })
    mock_agent = MagicMock()
    mock_agent.provider = mock_provider

    engine = DiscoveryEngine(agent_service=mock_agent)
    response = engine.discover(summary.dataset_id, max_findings=5)

    assert len(response.findings) == 5
    llm_item = next(f for f in response.findings if f.id == first_id)
    assert llm_item.rank_reason is not None
    backfilled = [f for f in response.findings if f.id != first_id]
    assert all(f.rank_reason and "Deterministic back-fill" in f.rank_reason for f in backfilled)


# 18. Test Benjamini-Hochberg Multiple-Testing Filter on Wide Noisy Tables
def test_benjamini_hochberg_filters_wide_noise():
    rng = np.random.default_rng(123)
    n = 25
    # 12 independent random numeric columns (66 pairs tested) -> marginal raw p ~ 0.03-0.04 should be suppressed by BH
    data = {f"noise_{i}": rng.normal(0, 1, n) for i in range(12)}
    # Plus one true strong relationship
    data["signal_x"] = np.linspace(0, 10, n)
    data["signal_y"] = data["signal_x"] * 2.5 + rng.normal(0, 0.2, n)
    df = pd.DataFrame(data)

    engine = DiscoveryEngine()
    num_cols = list(df.columns)
    corrs = engine._discover_correlations(df, num_cols)

    assert len(corrs) >= 1
    assert any(set(c["columns"]) == {"signal_x", "signal_y"} for c in corrs)
    for c in corrs:
        assert "p_value_adjusted" in c["metric"]
        assert c["metric"]["p_value_adjusted"] < 0.05


# 19. Test Every Finding Type Emits Concrete evidence["description"]
def test_all_findings_have_concrete_evidence_description(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()
    response = engine.discover(summary.dataset_id, max_findings=20)

    assert len(response.findings) >= 5
    for f in response.findings:
        desc = f.evidence.get("description")
        assert isinstance(desc, str) and len(desc.strip()) > 10, f"Missing description on {f.id}"


# 20. Test Candidate Pool Caching Across Depth Re-Runs
def test_candidate_cache_reused_across_depths(discovery_df, monkeypatch):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")
    engine = DiscoveryEngine()

    rank_calls = 0
    orig_rank = engine._rank_candidates

    def counting_rank(cands):
        nonlocal rank_calls
        rank_calls += 1
        return orig_rank(cands)

    monkeypatch.setattr(engine, "_rank_candidates", counting_rank)

    res5 = engine.discover(summary.dataset_id, max_findings=5)
    res10 = engine.discover(summary.dataset_id, max_findings=10)

    assert rank_calls == 1
    assert len(res5.findings) == 5
    assert len(res10.findings) == 10


# 21. Test Moderate Missingness (10-25%), Near-Duplicates, and Mixed Types
def test_extended_data_quality_checks():
    n = 30
    base_price = np.linspace(100.0, 200.0, n)
    df = pd.DataFrame({
        "price": base_price,
        "price_rounded": np.round(base_price, 1),  # near-duplicate (within <2%)
        "scaled_revenue": base_price * 4.5,        # scaled relationship, NOT a near-duplicate
        "mod_missing": [np.nan if i < 5 else float(i) for i in range(n)],  # 16.7% missing
        "dirty_amount": ["N/A" if i in (2, 7, 15) else str(100 + i) for i in range(n)],  # 90% numeric, 3 dirty strings
    })
    summary = dataset_store.add_dataset(df, filename="dq_extended.csv")
    engine = DiscoveryEngine()
    res = engine.discover(summary.dataset_id, max_findings=15)

    dq_findings = [f for f in res.findings if f.type == "data_quality"]
    assert any("mod_missing" in f.columns and f.importance == "low" for f in dq_findings)
    assert any(set(f.columns) == {"price", "price_rounded"} and f.metric.get("is_near_duplicate") for f in dq_findings)
    assert not any(set(f.columns) == {"price", "scaled_revenue"} and f.metric.get("is_near_duplicate") for f in dq_findings)
    assert any("dirty_amount" in f.columns and f.metric.get("non_numeric_count") == 3 for f in dq_findings)


# 22. Test Executive Summary & Response Caching
def test_executive_summary_and_response_cache(discovery_df):
    summary = dataset_store.add_dataset(discovery_df, filename="sales.csv")

    mock_provider = MagicMock(spec=BaseLLMProvider)
    mock_provider.provider_name = "mock_gemini"
    mock_provider.generate_text.return_value = json.dumps({
        "executive_summary": "Customer age correlates strongly with purchases, while incomplete_data shows high missingness.",
        "selected_findings": [],
    })
    mock_agent = MagicMock()
    mock_agent.provider = mock_provider

    engine = DiscoveryEngine(agent_service=mock_agent)
    r1 = engine.discover(summary.dataset_id, max_findings=5)
    r2 = engine.discover(summary.dataset_id, max_findings=5)

    assert r1.executive_summary is not None
    assert "Customer age correlates strongly" in r1.executive_summary
    assert r1.summary.cached is False
    assert r2.summary.cached is True
    assert mock_provider.generate_text.call_count == 1
    assert r2.findings == r1.findings


# 23. Test Feedback Store Persistence & Gentle Ranking Bias
def test_feedback_store_persistence_and_ranking_bias(tmp_path):
    from app.services.feedback_store import FeedbackStore

    fb_path = tmp_path / "feedback.json"
    store1 = FeedbackStore(storage_path=fb_path)
    store1.record_vote("group_difference", ["region", "sales"], "up")
    store1.record_vote("group_difference", ["region", "sales"], "up")
    store1.record_vote("correlation", ["a", "b"], "down")

    # Reload from disk
    store2 = FeedbackStore(storage_path=fb_path)
    assert store2.get_bias("group_difference", ["sales", "region"]) == 5.0
    assert store2.get_bias("correlation", ["a", "b"]) == -2.5

    engine = DiscoveryEngine(feedback=store2)
    candidates = [
        {"id": "top_corr", "type": "correlation", "columns": ["x", "y"], "discovery_score": 70.0},
        {"id": "top_grp", "type": "group_difference", "columns": ["cat", "val"], "discovery_score": 65.0},
        {"id": "corr_down", "type": "correlation", "columns": ["a", "b"], "discovery_score": 52.0},
        {"id": "grp_up", "type": "group_difference", "columns": ["region", "sales"], "discovery_score": 50.0},
    ]
    ranked = engine._rank_candidates(candidates)
    ranked_ids = [c["id"] for c in ranked]
    assert ranked_ids.index("grp_up") < ranked_ids.index("corr_down")


# 24. Test Improved Time Pattern (Seasonality, Trend Direction, Peak/Trough vs Overall Mean)
def test_improved_time_pattern_seasonality_and_deltas():
    rng = np.random.default_rng(11)
    dates = pd.date_range("2026-01-01", periods=140, freq="D")
    weekday_boost = np.array([1.45 if d.day_name() == "Friday" else (0.75 if d.day_name() == "Tuesday" else 1.0) for d in dates])
    sales = 200.0 * weekday_boost + rng.normal(0, 6.0, size=140)
    df = pd.DataFrame({"order_date": dates.strftime("%Y-%m-%d"), "sales": np.round(sales, 2)})

    engine = DiscoveryEngine()
    cands = engine._discover_time_patterns(df, ["order_date"], ["sales"])
    dow_hits = [c for c in cands if c["metric"]["temporal_unit"] == "day_of_week"]
    assert len(dow_hits) == 1
    hit = dow_hits[0]
    assert hit["metric"]["peak_segment"] == "Friday"
    assert hit["metric"]["peak_vs_overall_pct"] > 30.0
    assert hit["metric"]["trough_segment"] == "Tuesday"
    assert hit["metric"]["trough_vs_overall_pct"] < -15.0
    assert hit["metric"]["seasonality_strength"] >= 0.5
    assert hit["evidence"]["seasonality"]["is_seasonal"] is True
    assert hit["evidence"]["trend"]["direction"] in {"increasing", "decreasing", "flat"}
    assert "overall average" in hit["evidence"]["description"]


# 25. Test Improved Category Numeric (Extremes, Group Sizes, Share %, Diff %)
def test_improved_category_numeric_extremes_and_sizes():
    rng = np.random.default_rng(12)
    cats = ["Platter"] * 30 + ["Main"] * 45 + ["Beverage"] * 25
    vals = np.concatenate([
        rng.normal(900.0, 20.0, size=30),
        rng.normal(500.0, 20.0, size=45),
        rng.normal(200.0, 15.0, size=25),
    ])
    df = pd.DataFrame({"category": cats, "price": np.round(vals, 2)})

    engine = DiscoveryEngine()
    cands = engine._discover_category_numeric_relationships(df, ["category"], ["price"])
    assert len(cands) == 1
    c = cands[0]
    assert c["metric"]["highest_category"] == "Platter"
    assert c["metric"]["lowest_category"] == "Beverage"
    assert c["evidence"]["highest_group"]["count"] == 30
    assert c["evidence"]["highest_group"]["share_pct"] == 30.0
    assert c["evidence"]["lowest_group"]["count"] == 25
    assert c["evidence"]["highest_group"]["diff_vs_overall_pct"] > 40.0
    assert c["evidence"]["lowest_group"]["diff_vs_overall_pct"] < -40.0


# 26. Test New Trend & Change-Point Sweep + Line Chart Visualization
def test_trend_change_sweep_and_visualization():
    rng = np.random.default_rng(13)
    dates = pd.date_range("2025-01-01", periods=120, freq="D")
    step = np.where(np.arange(120) >= 75, 180.0, 0.0)
    slope = np.linspace(0.0, 60.0, 120)
    revenue = 300.0 + slope + step + rng.normal(0, 10.0, size=120)
    noise = rng.normal(50.0, 5.0, size=120)
    df = pd.DataFrame({
        "tx_date": dates.strftime("%Y-%m-%d"),
        "revenue": np.round(revenue, 2),
        "flat_noise": np.round(noise, 2),
    })

    engine = DiscoveryEngine()
    cands = engine._discover_trend_changes(df, ["tx_date"], ["revenue", "flat_noise"])
    rev_hits = [c for c in cands if c["columns"] == ["tx_date", "revenue"]]
    noise_hits = [c for c in cands if c["columns"] == ["tx_date", "flat_noise"]]
    assert len(rev_hits) == 1
    assert len(noise_hits) == 0

    hit = rev_hits[0]
    assert hit["type"] == "trend_change"
    assert hit["metric"]["slope_direction"] == "increasing"
    assert hit["metric"]["has_change_point"] is True
    assert hit["evidence"]["change_point"]["shift_pct"] > 20.0

    viz = engine._build_visualization(df, hit)
    assert viz is not None
    assert viz["chart_type"] == "line"
    assert len(viz["data"]) >= 6


# 27. Test New Outlier Drivers Sweep + Bar Chart Visualization
def test_outlier_drivers_sweep_and_visualization():
    rng = np.random.default_rng(14)
    n = 150
    channel = np.array(["Pickup"] * 100 + ["Express"] * 50)
    amount = rng.normal(100.0, 8.0, size=n)
    # Plant 12 extreme >3x IQR outliers overwhelmingly inside Express
    outlier_idx = [100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 5]
    amount[outlier_idx] = 480.0
    noise_cat = rng.choice(["A", "B", "C"], size=n)
    df = pd.DataFrame({
        "order_amount": np.round(amount, 2),
        "channel": channel,
        "noise_group": noise_cat,
    })

    engine = DiscoveryEngine()
    cands = engine._discover_outlier_drivers(df, ["order_amount"], ["channel", "noise_group"])
    assert len(cands) == 1
    hit = cands[0]
    assert hit["type"] == "outlier_drivers"
    assert hit["columns"] == ["order_amount", "channel"]
    assert hit["metric"]["driver_value"] == "Express"
    assert hit["metric"]["outlier_share_pct"] > 80.0
    assert hit["metric"]["effect_ratio"] >= 2.0

    viz = engine._build_visualization(df, hit)
    assert viz is not None
    assert viz["chart_type"] == "bar"
    assert len(viz["data"]) == 2


# 28. Test New Predictive Signal Sweep + Scatter/Bar Visualization & Non-Model Caution
def test_predictive_signal_sweep_and_caution():
    rng = np.random.default_rng(15)
    n = 140
    ad_spend = rng.uniform(10.0, 100.0, size=n)
    revenue = 50.0 + 4.2 * ad_spend + rng.normal(0, 15.0, size=n)
    noise_col = rng.normal(0, 1.0, size=n)
    df = pd.DataFrame({
        "ad_spend": np.round(ad_spend, 2),
        "revenue": np.round(revenue, 2),
        "random_noise": np.round(noise_col, 3),
    })

    engine = DiscoveryEngine()
    cands = engine._discover_predictive_signals(df, ["ad_spend", "revenue", "random_noise"], [])
    assert len(cands) >= 1
    assert all("random_noise" not in c["columns"] for c in cands)
    hit = cands[0]
    assert hit["type"] == "predictive_signal"
    assert hit["metric"]["signal_strength"] >= 0.85
    assert hit["metric"]["is_simple_signal_only"] is True
    assert hit["evidence"]["is_simple_bivariate_signal"] is True
    assert "not a" in hit["caution"].lower()

    viz = engine._build_visualization(df, hit)
    assert viz is not None
    assert viz["chart_type"] == "scatter"








