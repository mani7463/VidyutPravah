"""Tests for Romanised Telugu (Telugu written in English) detection and retrieval."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import get_settings
from app.ingestion.document_loader import ingest_documents
from app.ingestion.embedding_service import EmbeddingService
from app.retrieval.retriever import retrieve_relevant_chunks
from app.retrieval.romanised_telugu import (
    detect_query_language,
    expand_romanised_telugu_query,
)
from app.retrieval.vector_search import InMemoryVectorStore

DOCS_DIR = Path(__file__).resolve().parent.parent / "documents"


@pytest.fixture(scope="module")
def seeded_local_rag():
    settings = get_settings().model_copy(
        update={
            "embedding_provider": "local_tfidf",
            "embedding_dimension": 384,
            "rag_similarity_threshold": 0.15,
        }
    )
    embedder = EmbeddingService(settings=settings)
    store = InMemoryVectorStore()
    summary = ingest_documents(
        documents_dir=DOCS_DIR,
        embedding_service=embedder,
        memory_store=store,
        initialize_db=False,
    )
    assert summary.failed == 0 and summary.ingested >= 8
    return store, embedder, settings


def test_language_detection():
    assert detect_query_language("What procedure applies for transformer overload?") == "english"
    assert detect_query_language("తక్కువ వోల్టేజ్ ఫిర్యాదులు పరిశీలన") == "telugu"
    assert detect_query_language("takkuva voltage vaste current poindi ani cheppavacha?") == "romanised_telugu"
    assert detect_query_language("తక్కువ voltage vaste em cheyali?") == "mixed_telugu_english"


def test_pure_english_query_untouched():
    q = "What procedure should be followed for repeated transformer overload alerts?"
    expanded, info = expand_romanised_telugu_query(q)
    assert expanded == q
    assert info["expanded"] is False
    assert info["language"] == "english"


def test_spelling_variants_expand_consistently():
    variants = [
        "thakkuva voltage vasthe current poyindhi",
        "takkuva voltage vaste current poindi",
        "takuva voltage osthe vidyut poindi",
    ]
    for v in variants:
        expanded, info = expand_romanised_telugu_query(v)
        assert info["expanded"] is True
        lower = expanded.lower()
        assert "low" in lower and "voltage" in lower
        assert "outage" in lower or "interruption" in lower


@pytest.mark.parametrize(
    "query,agent,expected_categories",
    [
        (
            "takkuva voltage firyadu vaste power outage ani cheppavacha?",
            "complaint_agent",
            {"fault_outage", "communication", "operating_limits"},
        ),
        (
            "transformer T-04 overload malli malli vaste em cheyali?",
            "demand_risk_agent",
            {"maintenance", "operating_limits", "escalation"},
        ),
        (
            "vidyut punarudharana jarigindha leda adhikarula taniki lekunda cheppavacha?",
            "complaint_agent",
            {"fault_outage", "field_verification", "communication"},
        ),
        (
            "vesavi kalam sayantram feeder F-12 load 108% ayithe escalation niyamalu enti?",
            "coordinator_agent",
            {"escalation", "operating_limits"},
        ),
        (
            "consumer ki takkuva voltage gurinchi em cheppali?",
            "complaint_agent",
            {"communication", "fault_outage"},
        ),
        (
            "current poyindi ani chala mandi firyadu chestunnaru, field check ela cheyali?",
            "complaint_agent",
            {"fault_outage", "field_verification", "escalation"},
        ),
    ],
)
def test_romanised_telugu_queries_retrieve_relevant_docs(
    seeded_local_rag, query, agent, expected_categories
):
    store, embedder, settings = seeded_local_rag
    results = retrieve_relevant_chunks(
        question=query,
        agent=agent,
        top_k=5,
        min_similarity=settings.rag_similarity_threshold,
        embedding_service=embedder,
        memory_store=store,
    )
    assert results, f"Expected matches for Romanised Telugu query: {query}"
    got_cats = {r.category for r in results}
    assert got_cats & expected_categories, (
        f"Query '{query}' retrieved {[(r.document_name, r.category, r.relevance_score) for r in results]}, "
        f"expected overlap with {expected_categories}"
    )


def test_romanised_telugu_off_topic_rejected(seeded_local_rag):
    store, embedder, _ = seeded_local_rag
    results = retrieve_relevant_chunks(
        question="chicken biryani ela cheyali?",
        agent="demand_risk_agent",
        top_k=5,
        min_similarity=0.15,
        embedding_service=embedder,
        memory_store=store,
    )
    assert results == [], f"Unexpected matches for off-topic Tenglish query: {[(r.document_name, r.similarity_score) for r in results]}"
