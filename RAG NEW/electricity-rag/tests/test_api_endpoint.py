"""API lifecycle tests covering health, upload, ingest, list, delete, retrieve, and query."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.ingestion.embedding_service import EmbeddingService
from app.main import app
from app.retrieval.generator import LLMService
from app.service import RAGService, get_rag_service
from tests.test_retrieval_and_generation import _FakeOpenAIClient


def test_all_rag_openapi_routes_registered():
    paths = app.openapi()["paths"]
    route_signatures = {
        (path, tuple(sorted(m.upper() for m in methods.keys())))
        for path, methods in paths.items()
    }
    expected = {
        ("/api/rag/health", ("GET",)),
        ("/api/rag/documents/upload", ("POST",)),
        ("/api/rag/documents/ingest", ("POST",)),
        ("/api/rag/documents", ("GET",)),
        ("/api/rag/documents/{document_id}", ("DELETE",)),
        ("/api/rag/retrieve", ("POST",)),
        ("/api/rag/query", ("POST",)),
    }
    assert route_signatures == expected


def test_full_upload_guard_retrieve_query_delete_lifecycle(tmp_path: Path):
    settings = get_settings().model_copy(
        update={
            "rag_documents_dir": tmp_path,
            "rag_storage_backend": "memory",
            "embedding_provider": "local_tfidf",
            "embedding_dimension": 384,
            "rag_similarity_threshold": 0.12,
        }
    )
    fake_llm = _FakeOpenAIClient(reply="**Documented Facts:** Check transformer T-99 cooling fins.")
    test_service = RAGService(
        settings=settings,
        embedding_service=EmbeddingService(settings=settings),
        llm_service=LLMService(settings=settings, client=fake_llm),
        preload_memory=False,
    )
    app.dependency_overrides[get_rag_service] = lambda: test_service
    try:
        client = TestClient(app)

        assert client.get("/api/rag/health").status_code == 200
        assert client.post(
            "/api/rag/documents/upload",
            files={"file": ("bad.exe", b"x", "application/octet-stream")},
            data={"category": "maintenance"},
        ).status_code == 400

        md_bytes = (
            b"# Summer Overload Checklist\n"
            b"When transformer T-99 experiences repeated overload alerts, "
            b"authorised personnel must inspect cooling fins, oil level, and phase balance.\n"
        )
        # Try uploading to demo tier claiming 'approved' -> guard downgrades to synthetic_demo
        up = client.post(
            "/api/rag/documents/upload",
            files={"file": ("summer_SOP.md", md_bytes, "text/markdown")},
            data={
                "category": "maintenance",
                "tier": "demo",
                "version": "1.1",
                "verification_status": "approved",
                "asset_types": "transformer,feeder",
            },
        )
        assert up.status_code == 200
        body = up.json()
        assert body["status"] == "ingested"
        assert body["document"]["verification_status"] == "synthetic_demo"
        assert any("downgraded" in w.lower() for w in body["warnings"])
        doc_id = body["document"]["document_id"]

        # Duplicate upload skipped
        dup = client.post(
            "/api/rag/documents/upload",
            files={"file": ("summer_SOP.md", md_bytes, "text/markdown")},
            data={"category": "maintenance", "tier": "demo"},
        )
        assert dup.json()["status"] == "skipped_unchanged"

        # List, retrieve, query, delete
        assert client.get("/api/rag/documents").json()["total_documents"] == 1
        ret = client.post(
            "/api/rag/retrieve",
            json={"question": "transformer T-99 overload cooling fins oil level", "agent": "demand_risk_agent"},
        )
        assert ret.json()["evidence_found"] is True and ret.json()["answer"] is None

        qry = client.post(
            "/api/rag/query",
            json={"question": "transformer T-99 overload checks", "agent": "demand_risk_agent", "response_mode": "answer"},
        )
        assert qry.json()["status"] == "success" and qry.json()["answer"] is not None

        assert client.delete(f"/api/rag/documents/{doc_id}?delete_file=true").json()["file_deleted"] is True
        assert client.delete(f"/api/rag/documents/{doc_id}").status_code == 404
        assert client.post("/api/rag/documents/ingest", json={"force": False}).json()["discovered"] == 0
    finally:
        app.dependency_overrides.clear()
