"""Section-aware document chunker with strict heading checks, tokenizer limits, overlap clamping, and [R]/[P] rule tagging."""

from __future__ import annotations

import re
from typing import Callable, List, Optional, Tuple

from app.config import get_settings
from app.guards.document_approval import classify_rule_type
from app.ingestion.embedding_service import get_embedding_service
from app.ingestion.text_cleaner import (
    clean_document_text,
    detect_prompt_injection_signals,
)
from app.schemas import DocumentChunkData, ExtractedPage, LoadedDocument

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
# Single-level numbered section heading ONLY (e.g. "1. Purpose", "6. Consumer appeal [R]")
# Explicitly excludes decimal body clauses like "1.1 [P] ...", "5.2 A scheduled outage...", "8.1 Electricity Act..."
_SECTION_NUMBER_HEADING_RE = re.compile(
    r"^(\d+)\.\s+([A-Z\u0C00-\u0C7F][^\n]{2,70}?)(?:\s*\[[RP]\])?\s*$"
)
_CLAUSE_PREFIX_RE = re.compile(r"^\d+\.\d+\b")
_CLAUSE_TAG_PREFIX_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s*\[[RP]\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


def _is_heading(line: str, page_headings: List[str]) -> Optional[str]:
    """Classify genuine section headings while rejecting numbered body clauses."""
    stripped = line.strip()
    if not stripped or len(stripped) > 100:
        return None

    # Markdown heading always wins
    md_match = _MD_HEADING_RE.match(stripped)
    if md_match:
        return md_match.group(2).strip()

    # Never treat decimal clause lines ("1.1 ...", "5.2 ...") or "[P]" body clauses as headings
    if _CLAUSE_PREFIX_RE.match(stripped) or _CLAUSE_TAG_PREFIX_RE.match(stripped):
        return None

    # Structured table row lines ("Key: Value | Key2: Value2") are never headings
    if " | " in stripped and ":" in stripped:
        return None

    # Match heading confirmed by PDF/DOCX layout font/bold metadata
    normalized_page_headings = {h.lstrip("#").strip() for h in page_headings if h.strip()}
    if stripped in normalized_page_headings:
        # Guard against a bolded full sentence accidentally captured
        if not stripped.endswith(".") and len(stripped.split()) <= 12:
            return stripped

    # Fallback: strict single-level numbered section title ("1. Purpose", "7. Records to keep [P]")
    sec_match = _SECTION_NUMBER_HEADING_RE.match(stripped)
    if sec_match:
        title_body = sec_match.group(2).strip()
        if (
            not stripped.endswith(".")
            and not title_body.endswith(".")
            and len(title_body.split()) <= 9
        ):
            return stripped

    # Short ALL-CAPS English heading
    letters = [ch for ch in stripped if ch.isalpha()]
    if (
        len(letters) >= 5
        and stripped.isupper()
        and len(stripped.split()) <= 8
        and not stripped.endswith(".")
    ):
        return stripped.title()

    return None


def _trim_to_limits(
    text: str,
    max_chars: int,
    max_tokens: int,
    token_fn: Callable[[str], int],
) -> str:
    """Strictly clamp text so both character and token limits are obeyed."""
    cleaned = text.strip()
    if len(cleaned) <= max_chars and token_fn(cleaned) <= max_tokens:
        return cleaned

    if len(cleaned) > max_chars:
        cut = cleaned.rfind(" ", 0, max_chars)
        cleaned = (cleaned[:cut] if cut > max_chars // 3 else cleaned[:max_chars]).strip()

    while cleaned and token_fn(cleaned) > max_tokens:
        # Trim ~10% from the end on word boundary until within token budget
        words = cleaned.split()
        if len(words) <= 1:
            cleaned = cleaned[: max(1, len(cleaned) // 2)].strip()
            break
        keep = max(1, int(len(words) * 0.85))
        cleaned = " ".join(words[:keep]).strip()

    return cleaned


def _fits_limits(
    text: str,
    max_chars: int,
    max_tokens: int,
    token_fn: Callable[[str], int],
) -> bool:
    return len(text) <= max_chars and token_fn(text) <= max_tokens


def _build_safe_overlap(
    previous_chunk: str,
    next_piece: str,
    overlap_chars: int,
    max_chars: int,
    max_tokens: int,
    token_fn: Callable[[str], int],
) -> str:
    """Prepend as much word-aligned overlap as strictly fits within max_chars and max_tokens."""
    if overlap_chars <= 0 or not previous_chunk:
        return _trim_to_limits(next_piece, max_chars, max_tokens, token_fn)

    tail = previous_chunk[-overlap_chars:]
    space_idx = tail.find(" ")
    if space_idx != -1 and space_idx < len(tail) - 8:
        tail = tail[space_idx + 1 :]

    while tail:
        candidate = f"{tail}\n{next_piece}".strip()
        if _fits_limits(candidate, max_chars, max_tokens, token_fn):
            return candidate
        # Shrink overlap by one word at a time from the left
        next_space = tail.find(" ")
        if next_space == -1:
            break
        tail = tail[next_space + 1 :].strip()

    return _trim_to_limits(next_piece, max_chars, max_tokens, token_fn)


def _split_long_block(
    text: str,
    chunk_size: int,
    chunk_overlap: int,
    max_tokens: int,
    token_fn: Callable[[str], int],
) -> List[str]:
    """Split an oversized section along paragraph/sentence boundaries with validated overlap."""
    stripped = text.strip()
    if not stripped:
        return []
    if _fits_limits(stripped, chunk_size, max_tokens, token_fn):
        return [stripped]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", stripped) if p.strip()]
    pieces: List[str] = []

    for para in paragraphs:
        if _fits_limits(para, chunk_size, max_tokens, token_fn):
            pieces.append(para)
            continue

        # Prefer splitting multi-row table blocks by newline before sentence splitting
        sub_units = [u.strip() for u in para.splitlines() if u.strip()]
        if len(sub_units) <= 1:
            sub_units = [s.strip() for s in _SENTENCE_SPLIT_RE.split(para) if s.strip()]

        for unit in sub_units:
            if _fits_limits(unit, chunk_size, max_tokens, token_fn):
                pieces.append(unit)
            else:
                # Word-aware hard split respecting both char and token budgets
                remaining = unit
                while remaining:
                    slice_text = _trim_to_limits(remaining, chunk_size, max_tokens, token_fn)
                    if not slice_text:
                        break
                    pieces.append(slice_text)
                    if len(slice_text) >= len(remaining):
                        break
                    remaining = remaining[len(slice_text) :].strip()

    chunks: List[str] = []
    current = ""

    for piece in pieces:
        sep = "\n\n" if current else ""
        candidate = f"{current}{sep}{piece}" if current else piece
        if _fits_limits(candidate, chunk_size, max_tokens, token_fn):
            current = candidate
        else:
            if current.strip():
                chunks.append(_trim_to_limits(current, chunk_size, max_tokens, token_fn))
            prev = chunks[-1] if chunks else ""
            current = _build_safe_overlap(
                previous_chunk=prev,
                next_piece=piece,
                overlap_chars=chunk_overlap,
                max_chars=chunk_size,
                max_tokens=max_tokens,
                token_fn=token_fn,
            )

    if current.strip():
        chunks.append(_trim_to_limits(current, chunk_size, max_tokens, token_fn))

    # Final hard invariant check: every chunk strictly within limits
    return [c for c in chunks if c.strip() and _fits_limits(c, chunk_size, max_tokens, token_fn)]


def _segment_page_by_sections(
    cleaned_text: str,
    page_headings: List[str],
    inherited_section: str,
) -> Tuple[List[Tuple[str, str]], str]:
    segments: List[Tuple[str, str]] = []
    current_section = inherited_section
    current_lines: List[str] = []

    for line in cleaned_text.splitlines():
        heading = _is_heading(line, page_headings)
        if heading:
            if current_lines:
                body = "\n".join(current_lines).strip()
                if body:
                    segments.append((current_section, body))
                current_lines = []
            current_section = heading
        else:
            current_lines.append(line)

    if current_lines:
        body = "\n".join(current_lines).strip()
        if body:
            segments.append((current_section, body))

    return segments, current_section


def create_chunks(
    document: LoadedDocument,
    pages: List[ExtractedPage],
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    max_tokens: Optional[int] = None,
    token_counter: Optional[Callable[[str], int]] = None,
) -> List[DocumentChunkData]:
    """Convert extracted pages into section-aware chunks with strict limits and [R]/[P] tags."""
    settings = get_settings()
    target_size = chunk_size if chunk_size is not None else settings.rag_chunk_size
    target_overlap = chunk_overlap if chunk_overlap is not None else settings.rag_chunk_overlap
    target_max_tokens = max_tokens if max_tokens is not None else settings.rag_chunk_max_tokens

    embed_service = None
    token_method = "custom"
    if token_counter is None:
        embed_service = get_embedding_service()
        token_fn = embed_service.count_tokens
    else:
        token_fn = token_counter

    chunks: List[DocumentChunkData] = []
    active_section = "General"
    chunk_index = 0

    for page in pages:
        cleaned_page = clean_document_text(page.raw_text)
        if not cleaned_page:
            continue

        cleaned_headings = [
            clean_document_text(h).lstrip("#").strip() for h in page.headings if h.strip()
        ]
        sections, active_section = _segment_page_by_sections(
            cleaned_page, cleaned_headings, active_section
        )

        for section_title, section_body in sections:
            for chunk_body in _split_long_block(
                section_body,
                chunk_size=target_size,
                chunk_overlap=target_overlap,
                max_tokens=target_max_tokens,
                token_fn=token_fn,
            ):
                if len(chunk_body.strip()) < 20:
                    continue

                if embed_service is not None:
                    tok_count, token_method = embed_service.count_tokens_with_method(chunk_body)
                else:
                    tok_count = token_fn(chunk_body)

                rule_type = classify_rule_type(section_title, chunk_body)
                injection_signals = detect_prompt_injection_signals(chunk_body)

                extra_meta = dict(document.extra_metadata)
                extra_meta["relative_path"] = document.relative_path
                extra_meta["file_type"] = document.file_type
                extra_meta["is_active"] = document.is_active
                extra_meta["token_counter_method"] = token_method
                extra_meta["char_count"] = len(chunk_body)
                if page.metadata.get("ocr_used"):
                    extra_meta["ocr_used"] = True
                    extra_meta["ocr_engine"] = page.metadata.get("ocr_engine")
                if injection_signals:
                    extra_meta["untrusted_injection_signals"] = injection_signals

                chunks.append(
                    DocumentChunkData(
                        chunk_id=f"{document.document_id}:{chunk_index}",
                        document_id=document.document_id,
                        document_name=document.document_name,
                        category=document.category,
                        section=section_title or "General",
                        page_number=page.page_number,
                        chunk_index=chunk_index,
                        content=chunk_body,
                        token_estimate=tok_count,
                        version=document.version,
                        effective_date=document.effective_date,
                        verification_status=document.verification_status,
                        draft_status=document.draft_status,
                        rule_type=rule_type,
                        asset_types=list(document.asset_types),
                        extra_metadata=extra_meta,
                    )
                )
                chunk_index += 1

    return chunks
