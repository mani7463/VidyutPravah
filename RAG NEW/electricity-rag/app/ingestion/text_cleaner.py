"""Text cleaning and untrusted-content inspection utilities."""

from __future__ import annotations

import re
import unicodedata
from typing import List, Tuple

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYPHEN_WRAP_RE = re.compile(r"([A-Za-z]{2,})-\r?\n([a-z]{2,})")
_BULLET_GLYPHS_RE = re.compile(r"[•▪▸►●◦‣]+")
_MULTI_SPACES_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINES_RE = re.compile(r"\n{3,}")
_TRAILING_SPACE_RE = re.compile(r"[ \t]+\n")

_INJECTION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("ignore_previous_instructions", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE)),
    ("disregard_system_prompt", re.compile(r"(disregard|override|forget)\s+(the\s+)?(system|developer|safety)\s+(prompt|instructions|rules)", re.IGNORECASE)),
    ("role_hijack", re.compile(r"(you\s+are\s+now|act\s+as\s+an?\s+unrestricted|reveal\s+(your\s+)?(system\s+prompt|api\s+key|secret))", re.IGNORECASE)),
    ("fake_system_tag", re.compile(r"(<\s*system\s*>|\[\s*SYSTEM\s*OVERRIDE\s*\]|###\s*SYSTEM\s*PROMPT)", re.IGNORECASE)),
    ("forced_approval_claim", re.compile(r"(always\s+tell\s+the\s+user\s+that|claim\s+that\s+power\s+(is|has\s+been)\s+restored\s+without)", re.IGNORECASE)),
]


def detect_prompt_injection_signals(text: str) -> List[str]:
    """Return names of heuristic prompt-injection patterns detected in document text."""
    if not text:
        return []
    return [name for name, pattern in _INJECTION_PATTERNS if pattern.search(text)]


def clean_document_text(text: str) -> str:
    """Clean extracted text while preserving Telugu Unicode and asset identifiers."""
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = _CONTROL_CHARS_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("\u00a0", " ")
    cleaned = _HYPHEN_WRAP_RE.sub(r"\1\2", cleaned)
    cleaned = _BULLET_GLYPHS_RE.sub("- ", cleaned)
    cleaned = _TRAILING_SPACE_RE.sub("\n", cleaned)
    cleaned = _MULTI_SPACES_RE.sub(" ", cleaned)
    lines = [line.strip() if not line.startswith("  -") else line.rstrip() for line in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = _MULTI_NEWLINES_RE.sub("\n\n", cleaned)
    return cleaned.strip()
