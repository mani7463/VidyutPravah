"""Reusable embedding service and tokenizer-backed token counting.

Supports:
- Local sentence-transformers models (default: `intfloat/multilingual-e5-small`, 384 dims)
- OpenAI embedding models (`text-embedding-3-small`, 1536 dims)
- Opt-in lightweight `local_tfidf` dev/testing provider

Token counting priority:
1. Active embedding model's tokenizer (`SentenceTransformer.tokenizer` / `AutoTokenizer`)
2. `tiktoken` (`cl100k_base`) when using OpenAI provider and installed
3. Script-aware multilingual fallback (handles Telugu Unicode clusters separately from Latin)
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter
from typing import List, Optional, Sequence, Tuple

import numpy as np

from app.config import RAGSettings, get_settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_\u0C00-\u0C7F]+(?:-[A-Za-z0-9]+)*")
_TELUGU_RUN_RE = re.compile(r"[\u0C00-\u0C7F]+")
_NON_TELUGU_TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[^\s\w\u0C00-\u0C7F]")


def _extract_hashed_features(text: str, dim: int) -> np.ndarray:
    """Build an L2-normalized feature-hashed word + char n-gram vector (dev/test mode)."""
    vec = np.zeros(dim, dtype=np.float32)
    lowered = text.lower().strip()
    if not lowered:
        return vec

    tokens = _TOKEN_RE.findall(lowered)
    features: List[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        if len(tok) >= 4:
            for n in (3, 4):
                for idx in range(len(tok) - n + 1):
                    features.append((f"c{n}:{tok[idx:idx+n]}", 0.6))

    counts = Counter(feat for feat, _ in features)
    weights = {feat: w for feat, w in features}
    for feat, count in counts.items():
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest[:4], "little")
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        tf = 1.0 + math.log(count)
        vec[h % dim] += sign * tf * weights[feat]

    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec /= norm
    return vec


def _script_aware_token_estimate(text: str) -> int:
    """Script-aware multilingual token estimate used only when no tokenizer is installed.

    More accurate than `len(text) // 4` because Indic scripts (Telugu) typically
    split into ~1 subword token per 1.5-2 codepoints under SentencePiece/BPE tokenizers.
    """
    if not text or not text.strip():
        return 0

    total = 0
    # Count Telugu Unicode runs conservatively (~2 codepoints per subword token)
    for match in _TELUGU_RUN_RE.finditer(text):
        total += max(1, math.ceil(len(match.group(0)) / 2))

    # Strip Telugu runs, count Latin/numeric words (splitting long words >8 chars) and punctuation
    without_te = _TELUGU_RUN_RE.sub(" ", text)
    for tok in _NON_TELUGU_TOKEN_RE.findall(without_te):
        if len(tok) > 8 and tok.isalpha():
            total += math.ceil(len(tok) / 6)
        else:
            total += 1

    return max(1, total)


class EmbeddingService:
    """Lazy-loading, cached multilingual embedding generator and tokenizer provider."""

    def __init__(self, settings: Optional[RAGSettings] = None) -> None:
        self.settings = settings or get_settings()
        self.provider = self.settings.embedding_provider
        self.model_name = self.settings.embedding_model
        self.expected_dimension = self.settings.embedding_dimension
        self._st_model = None
        self._tokenizer = None
        self._tokenizer_method: Optional[str] = None
        self._openai_client = None

    @property
    def _is_e5_model(self) -> bool:
        return self.provider != "local_tfidf" and "e5" in self.model_name.lower()

    def _format_texts(self, texts: Sequence[str], input_type: str) -> List[str]:
        if self._is_e5_model:
            prefix = "query: " if input_type == "query" else "passage: "
            return [f"{prefix}{t.strip()}" for t in texts]
        return [t.strip() for t in texts]

    def _load_st_model(self):
        if self._st_model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading embedding model: %s", self.model_name)
            self._st_model = SentenceTransformer(self.model_name)
            if hasattr(self._st_model, "tokenizer"):
                self._tokenizer = self._st_model.tokenizer
                self._tokenizer_method = "model_tokenizer"
        return self._st_model

    def _ensure_tokenizer(self) -> Tuple[Optional[object], str]:
        if self._tokenizer_method is not None:
            return self._tokenizer, self._tokenizer_method

        # 1. Reuse SentenceTransformer tokenizer if already loaded
        if self._st_model is not None and hasattr(self._st_model, "tokenizer"):
            self._tokenizer = self._st_model.tokenizer
            self._tokenizer_method = "model_tokenizer"
            return self._tokenizer, self._tokenizer_method

        # 2. Try loading HuggingFace AutoTokenizer matching embedding_model (offline-safe if cached)
        if self.provider == "sentence_transformers":
            try:
                from transformers import AutoTokenizer

                self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
                self._tokenizer_method = "model_tokenizer"
                return self._tokenizer, self._tokenizer_method
            except Exception as exc:
                logger.debug("AutoTokenizer unavailable for %s (%s); using script-aware fallback", self.model_name, exc)

        # 3. Try tiktoken for OpenAI embeddings
        if self.provider == "openai":
            try:
                import tiktoken

                self._tokenizer = tiktoken.get_encoding("cl100k_base")
                self._tokenizer_method = "tiktoken"
                return self._tokenizer, self._tokenizer_method
            except Exception as exc:
                logger.debug("tiktoken unavailable (%s); using script-aware fallback", exc)

        # 4. Multilingual script-aware fallback
        self._tokenizer = None
        self._tokenizer_method = "script_aware_fallback"
        return None, self._tokenizer_method

    def count_tokens_with_method(self, text: str) -> Tuple[int, str]:
        """Count tokens using the active embedding tokenizer (or script-aware fallback)."""
        if not text or not text.strip():
            _, method = self._ensure_tokenizer()
            return 0, method

        tok, method = self._ensure_tokenizer()
        if tok is not None and method == "model_tokenizer":
            try:
                ids = tok.encode(text, add_special_tokens=True, truncation=False)
                return len(ids), method
            except Exception:
                pass
        elif tok is not None and method == "tiktoken":
            try:
                return len(tok.encode(text)), method
            except Exception:
                pass

        return _script_aware_token_estimate(text), "script_aware_fallback"

    def count_tokens(self, text: str) -> int:
        """Return token count using the active embedding tokenizer when available."""
        count, _ = self.count_tokens_with_method(text)
        return count

    def _get_openai_client(self):
        if self._openai_client is None:
            if not self.settings.openai_api_key:
                raise ValueError("OPENAI_API_KEY must be set when EMBEDDING_PROVIDER='openai'")
            from openai import OpenAI

            self._openai_client = OpenAI(api_key=self.settings.openai_api_key)
        return self._openai_client

    @staticmethod
    def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return vectors / norms

    def _validate_dimension(self, vectors: List[List[float]]) -> None:
        if not vectors:
            return
        actual_dim = len(vectors[0])
        if actual_dim != self.expected_dimension:
            raise ValueError(
                f"Embedding dimension mismatch for model '{self.model_name}': "
                f"got {actual_dim}, expected EMBEDDING_DIMENSION={self.expected_dimension}."
            )

    def embed(
        self,
        texts: Sequence[str],
        input_type: str = "document",
        batch_size: int = 32,
    ) -> List[List[float]]:
        if not texts:
            return []
        formatted = self._format_texts(texts, input_type=input_type)

        if self.provider == "sentence_transformers":
            model = self._load_st_model()
            raw = model.encode(
                formatted,
                batch_size=batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            arr = np.asarray(raw, dtype=np.float32)
            if arr.ndim == 1:
                arr = arr.reshape(1, -1)
            vectors = self._l2_normalize(arr).tolist()
        elif self.provider == "openai":
            client = self._get_openai_client()
            vectors = []
            for start in range(0, len(formatted), batch_size):
                batch = formatted[start : start + batch_size]
                kwargs = {"model": self.model_name, "input": batch}
                if self.model_name.startswith("text-embedding-3"):
                    kwargs["dimensions"] = self.expected_dimension
                response = client.embeddings.create(**kwargs)
                vectors.extend([item.embedding for item in response.data])
            vectors = self._l2_normalize(np.asarray(vectors, dtype=np.float32)).tolist()
        elif self.provider == "local_tfidf":
            vectors = np.vstack(
                [_extract_hashed_features(t, self.expected_dimension) for t in formatted]
            ).tolist()
        else:
            raise ValueError(f"Unsupported embedding provider: {self.provider}")

        self._validate_dimension(vectors)
        return vectors


_default_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service() -> EmbeddingService:
    global _default_embedding_service
    if _default_embedding_service is None:
        _default_embedding_service = EmbeddingService()
    return _default_embedding_service


def generate_embeddings(
    texts: Sequence[str],
    input_type: str = "document",
    embedding_service: Optional[EmbeddingService] = None,
) -> List[List[float]]:
    """Generate normalized multilingual embeddings for documents or queries."""
    return (embedding_service or get_embedding_service()).embed(texts, input_type=input_type)


def count_tokens(text: str, embedding_service: Optional[EmbeddingService] = None) -> int:
    """Count tokens using the active embedding model's tokenizer (with multilingual fallback)."""
    return (embedding_service or get_embedding_service()).count_tokens(text)
