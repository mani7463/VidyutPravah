"""Retrieval pipeline with deterministic reranking and conflict/approval warnings."""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from sqlalchemy import Engine

from app.config import AGENT_CATEGORY_PROFILES, get_settings
from app.guards.document_approval import get_approval_warnings
from app.ingestion.embedding_service import EmbeddingService, generate_embeddings
from app.retrieval.romanised_telugu import expand_romanised_telugu_query
from app.retrieval.vector_search import InMemoryVectorStore, similarity_search
from app.schemas import SearchResult

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_\u0C00-\u0C7F]+(?:-[A-Za-z0-9]+)*")
_STOPWORDS: Set[str] = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "what", "when", "where", "which", "who", "how", "why",
    "should", "could", "would", "can", "may", "will", "into", "about", "after",
    "before", "during", "under", "over", "between", "been", "being", "than",
    "then", "also", "only", "does", "did", "not", "all", "any", "each", "must",
    "give", "me", "tell", "please", "make", "want", "need", "show", "find",
    "get", "know", "your", "our", "their", "my",
}
_NUMERIC_LIMIT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(%|(?:percent|kv|v|a|amp|amps|kva|mva|min|minutes?|hrs?|hours?|days?)\b)",
    re.IGNORECASE,
)
_CONFLICT_NEGATIVE_RE = re.compile(r"\b(do not|must not|never|prohibited|cannot|without)\b", re.IGNORECASE)

# Exclude internal developer/integration docs from end-user knowledge retrieval
_INTERNAL_DOC_NAME_RE = re.compile(
    r"(integration[-_ ]?guide|architecture[-_ ]?and[-_ ]?workflow|readme|openapi|agents[-_ ]?share|code[-_ ]?spec)",
    re.IGNORECASE,
)
_INTERNAL_CONTENT_RE = re.compile(
    r"(\b\w+\.py\b|/api/v1/|pydantic|uvicorn|fastapi|sqlalchemy|sqlite|\.joblib|pytest)",
    re.IGNORECASE,
)


def is_internal_only_result(item: SearchResult) -> bool:
    """Block internal developer/integration documentation from leaking into operational RAG answers."""
    if _INTERNAL_DOC_NAME_RE.search(item.document_name or ""):
        return True
    if len(_INTERNAL_CONTENT_RE.findall(item.content or "")) >= 2:
        return True
    return False


def _tokenize_keywords(text: str) -> Set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(text) if len(t) >= 2 and t.lower() not in _STOPWORDS}


def rerank_results(
    question: str,
    candidates: Sequence[SearchResult],
    agent: str,
    asset_type: Optional[str] = None,
    top_k: int = 5,
) -> List[SearchResult]:
    if not candidates:
        return []
    query_tokens = _tokenize_keywords(question)
    profile_categories = set(AGENT_CATEGORY_PROFILES.get(agent, []))
    req_asset = asset_type.strip().lower() if asset_type else None

    reranked: List[SearchResult] = []
    for item in candidates:
        doc_tokens = _tokenize_keywords(f"{item.document_name} {item.section} {item.content}")
        overlap_ratio = (len(query_tokens & doc_tokens) / len(query_tokens)) if query_tokens else 0.0
        lexical_boost = 0.08 * overlap_ratio
        category_boost = 0.02 if item.category in profile_categories else 0.0
        asset_boost = 0.03 if req_asset and req_asset in {a.lower() for a in item.asset_types} else 0.0
        status_lower = item.verification_status.lower()
        status_penalty = 0.12 if status_lower in {"outdated", "deprecated", "superseded"} else (0.04 if status_lower == "unverified" else 0.0)
        item.relevance_score = round(max(0.0, min(1.0, item.similarity_score + lexical_boost + category_boost + asset_boost - status_penalty)), 4)
        reranked.append(item)

    reranked.sort(key=lambda r: (r.relevance_score, r.similarity_score), reverse=True)
    return reranked[:top_k]


