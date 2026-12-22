"""Tests for the 6 quality improvements: tables, headings, tokens, overlap clamp, [R]/[P] & draft metadata, and OCR fallback."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pymupdf

from app.guards.document_approval import classify_rule_type, parse_pdf_metadata_table
from app.ingestion.chunker import _is_heading, create_chunks
from app.ingestion.document_loader import extract_document_text, load_single_document
from app.ingestion.embedding_service import EmbeddingService
from app.retrieval.generator import SYSTEM_PROMPT, build_context
from app.schemas import ExtractedPage, LoadedDocument, SearchResult

DOCS_DIR = Path(__file__).resolve().parent.parent / "documents"


def test_pdf_table_rows_stay_bound_to_headers():
    pdf_path = DOCS_DIR / "demo" / "fault_outage" / "PS03-DOC-04_Fault_Outage_Management.pdf"
    doc = load_single_document(pdf_path, DOCS_DIR)
    assert doc is not None
    pages = extract_document_text(doc)

    p1 = pages[0].raw_text
    p2 = pages[1].raw_text
    assert "Event: Normal fuse-off | Towns: 4 working hours | Rural: 12 working hours | Compensation single / each of many: Rs.100 / Rs.50" in p1
    assert "Event: Transformer failure | Towns: 24 hours | Rural: 48 hours | Compensation single / each of many: Rs.200 / Rs.100" in p2
    assert "Document ID: PS03-DOC-04" in p1
    # Verify metadata table values extracted cleanly
    assert doc.version == "1.0"
    assert doc.draft_status == "draft"
    assert doc.effective_date == "2026-12-22"


def test_numbered_headings_reject_clause_body_text():
    page_headings = ["1. Purpose", "6. Consumer appeal [R]", "7. Records to keep [P]"]
    assert _is_heading("1. Purpose", page_headings) == "1. Purpose"
    assert _is_heading("6. Consumer appeal [R]", page_headings) == "6. Consumer appeal [R]"
    assert _is_heading("7. Records to keep [P]", page_headings) == "7. Records to keep [P]"
    assert _is_heading("8. References", []) == "8. References"

    # Must NEVER classify decimal numbered rules or [P]/[R] clauses as headings
    assert _is_heading("1.1 [P] Give consumers clear, honest and safe information.", page_headings) is None
    assert _is_heading("5.2 A scheduled outage must not exceed 12 hours in one stretch, with restoration by 6:00 PM.", page_headings) is None
    assert _is_heading("5.4 Safety risk always outranks consumer count.", page_headings) is None
    assert _is_heading("8.1 Electricity Act, 2003, section 42.", page_headings) is None
    # Table rows must never be headings
    assert _is_heading("Role: Control room | Responsibility: Sets priority", page_headings) is None


def test_tokenizer_counts_multilingual_text_and_respects_custom_tokenizer():
    svc = EmbeddingService()
    en_count, method = svc.count_tokens_with_method("Transformer T-04 overload alert on feeder F-12")
    te_count, _ = svc.count_tokens_with_method("తక్కువ వోల్టేజ్ ఫిర్యాదులు పరిశీలన")
    assert en_count > 0
    assert te_count > en_count  # Telugu should cost more tokens than naive char//4 on short text
    assert method in {"model_tokenizer", "tiktoken", "script_aware_fallback"}

    # Custom chunker tokenizer strictly caps chunk tokens
    doc = LoadedDocument("doc_t", "test.md", "test.md", "demo/test.md", "maintenance", "md", "abc", draft_status="draft")
    long_text = " ".join(["transformer"] * 120)
    chunks = create_chunks(
        doc,
        [ExtractedPage(page_number=1, raw_text=long_text)],
        chunk_size=1200,
        chunk_overlap=100,
        max_tokens=30,
        token_counter=lambda s: len(s.split()),
    )
    assert len(chunks) >= 4
    assert all(c.token_estimate <= 30 for c in chunks)
    assert all(len(c.content) <= 1200 for c in chunks)


def test_overlap_never_exceeds_chunk_size_limit():
    doc = LoadedDocument("doc_o", "overlap.md", "overlap.md", "demo/overlap.md", "operating_limits", "md", "def")
    sentences = [
        f"Clause {i}: Monitor distribution transformer T-04 load during summer peak evening demand carefully."
        for i in range(15)
    ]
    chunks = create_chunks(
        doc,
        [ExtractedPage(page_number=1, raw_text="\n\n".join(sentences))],
        chunk_size=260,
        chunk_overlap=120,
        max_tokens=100,
        token_counter=lambda s: len(s.split()),
    )
    assert len(chunks) >= 4
    for ch in chunks:
        assert len(ch.content) <= 260, f"Chunk exceeded char limit: {len(ch.content)} > 260"
        assert ch.token_estimate <= 100


def test_rule_type_classification_and_draft_status_preserved():
    # Legend row alone must stay 'unspecified'
    legend = "Tags: [R] published regulation or utility source; [P] proposed project rule"
    assert classify_rule_type("General", legend) == "unspecified"

    assert classify_rule_type("6. Consumer appeal [R]", "6.1 Unresolved grievance goes to CGRF.") == "published_reference"
    assert classify_rule_type("1. Purpose", "1.1 [P] Give consumers clear information.") == "proposed_project_rule"
    assert classify_rule_type("5. Escalation", "5.1 [R] Statutory limit. 5.2 [P] Internal escalation step.") == "mixed_reference_and_proposed"

    # Check real PDF PS03-DOC-05 has BOTH published_reference and proposed_project_rule chunks!
    pdf_path = DOCS_DIR / "demo" / "escalation" / "PS03-DOC-05_Escalation_Prioritisation.pdf"
    doc = load_single_document(pdf_path, DOCS_DIR)
    assert doc is not None and doc.draft_status == "draft"
    chunks = create_chunks(doc, extract_document_text(doc))
    rule_types = {c.rule_type for c in chunks}
    assert "published_reference" in rule_types, f"Expected published_reference in {rule_types}"
    assert "proposed_project_rule" in rule_types, f"Expected proposed_project_rule in {rule_types}"

    # Verify build_context and SYSTEM_PROMPT expose rule_type and draft_status
    sr = SearchResult(
        chunk_id="c:1",
        document_id="d1",
        document_name="PS03-DOC-05_Escalation_Prioritisation.pdf",
        category="escalation",
        section="6. Consumer appeal [R]",
        page_number=2,
        content="6.1 Unresolved grievance can go to CGRF.",
        version="1.0",
        effective_date="2026-12-22",
        verification_status="synthetic_demo",
        asset_types=[],
        similarity_score=0.8,
        relevance_score=0.8,
        draft_status="draft",
        rule_type="published_reference",
    )
    ctx, _ = build_context([sr])
    assert 'draft_status="draft"' in ctx
    assert 'rule_type="published_reference"' in ctx
    assert "proposed_project_rule" in SYSTEM_PROMPT


def test_ocr_fallback_triggered_for_scanned_pdf(tmp_path: Path):
    scanned_pdf = tmp_path / "scanned_guideline.pdf"
    doc = pymupdf.open()
    doc.new_page(width=400, height=400)  # Blank page (0 extractable chars) simulating scanned PDF
    doc.save(str(scanned_pdf))
    doc.close()

    with patch(
        "app.ingestion.document_loader._run_ocr_on_page",
        return_value=("Scanned transformer overload safety procedure via OCR.", "mock_ocr", "ok"),
    ) as mock_ocr:
        pages = extract_document_text(scanned_pdf)
        assert mock_ocr.called
        assert len(pages) == 1
        assert pages[0].metadata["ocr_used"] is True
        assert pages[0].metadata["ocr_engine"] == "mock_ocr"
        assert "Scanned transformer overload" in pages[0].raw_text

    # When no OCR engine is installed, fails gracefully without crashing
    with patch(
        "app.ingestion.document_loader._run_ocr_on_page",
        return_value=("", "none", "unavailable"),
    ):
        pages2 = extract_document_text(scanned_pdf)
        assert pages2[0].metadata["ocr_used"] is False
        assert pages2[0].metadata["ocr_status"] == "unavailable"


def test_parse_pdf_metadata_table():
    rows = [
        ["Field", "Value"],
        ["Document ID", "PS03-DOC-06"],
        ["Version", "1.0 (draft), 22 December 2026"],
        ["Status", "Hackathon prototype. Not an official APSPDCL document. Needs engineer approval."],
        ["Tags", "[R] published regulation or utility source; [P] proposed project rule"],
    ]
    meta = parse_pdf_metadata_table(rows)
    assert meta["doc_code"] == "PS03-DOC-06"
    assert meta["version"] == "1.0"
    assert meta["draft_status"] == "draft"
    assert meta["effective_date"] == "2026-12-22"
    assert meta["is_official"] is False
    assert meta["has_rp_legend"] is True
