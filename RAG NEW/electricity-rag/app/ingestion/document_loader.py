"""Document discovery, PDF table-aware + OCR-fallback extraction, DOCX/TXT/MD extraction, and CLI.

Usage:
    python -m app.ingestion.document_loader
    python -m app.ingestion.document_loader --force
    python -m app.ingestion.document_loader --categories operating_limits maintenance
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import logging
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from sqlalchemy import Engine

from app.config import DOCUMENT_CATEGORIES, DOCUMENT_TIERS, get_settings
from app.database.connection import init_vector_db
from app.guards.document_approval import (
    parse_pdf_metadata_table,
    validate_document_for_ingestion,
)
from app.ingestion.chunker import create_chunks
from app.ingestion.embedding_service import EmbeddingService, generate_embeddings
from app.retrieval.vector_search import (
    InMemoryVectorStore,
    get_existing_document_hashes,
    store_vectors,
)
from app.schemas import DocumentChunkData, ExtractedPage, LoadedDocument

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS: Dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "md",
}

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*\r?\n", re.DOTALL)
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
# Strict single-level section heading ONLY (rejects "1.1 [P] ...", "5.2 ...", "8.1 ...")
_SECTION_NUMBER_HEADING_RE = re.compile(
    r"^\d+\.\s+[A-Z\u0C00-\u0C7F][^.\n]{2,70}(?:\s*\[[RP]\])?\s*$"
)
_CLAUSE_PREFIX_RE = re.compile(r"^\d+\.\d+\b")
_CLAUSE_TAG_PREFIX_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s*\[[RP]\]")
_EXPLICIT_PAGE_MARKER_RE = re.compile(r"^\s*<!--\s*page\s*:\s*(\d+)\s*-->\s*$", re.IGNORECASE)
_ALNUM_OR_TELUGU_RE = re.compile(r"[A-Za-z0-9\u0C00-\u0C7F]")

_DEFAULT_ASSET_HINTS: Dict[str, List[str]] = {
    "transformer": ["transformer", "dtr", "distribution transformer", "ట్రాన్స్‌ఫార్మర్", "ట్రాన్స్ఫార్మర్"],
    "feeder": ["feeder", "ht feeder", "lt feeder", "ఫీడర్"],
    "substation": ["substation", "సబ్‌స్టేషన్", "సబ్స్టేషన్"],
    "line": ["overhead line", "conductor", "service line", "cable"],
    "meter": ["meter", "smart meter", "మీటర్"],
}


def compute_file_hash(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            hasher.update(block)
    return hasher.hexdigest()


def make_document_id(relative_path: str) -> str:
    normalized = relative_path.replace("\\", "/").strip().lower()
    return f"doc_{hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]}"


def _parse_simple_frontmatter(text: str) -> Dict[str, Any]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}
    meta: Dict[str, Any] = {}
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        key = key.strip().lower()
        val = raw_val.strip().strip('"').strip("'")
        if val.startswith("[") and val.endswith("]"):
            meta[key] = [i.strip().strip('"').strip("'") for i in val[1:-1].split(",") if i.strip()]
        elif val.lower() in {"true", "false"}:
            meta[key] = val.lower() == "true"
        else:
            meta[key] = val
    return meta


def strip_frontmatter(text: str) -> str:
    return _FRONTMATTER_RE.sub("", text, count=1)


def _load_sidecar_metadata(file_path: Path) -> Dict[str, Any]:
    for candidate in (
        file_path.with_suffix(file_path.suffix + ".meta.json"),
        file_path.with_suffix(".meta.json"),
    ):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception as exc:
                logger.warning("Failed to parse sidecar metadata %s: %s", candidate, exc)
    return {}


def _extract_embedded_text_metadata(file_path: Path, file_type: str) -> Dict[str, Any]:
    if file_type not in {"txt", "md"}:
        return {}
    try:
        return _parse_simple_frontmatter(file_path.read_text(encoding="utf-8", errors="ignore")[:4096])
    except Exception:
        return {}


def _extract_pdf_header_metadata(file_path: Path) -> Dict[str, Any]:
    """Read key-value metadata table from page 1 of a structured PDF if present."""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf

    try:
        with pymupdf.open(str(file_path)) as pdf:
            if len(pdf) == 0:
                return {}
            with contextlib.redirect_stdout(io.StringIO()):
                tables = pdf[0].find_tables().tables
            for tbl in tables:
                rows = tbl.extract()
                if len(rows) >= 2 and len(rows[0]) == 2:
                    first_keys = {((r[0] or "").strip().lower()) for r in rows[1:]}
                    if first_keys & {"document id", "version", "status", "tags"}:
                        return parse_pdf_metadata_table(rows)
    except Exception as exc:
        logger.debug("PDF metadata table inspection skipped for %s: %s", file_path.name, exc)
    return {}


def infer_asset_types(text_or_name: str) -> List[str]:
    lowered = text_or_name.lower()
    return [asset for asset, kws in _DEFAULT_ASSET_HINTS.items() if any(kw in lowered for kw in kws)]


def _resolve_tier_and_category(file_path: Path, documents_root: Path) -> Tuple[str, str]:
    parts = file_path.relative_to(documents_root).parts
    if not parts:
        return "demo", "uncategorized"
    if parts[0].lower() in DOCUMENT_TIERS:
        tier = parts[0].lower()
        return (tier, parts[1].lower()) if len(parts) >= 3 else (tier, "uncategorized")
    if len(parts) >= 2:
        return "demo", parts[0].lower()
    return "demo", "uncategorized"


def load_single_document(file_path: Path, documents_root: Path) -> Optional[LoadedDocument]:
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        return None
    if file_path.name.startswith(".") or file_path.name.endswith(".meta.json"):
        return None

    file_type = SUPPORTED_EXTENSIONS[suffix]
    rel_path = file_path.relative_to(documents_root).as_posix()
    tier, category = _resolve_tier_and_category(file_path, documents_root)
    file_hash = compute_file_hash(file_path)

    meta: Dict[str, Any] = {}
    if file_type == "pdf":
        meta.update(_extract_pdf_header_metadata(file_path))
    meta.update(_extract_embedded_text_metadata(file_path, file_type))
    meta.update(_load_sidecar_metadata(file_path))

    default_status = "approved" if tier == "approved" else "synthetic_demo"
    version = str(meta.get("version", "1.0"))
    effective_date = meta.get("effective_date")
    if effective_date is not None:
        effective_date = str(effective_date).strip() or None

    verification_status = str(meta.get("verification_status", default_status)).strip().lower()
    draft_status = str(meta.get("draft_status", "unspecified")).strip().lower() or "unspecified"
    is_active = bool(meta.get("is_active", verification_status not in {"outdated", "deprecated", "superseded"}))

    raw_assets = meta.get("asset_types")
    if isinstance(raw_assets, list):
        asset_types = [str(a).strip().lower() for a in raw_assets if str(a).strip()]
    elif isinstance(raw_assets, str) and raw_assets.strip():
        asset_types = [a.strip().lower() for a in raw_assets.split(",") if a.strip()]
    else:
        asset_types = infer_asset_types(file_path.stem)

    known_keys = {
        "version",
        "effective_date",
        "verification_status",
        "draft_status",
        "asset_types",
        "is_active",
    }
    extra_metadata = {k: v for k, v in meta.items() if k not in known_keys}
    extra_metadata["document_tier"] = tier

    return LoadedDocument(
        document_id=make_document_id(rel_path),
        document_name=file_path.name,
        file_path=str(file_path.resolve()),
        relative_path=rel_path,
        category=category,
        file_type=file_type,
        file_hash=file_hash,
        version=version,
        effective_date=effective_date,
        verification_status=verification_status,
        draft_status=draft_status,
        asset_types=asset_types,
        is_active=is_active,
        extra_metadata=extra_metadata,
    )


def load_documents(
    documents_dir: Optional[Path] = None,
    categories: Optional[List[str]] = None,
) -> Tuple[List[LoadedDocument], List[str]]:
    settings = get_settings()
    root = Path(documents_dir or settings.rag_documents_dir).resolve()
    if not root.exists():
        return [], [f"Documents directory not found: {root}"]

    allowed_categories = {c.lower() for c in categories} if categories else None
    loaded: List[LoadedDocument] = []
    warnings: List[str] = []
    seen_hashes: Dict[str, str] = {}

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        doc = load_single_document(path, root)
        if doc is None:
            continue
        if allowed_categories and doc.category not in allowed_categories:
            continue
        if doc.file_hash in seen_hashes:
            msg = f"Duplicate document content skipped: '{doc.relative_path}' matches '{seen_hashes[doc.file_hash]}'"
            logger.warning(msg)
            warnings.append(msg)
            continue

        doc, guard_warnings = validate_document_for_ingestion(doc)
        warnings.extend(guard_warnings)
        seen_hashes[doc.file_hash] = doc.relative_path
        loaded.append(doc)

    return loaded, warnings


# ---------------------------------------------------------------------------
# PDF Table Formatting & OCR Fallback
# ---------------------------------------------------------------------------


def _clean_cell(val: Optional[str]) -> str:
    return " ".join((val or "").replace("\r", " ").replace("\n", " ").split()).strip()


def format_table_rows(rows: Sequence[Sequence[Optional[str]]]) -> str:
    """Convert extracted table rows into self-contained `Header: Value` lines.

    Keeps every parameter name explicitly attached to its value so chunking never
    separates table columns from their labels.
    """
    cleaned_rows = [[_clean_cell(cell) for cell in row] for row in rows]
    cleaned_rows = [r for r in cleaned_rows if any(r)]
    if not cleaned_rows:
        return ""

    header = cleaned_rows[0]
    data_rows = cleaned_rows[1:]
    if not data_rows:
        return " | ".join(c for c in header if c)

    lines: List[str] = []

    # Clean key-value table (e.g. Field | Value -> "Document ID: PS03-DOC-06")
    if len(header) == 2 and header[0].lower() in {"field", "parameter", "key", "attribute"} and header[1].lower() in {"value", "details", "description"}:
        for row in data_rows:
            k = row[0] if len(row) > 0 else ""
            v = row[1] if len(row) > 1 else ""
            if k or v:
                lines.append(f"{k}: {v}" if k and v else (k or v))
        return "\n".join(lines)

    for row in data_rows:
        pairs: List[str] = []
        for col_idx, cell_val in enumerate(row):
            col_name = header[col_idx] if col_idx < len(header) else f"Col {col_idx + 1}"
            if cell_val:
                pairs.append(f"{col_name}: {cell_val}" if col_name else cell_val)
        if pairs:
            lines.append(" | ".join(pairs))

    return "\n".join(lines)


def _point_inside_any_bbox(cx: float, cy: float, bboxes: Sequence[Tuple[float, float, float, float]], pad: float = 2.0) -> bool:
    for x0, y0, x1, y1 in bboxes:
        if (x0 - pad) <= cx <= (x1 + pad) and (y0 - pad) <= cy <= (y1 + pad):
            return True
    return False


def _run_ocr_on_page(page, dpi: int = 200, lang: str = "eng+tel") -> Tuple[str, str, str]:
    """Render a low-text PDF page to PNG and run OCR if an OCR backend is available.

    Returns: `(extracted_text, engine_name, ocr_status)`.
    """
    try:
        pixmap = page.get_pixmap(dpi=dpi)
        png_bytes = pixmap.tobytes("png")
    except Exception as exc:
        logger.warning("Failed to render PDF page for OCR: %s", exc)
        return "", "none", "error"

    # 1. Try pytesseract (if package + Tesseract binary exist)
    try:
        import pytesseract
        from PIL import Image

        if shutil.which("tesseract"):
            img = Image.open(io.BytesIO(png_bytes))
            ocr_text = pytesseract.image_to_string(img, lang=lang) or ""
            return ocr_text.strip(), f"pytesseract({lang})", "ok"
    except ImportError:
        pass
    except Exception as exc:
        logger.warning("pytesseract OCR failed: %s", exc)
        return "", "pytesseract", "error"

    # 2. Try RapidOCR (pure Python ONNX)
    try:
        from rapidocr_onnxruntime import RapidOCR

        engine = RapidOCR()
        result, _ = engine(png_bytes)
        lines = [item[1] for item in (result or []) if len(item) >= 2 and item[1]]
        return "\n".join(lines).strip(), "rapidocr", "ok"
    except ImportError:
        pass
    except Exception as exc:
        logger.warning("RapidOCR failed: %s", exc)
        return "", "rapidocr", "error"

    # 3. Try EasyOCR
    try:
        import easyocr

        langs = ["en", "te"] if "tel" in lang.lower() else ["en"]
        reader = easyocr.Reader(langs, gpu=False, verbose=False)
        lines = reader.readtext(png_bytes, detail=0)
        return "\n".join(str(x) for x in lines).strip(), "easyocr", "ok"
    except ImportError:
        pass
    except Exception as exc:
        logger.warning("EasyOCR failed: %s", exc)
        return "", "easyocr", "error"

    logger.warning(
        "Scanned/low-text PDF page detected, but no OCR engine is installed. "
        "Install `pytesseract` (with Tesseract binary) or `rapidocr-onnxruntime` to enable OCR fallback."
    )
    return "", "none", "unavailable"


def _extract_pdf(file_path: Path) -> List[ExtractedPage]:
    """Extract PDF text with table row preservation, strict heading cues, and OCR fallback."""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf

    settings = get_settings()
    pages: List[ExtractedPage] = []

    with pymupdf.open(str(file_path)) as pdf:
        for idx, page in enumerate(pdf, start=1):
            headings: List[str] = []
            elements: List[Tuple[float, str]] = []
            table_bboxes: List[Tuple[float, float, float, float]] = []
            table_count = 0

            # 1. Detect and format tables into self-contained `Header: Value` rows
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    detected_tables = page.find_tables().tables
                for tbl in detected_tables:
                    rows = tbl.extract()
                    formatted = format_table_rows(rows)
                    if formatted:
                        table_bboxes.append(tuple(tbl.bbox))
                        elements.append((float(tbl.bbox[1]), formatted))
                        table_count += 1
            except Exception as exc:
                logger.debug("PDF table extraction skipped on page %s of %s: %s", idx, file_path.name, exc)

            # 2. Extract non-table text lines in true vertical reading order + font-size heading cues
            try:
                block_dict = page.get_text("dict")
                body_sizes: List[float] = []
                raw_lines: List[Tuple[float, float, str, bool]] = []

                for block in block_dict.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    for line in block.get("lines", []):
                        bbox = line.get("bbox", (0, 0, 0, 0))
                        cx = (bbox[0] + bbox[2]) / 2.0
                        cy = (bbox[1] + bbox[3]) / 2.0
                        if _point_inside_any_bbox(cx, cy, table_bboxes):
                            continue
                        spans = line.get("spans", [])
                        if not spans:
                            continue
                        txt = "".join(s.get("text", "") for s in spans).strip()
                        if not txt:
                            continue
                        max_size = max(float(s.get("size", 0)) for s in spans)
                        is_bold = any(bool(s.get("flags", 0) & 16) for s in spans)
                        body_sizes.append(max_size)
                        raw_lines.append((float(bbox[1]), max_size, txt, is_bold))

                body_size = sorted(body_sizes)[len(body_sizes) // 2] if body_sizes else 10.0
                for y0, size, txt, is_bold in raw_lines:
                    elements.append((y0, txt))
                    is_clause = bool(_CLAUSE_PREFIX_RE.match(txt) or _CLAUSE_TAG_PREFIX_RE.match(txt))
                    if (
                        not is_clause
                        and len(txt) >= 3
                        and len(txt) <= 85
                        and not txt.endswith(".")
                        and (size >= body_size + 1.5 or (is_bold and len(txt.split()) <= 10))
                    ):
                        if txt not in headings:
                            headings.append(txt)
            except Exception as exc:
                logger.debug("PDF block extraction skipped on page %s of %s: %s", idx, file_path.name, exc)
                fallback_txt = page.get_text("text") or ""
                if fallback_txt.strip():
                    elements.append((0.0, fallback_txt))

            elements.sort(key=lambda pair: pair[0])
            raw_text = "\n".join(text for _, text in elements).strip()

            # 3. OCR fallback if normal extraction yields almost no meaningful text
            meaningful_chars = len(_ALNUM_OR_TELUGU_RE.findall(raw_text))
            ocr_used = False
            ocr_engine = "none"
            ocr_status = "not_needed"
            if settings.rag_enable_ocr_fallback and meaningful_chars < settings.rag_ocr_min_chars:
                ocr_text, ocr_engine, ocr_status = _run_ocr_on_page(
                    page,
                    dpi=settings.rag_ocr_dpi,
                    lang=settings.rag_ocr_lang,
                )
                if ocr_status == "ok" and ocr_text:
                    raw_text = ocr_text
                    ocr_used = True

            pages.append(
                ExtractedPage(
                    page_number=idx,
                    raw_text=raw_text,
                    headings=headings,
                    metadata={
                        "source_type": "pdf",
                        "table_count": table_count,
                        "ocr_used": ocr_used,
                        "ocr_engine": ocr_engine,
                        "ocr_status": ocr_status,
                    },
                )
            )
    return pages


def _paragraph_has_page_break(paragraph) -> bool:
    xml = paragraph._p.xml
    return 'w:type="page"' in xml or "lastRenderedPageBreak" in xml


def _extract_docx(file_path: Path) -> List[ExtractedPage]:
    from docx import Document
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(file_path))
    pages: List[ExtractedPage] = []
    page_num = 1
    lines: List[str] = []
    headings: List[str] = []

    def _flush() -> None:
        nonlocal page_num, lines, headings
        if lines:
            pages.append(ExtractedPage(page_number=page_num, raw_text="\n".join(lines), headings=list(headings), metadata={"source_type": "docx"}))
            lines = []
            headings = []
            page_num += 1

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = (para.text or "").strip()
            if _paragraph_has_page_break(para) and lines:
                _flush()
            if not text:
                continue
            style_name = (para.style.name if para.style else "") or ""
            if style_name.lower().startswith("heading") or style_name.lower() == "title":
                lvl = re.search(r"(\d+)", style_name)
                prefix = "#" * min(max(int(lvl.group(1)) if lvl else 1, 1), 6)
                lines.append(f"{prefix} {text}")
                headings.append(text)
            else:
                lines.append(text)
        elif isinstance(child, CT_Tbl):
            tbl_rows = [[c.text for c in row.cells] for row in Table(child, doc).rows]
            formatted = format_table_rows(tbl_rows)
            if formatted:
                lines.append(formatted)

    if lines or not pages:
        _flush()
    return pages


def _extract_plain_or_markdown(file_path: Path, file_type: str) -> List[ExtractedPage]:
    raw = strip_frontmatter(file_path.read_text(encoding="utf-8", errors="replace"))
    segments = raw.split("\f") if "\f" in raw else [raw]
    pages: List[ExtractedPage] = []
    next_page = 1

    for seg in segments:
        lines: List[str] = []
        headings: List[str] = []
        cur_page = next_page
        for line in seg.splitlines():
            marker = _EXPLICIT_PAGE_MARKER_RE.match(line)
            if marker:
                if lines:
                    pages.append(ExtractedPage(page_number=cur_page, raw_text="\n".join(lines), headings=list(headings), metadata={"source_type": file_type}))
                    lines, headings = [], []
                cur_page = int(marker.group(1))
                next_page = cur_page + 1
                continue
            stripped = line.strip()
            md = _MD_HEADING_RE.match(stripped)
            if md:
                headings.append(md.group(2).strip())
            elif (
                not _CLAUSE_PREFIX_RE.match(stripped)
                and not _CLAUSE_TAG_PREFIX_RE.match(stripped)
                and _SECTION_NUMBER_HEADING_RE.match(stripped)
            ):
                headings.append(stripped)
            lines.append(line)
        if lines:
            pages.append(ExtractedPage(page_number=cur_page, raw_text="\n".join(lines), headings=list(headings), metadata={"source_type": file_type}))
            next_page = max(next_page, cur_page + 1)

    return pages or [ExtractedPage(page_number=1, raw_text="", headings=[], metadata={"source_type": file_type})]


def extract_document_text(document: Union[LoadedDocument, Path, str]) -> List[ExtractedPage]:
    """Extract text, structured tables, and page numbers (with OCR fallback for scanned PDFs)."""
    if isinstance(document, LoadedDocument):
        file_path, file_type = Path(document.file_path), document.file_type.lower()
    else:
        file_path = Path(document)
        file_type = file_path.suffix.lower().lstrip(".")

    if not file_path.is_file():
        raise FileNotFoundError(f"Document file not found: {file_path}")
    if file_type == "pdf":
        return _extract_pdf(file_path)
    if file_type == "docx":
        return _extract_docx(file_path)
    if file_type in {"txt", "md"}:
        return _extract_plain_or_markdown(file_path, file_type)
    raise ValueError(f"Unsupported document format '{file_type}' for {file_path.name}")


# ---------------------------------------------------------------------------
# Ingestion pipeline & CLI
# ---------------------------------------------------------------------------


@dataclass
class IngestionSummary:
    discovered: int = 0
    ingested: int = 0
    skipped_unchanged: int = 0
    skipped_duplicates: int = 0
    failed: int = 0
    total_chunks: int = 0
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


def build_embedding_input(chunk: DocumentChunkData) -> str:
    asset_str = ", ".join(chunk.asset_types) if chunk.asset_types else "general"
    return (
        f"Document: {chunk.document_name} | Category: {chunk.category} | "
        f"Section: {chunk.section} | RuleType: {chunk.rule_type} | Assets: {asset_str}\n"
        f"{chunk.content}"
    )


def ingest_documents(
    documents_dir: Optional[Path] = None,
    categories: Optional[Sequence[str]] = None,
    force_reingest: bool = False,
    embedding_service: Optional[EmbeddingService] = None,
    engine: Optional[Engine] = None,
    memory_store: Optional[InMemoryVectorStore] = None,
    initialize_db: bool = True,
) -> IngestionSummary:
    settings = get_settings()
    target_dir = Path(documents_dir or settings.rag_documents_dir)
    summary = IngestionSummary()

    if memory_store is None and initialize_db:
        init_vector_db(engine=engine)

    docs, loader_warnings = load_documents(
        documents_dir=target_dir,
        categories=list(categories) if categories else None,
    )
    summary.warnings.extend(loader_warnings)
    summary.skipped_duplicates += sum(1 for w in loader_warnings if "Duplicate document content" in w)
    summary.discovered = len(docs)
    if not docs:
        return summary

    existing_hashes = (
        {d_id: d.file_hash for d_id, d in memory_store.documents.items()}
        if memory_store is not None
        else get_existing_document_hashes(engine=engine)
    )

    for doc in docs:
        try:
            if not force_reingest and existing_hashes.get(doc.document_id) == doc.file_hash:
                summary.skipped_unchanged += 1
                continue

            pages = extract_document_text(doc)
            for p in pages:
                if p.metadata.get("ocr_status") == "unavailable":
                    summary.warnings.append(
                        f"Page {p.page_number} of '{doc.relative_path}' had minimal text; OCR fallback unavailable (install pytesseract or rapidocr-onnxruntime)."
                    )

            tok_fn = embedding_service.count_tokens if (embedding_service is not None and hasattr(embedding_service, "count_tokens")) else None
            chunks = create_chunks(doc, pages, token_counter=tok_fn)
            if not chunks:
                summary.warnings.append(f"No extractable text chunks generated from '{doc.relative_path}'")
                continue

            vectors = generate_embeddings(
                [build_embedding_input(c) for c in chunks],
                input_type="document",
                embedding_service=embedding_service,
            )
            for chunk, vec in zip(chunks, vectors):
                chunk.embedding = vec

            for chunk in chunks:
                signals = chunk.extra_metadata.get("untrusted_injection_signals")
                if signals:
                    summary.warnings.append(
                        f"Prompt-injection signal(s) {signals} flagged in '{doc.relative_path}' (page {chunk.page_number})"
                    )

            if memory_store is not None:
                stored, count = memory_store.upsert(doc, chunks, page_count=len(pages), force_reingest=force_reingest)
            else:
                stored, count = store_vectors(doc, chunks, page_count=len(pages), engine=engine, force_reingest=force_reingest)

            if stored:
                summary.ingested += 1
                summary.total_chunks += count
            else:
                summary.skipped_duplicates += 1
        except Exception as exc:
            summary.failed += 1
            logger.exception("Failed to ingest '%s'", doc.relative_path)
            summary.errors.append(f"Failed to ingest '{doc.relative_path}': {exc}")

    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    parser = argparse.ArgumentParser(description="Ingest documents into the RAG vector store.")
    parser.add_argument("--documents-dir", type=Path, default=None)
    parser.add_argument("--categories", nargs="*", choices=DOCUMENT_CATEGORIES, default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    summary = ingest_documents(
        documents_dir=args.documents_dir,
        categories=args.categories,
        force_reingest=args.force,
    )
    print(f"\nDiscovered={summary.discovered} Ingested={summary.ingested} SkippedUnchanged={summary.skipped_unchanged} SkippedDuplicates={summary.skipped_duplicates} Failed={summary.failed} Chunks={summary.total_chunks}")
    for w in summary.warnings:
        print("WARNING:", w)
    for e in summary.errors:
        print("ERROR:", e)
    return 1 if summary.errors else 0


if __name__ == "__main__":
    sys.exit(main())
