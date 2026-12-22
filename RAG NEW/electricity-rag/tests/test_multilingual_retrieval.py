"""Live multilingual retrieval tests using intfloat/multilingual-e5-small."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ingestion.document_loader import ingest_documents
from app.ingestion.embedding_service import EmbeddingService
from app.retrieval.retriever import retrieve_relevant_chunks
from app.retrieval.vector_search import InMemoryVectorStore

DOCS_DIR = Path(__file__).resolve().parent.parent / "documents"


@pytest.fixture(scope="module")
def multilingual_rag_env():
    pytest.importorskip("sentence_transformers")
    embedder = EmbeddingService()
    store = InMemoryVectorStore()
    summary = ingest_documents(documents_dir=DOCS_DIR, embedding_service=embedder, memory_store=store, initialize_db=False)
    assert summary.failed == 0 and summary.ingested >= 6
    return store, embedder


def test_english_critical_scenario_retrieval(multilingual_rag_env):
    store, embedder = multilingual_rag_env
    results = retrieve_relevant_chunks(
        question=(
            "Summer evening forecast predicts feeder F-12 may reach 108% load. "
            "Transformer T-04 has repeated high-load alerts and multiple consumers report low voltage."
        ),
        agent="coordinator_agent",
        top_k=8,
        min_similarity=0.70,
        embedding_service=embedder,
        memory_store=store,
    )
    assert results and ({"operating_limits", "maintenance", "escalation"} & {r.category for r in results})


def test_telugu_script_retrieval(multilingual_rag_env):
    store, embedder = multilingual_rag_env
    results = retrieve_relevant_chunks(
        question="తక్కువ వోల్టేజ్ ఫిర్యాదులు వచ్చినప్పుడు వెంటనే పవర్ అవుటేజ్ అని నిర్ధారించవచ్చా?",
        agent="complaint_agent",
        top_k=5,
        min_similarity=0.70,
        embedding_service=embedder,
        memory_store=store,
    )
    assert results and any(r.category in {"fault_outage", "communication"} for r in results)


def test_romanised_telugu_retrieval(multilingual_rag_env):
    store, embedder = multilingual_rag_env
    results = retrieve_relevant_chunks(
        question="low voltage complaint vaste power outage ani cheppavacha leka field verification cheyala?",
        agent="complaint_agent",
        top_k=5,
        min_similarity=0.68,
        embedding_service=embedder,
        memory_store=store,
    )
    assert results and any(r.category in {"fault_outage", "field_verification", "communication"} for r in results)
