import io
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.dataset_store import dataset_store

client = TestClient(app)

@pytest.fixture(autouse=True)
def clean_store():
    dataset_store.clear()
    yield
    dataset_store.clear()

def test_root_and_health():
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert "gemini_model" in data
    assert "gemini_key_configured" in data
    # Ensure raw API key is NEVER exposed
    assert "GEMINI_API_KEY" not in str(data)

def test_get_tools_endpoint():
    res = client.get("/api/v1/tools")
    assert res.status_code == 200
    data = res.json()
    assert "tools" in data
    assert len(data["tools"]) == 6
    assert "gemini_function_declarations" in data
    assert len(data["gemini_function_declarations"]) == 6

def test_upload_and_profile_flow():
    csv_content = b"region,sales,leads\nNorth,500,20\nSouth,300,15\nEast,700,35\nWest,450,22\n"
    
    # 1. Upload
    upload_res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("quarterly_sales.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert upload_res.status_code == 201
    summary = upload_res.json()
    dataset_id = summary["dataset_id"]
    assert summary["row_count"] == 4
    assert summary["column_count"] == 3
    assert "sales" in summary["columns"]

    # 2. Get Profile
    profile_res = client.post(f"/api/v1/datasets/{dataset_id}/profile")
    assert profile_res.status_code == 200
    profile = profile_res.json()
    assert profile["row_count"] == 4
    assert profile["column_count"] == 3
    assert len(profile["columns"]) == 3
    assert "sales" in profile["numeric_columns"]

    # 3. Execute tool via API
    tool_res = client.post(
        f"/api/v1/datasets/{dataset_id}/tools/execute",
        json={
            "tool_name": "calculate_statistics",
            "parameters": {"columns": ["sales"]},
        },
    )
    assert tool_res.status_code == 200
    tool_data = tool_res.json()
    assert tool_data["success"] is True
    assert tool_data["data"]["numeric_stats"]["sales"]["mean"] == 487.5

def test_upload_empty_csv():
    res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
    )
    assert res.status_code == 400
    assert "empty" in res.json()["detail"].lower()

def test_upload_non_csv():
    res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("data.txt", io.BytesIO(b"hello world"), "text/plain")},
    )
    assert res.status_code == 400
    assert "only .csv" in res.json()["detail"].lower()

def test_upload_excel_file():
    df = pd.DataFrame({
        "item": ["Widget A", "Widget B", "Widget C"],
        "units": [10, 25, 40],
        "revenue": [150.0, 375.0, 600.0]
    })
    buffer = io.BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)

    res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("inventory.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 201
    summary = res.json()
    assert summary["row_count"] == 3
    assert summary["column_count"] == 3
    assert "revenue" in summary["columns"]


def test_list_and_delete_endpoints_disabled():
    csv_content = b"a,b\n1,2\n3,4\n"
    upload_res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("secret.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert upload_res.status_code == 201
    dataset_id = upload_res.json()["dataset_id"]

    # Public listing and deletion are disabled to prevent cross-user exposure
    assert client.get("/api/v1/datasets").status_code in (404, 405)
    assert client.delete(f"/api/v1/datasets/{dataset_id}").status_code in (404, 405)


def test_dataset_store_disk_persistence(tmp_path):
    from app.services.dataset_store import DatasetStore

    store1 = DatasetStore(storage_dir=tmp_path)
    df = pd.DataFrame({"city": ["Kathmandu", "Pokhara"], "orders": [120, 85]})
    summary = store1.add_dataset(df, filename="cities.csv")

    # Simulate process restart with a fresh DatasetStore pointing at the same directory
    store2 = DatasetStore(storage_dir=tmp_path)
    loaded_meta = store2.get_metadata(summary.dataset_id)
    loaded_df = store2.get_dataset(summary.dataset_id)

    assert loaded_meta is not None
    assert loaded_meta["filename"] == "cities.csv"
    assert loaded_meta["row_count"] == 2
    assert loaded_df is not None
    assert loaded_df.equals(df)

    # Path traversal / invalid IDs must safely return None
    assert store2.get_dataset("../evil") is None
    assert store2.get_metadata("../evil") is None

    # Deleting removes persisted files as well
    assert store2.delete_dataset(summary.dataset_id) is True
    assert store2.get_dataset(summary.dataset_id) is None


def test_excel_upload_to_discovery_e2e():
    df = pd.DataFrame({
        "region": ["North"] * 12 + ["South"] * 12,
        "units": list(range(1, 25)),
        "revenue": [u * 100.0 if i < 12 else u * 25.0 for i, u in enumerate(range(1, 25))],
    })
    buffer = io.BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)

    up_res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("sales.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up_res.status_code == 201
    dataset_id = up_res.json()["dataset_id"]

    disc_res = client.post("/api/v1/discovery", json={"dataset_id": dataset_id, "max_findings": 5})
    assert disc_res.status_code == 200
    data = disc_res.json()
    assert data["summary"]["findings_returned"] >= 2
    assert all(f.get("rank_reason") for f in data["findings"])


def test_upload_exceeds_max_size_limit(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 0)
    res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("too_big.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")},
    )
    assert res.status_code == 413
    assert "limit" in res.json()["detail"].lower()


def test_discovery_stream_sse_endpoint():
    csv_content = b"region,units,sales\nNorth,10,100\nNorth,20,200\nNorth,30,300\nSouth,15,60\nSouth,25,100\nSouth,35,140\n"
    up_res = client.post(
        "/api/v1/datasets/upload",
        files={"file": ("stream_test.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert up_res.status_code == 201
    dataset_id = up_res.json()["dataset_id"]

    res = client.post("/api/v1/discovery/stream", json={"dataset_id": dataset_id, "max_findings": 5})
    assert res.status_code == 200
    assert "text/event-stream" in res.headers["content-type"]
    body = res.text
    assert "event: stage" in body
    assert "event: partial" in body
    assert "event: complete" in body
    assert dataset_id in body

    # Second stream request at same depth returns cached: true
    res_cached = client.post("/api/v1/discovery/stream", json={"dataset_id": dataset_id, "max_findings": 5})
    assert res_cached.status_code == 200
    assert '"cached": true' in res_cached.text


def test_finding_feedback_api_endpoint():
    from app.services.feedback_store import feedback_store

    feedback_store.clear()
    try:
        res = client.post(
            "/api/v1/findings/feedback",
            json={
                "finding_id": "corr_001",
                "finding_type": "correlation",
                "columns": ["age", "spend"],
                "vote": "up",
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["up"] == 1
        assert data["down"] == 0
        assert data["bias"] > 0

        list_res = client.get("/api/v1/findings/feedback")
        assert list_res.status_code == 200
        assert data["signature"] in list_res.json()["feedback"]

        clear_res = client.post(
            "/api/v1/findings/feedback",
            json={
                "finding_id": "corr_001",
                "finding_type": "correlation",
                "columns": ["age", "spend"],
                "vote": "clear",
                "previous_vote": "up",
            },
        )
        assert clear_res.status_code == 200
        assert clear_res.json()["up"] == 0
    finally:
        feedback_store.clear()