def detect_potential_conflicts(results: Sequence[SearchResult]) -> List[str]:
    warnings: List[str] = []
    seen_pairs: Set[Tuple[str, str, str]] = set()
    for i in range(len(results)):
        for j in range(i + 1, len(results)):
            a, b = results[i], results[j]
            if a.document_id == b.document_id or a.category != b.category:
                continue
            limits_a: Dict[str, Set[str]] = {}
            for val, unit in _NUMERIC_LIMIT_RE.findall(a.content):
                limits_a.setdefault(unit.lower(), set()).add(val)
            limits_b: Dict[str, Set[str]] = {}
            for val, unit in _NUMERIC_LIMIT_RE.findall(b.content):
                limits_b.setdefault(unit.lower(), set()).add(val)

            for unit in sorted(set(limits_a) & set(limits_b)):
                if limits_a[unit] != limits_b[unit] and len(limits_a[unit] | limits_b[unit]) >= 2:
                    overlap = _tokenize_keywords(f"{a.section} {a.content}") & _tokenize_keywords(f"{b.section} {b.content}")
                    if len(overlap) >= 4:
                        key = (a.document_name, b.document_name, unit)
                        if key not in seen_pairs:
                            seen_pairs.add(key)
                            warnings.append(
                                f"Potential threshold conflict in '{a.category}' between "
                                f"'{a.document_name}' (v{a.version}, {unit}: {sorted(limits_a[unit])}) and "
                                f"'{b.document_name}' (v{b.version}, {unit}: {sorted(limits_b[unit])})."
                            )

            if bool(_CONFLICT_NEGATIVE_RE.search(a.content)) != bool(_CONFLICT_NEGATIVE_RE.search(b.content)):
                if len(_tokenize_keywords(a.section) & _tokenize_keywords(b.section)) >= 2:
                    key = (a.document_name, b.document_name, "directive")
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        warnings.append(
                            f"Potential directive conflict between '{a.document_name}' "
                            f"(section '{a.section}') and '{b.document_name}' (section '{b.section}')."
                        )
    return warnings


def detect_document_warnings(results: Sequence[SearchResult]) -> List[str]:
    return get_approval_warnings(results) + detect_potential_conflicts(results)


def resolve_target_categories(agent: str, explicit_category: Optional[str] = None) -> List[str]:
    if explicit_category:
        return [explicit_category.strip().lower()]
    return list(AGENT_CATEGORY_PROFILES.get(agent, []))


def retrieve_relevant_chunks(
    question: str,
    agent: str,
    category: Optional[str] = None,
    asset_type: Optional[str] = None,
    rule_type: Optional[str] = None,
    top_k: Optional[int] = None,
    include_outdated: bool = False,
    min_similarity: Optional[float] = None,
    enable_reranker: Optional[bool] = None,
    embedding_service: Optional[EmbeddingService] = None,
    engine: Optional[Engine] = None,
    memory_store: Optional[InMemoryVectorStore] = None,
) -> List[SearchResult]:
    """Embed query, run filtered vector search, and optionally rerank."""
    settings = get_settings()
    k = top_k if top_k is not None else settings.rag_top_k
    threshold = settings.rag_similarity_threshold if min_similarity is None else min_similarity
    use_reranker = settings.rag_enable_reranker if enable_reranker is None else enable_reranker

    if not question or not question.strip():
        return []

    # Expand Romanised Telugu (Telugu written in English) strictly for retrieval & reranking
    search_query, lang_info = expand_romanised_telugu_query(question)
    if lang_info.get("expanded"):
        logger.info(
            "Romanised Telugu query expanded (lang=%s, matched=%s)",
            lang_info["language"],
            lang_info["matched_terms"],
        )

    target_categories = resolve_target_categories(agent=agent, explicit_category=category)
    query_embedding = generate_embeddings([search_query], input_type="query", embedding_service=embedding_service)[0]

    if memory_store is not None:
        candidates = memory_store.search(
            query_embedding=query_embedding,
            top_k=k,
            categories=target_categories or None,
            asset_type=asset_type,
            rule_type=rule_type,
            include_outdated=include_outdated,
            min_similarity=threshold,
        )
    else:
        candidates = similarity_search(
            query_embedding=query_embedding,
            top_k=k,
            categories=target_categories or None,
            asset_type=asset_type,
            rule_type=rule_type,
            include_outdated=include_outdated,
            min_similarity=threshold,
            engine=engine,
        )

    if not candidates:
        return []
    # Filter out internal developer/integration docs at the backend before reranking
    filtered_candidates = [c for c in candidates if not is_internal_only_result(c)]
    if len(filtered_candidates) < len(candidates):
        logger.info(
            "Filtered %d internal-only document chunk(s) from RAG results.",
            len(candidates) - len(filtered_candidates),
        )
    candidates = filtered_candidates
    if not candidates:
        return []
    if use_reranker:
        results = rerank_results(question=search_query, candidates=candidates, agent=agent, asset_type=asset_type, top_k=k)
    else:
        candidates.sort(key=lambda r: r.similarity_score, reverse=True)
        results = candidates[:k]

    # Guard against anisotropic embedding false positives on off-topic queries (e.g. recipes, sports):
    # If the expanded query shares ZERO meaningful tokens with the top retrieved chunk AND
    # it is not raw Telugu script AND raw cosine is below 0.87, treat as insufficient evidence.
    has_telugu_script = bool(re.search(r"[\u0C00-\u0C7F]", question))
    if results and not has_telugu_script:
        q_tokens = _tokenize_keywords(search_query)
        top_doc_tokens = _tokenize_keywords(f"{results[0].document_name} {results[0].section} {results[0].content}")
        if q_tokens and not (q_tokens & top_doc_tokens) and results[0].similarity_score < 0.87:
            logger.info(
                "Rejecting off-topic RAG match (zero token overlap, raw_sim=%.4f): %r",
                results[0].similarity_score,
                question[:80],
            )
            return []
    return results
