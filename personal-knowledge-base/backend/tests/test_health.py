from fastapi.testclient import TestClient

from app.main import app


def test_health_check() -> None:
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_liveness_does_not_require_dependencies() -> None:
    response = TestClient(app).get("/api/health")
    assert response.status_code == 200


def test_milvus_schema_has_stable_keys() -> None:
    from app.infrastructure.milvus import create_collection_schema

    schema = create_collection_schema(8)
    fields = {field.name: field for field in schema.fields}
    assert {"chunk_id", "document_id", "version_id", "embedding"} <= fields.keys()
    assert fields["embedding"].params["dim"] == 8
