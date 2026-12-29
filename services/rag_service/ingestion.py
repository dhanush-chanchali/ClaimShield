"""PDF & Table Extraction, Cleaning, Metadata Tagging, and Overlapping Chunking (Release v0.3 / CO3)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pdfplumber

from services.rag_service.pii_masker import PIIMasker

DocType = Literal["policy", "hospital_bill"]

_CHROME_LINE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*100%\s+SYNTHETIC\s+FAKE\s+DATA.*$", flags=re.IGNORECASE),
    re.compile(r"^\s*Document\s+ID\s*:\s*.*$", flags=re.IGNORECASE),
    re.compile(r"^\s*Page\s+\d+\s*$", flags=re.IGNORECASE),
)

_SECTION_HEADER_RE = re.compile(
    r"^\s*(?:Section\s+)?([A-Z]{2}-\d+\.\d+)\s*[:\-]\s*(.+)$"
)


@dataclass(frozen=True)
class ExtractedPage:
    """Cleaned text and extracted tables from a single PDF page."""

    page_number: int
    raw_text: str
    cleaned_text: str
    tables: list[list[list[str]]] = field(default_factory=list)


@dataclass(frozen=True)
class CanonicalDocument:
    """Canonical document stored in MongoDB prior to chunking."""

    doc_id: str
    doc_type: DocType
    source_file: str
    num_pages: int
    pii_masked: bool
    pii_counts: dict[str, int]
    pages: list[dict[str, object]]


@dataclass(frozen=True)
class DocumentChunk:
    """Indexed text chunk with full provenance metadata (`doc_id`, `page`, `section`, `doc_type`)."""

    chunk_id: str
    doc_id: str
    doc_type: DocType
    page: int
    section: str
    source_file: str
    chunk_index: int
    text: str

    def to_metadata(self) -> dict[str, str | int]:
        return {
            "doc_id": self.doc_id,
            "doc_type": self.doc_type,
            "page": self.page,
            "section": self.section,
            "source_file": self.source_file,
            "chunk_index": self.chunk_index,
        }


def clean_extracted_text(raw_text: str) -> str:
    """Strip repeating header/footer chrome and normalize whitespace while preserving line breaks."""
    cleaned_lines: list[str] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if any(pat.match(stripped) for pat in _CHROME_LINE_PATTERNS):
            continue
        # Remove trailing "Page N" or "Document ID: ..." glued onto bottom lines
        stripped = re.sub(r"\s*Page\s+\d+\s*$", "", stripped)
        stripped = re.sub(r"\s*Document\s+ID\s*:\s*\S+\s*$", "", stripped)
        stripped = re.sub(r"[ \t]+", " ", stripped).strip()
        if stripped:
            cleaned_lines.append(stripped)
    return "\n".join(cleaned_lines)


def format_table_rows(tables: list[list[list[str | None]]]) -> str:
    """Format pdfplumber extracted tables into clean Markdown-like lines."""
    blocks: list[str] = []
    for tbl in tables:
        rows: list[str] = []
        for row in tbl:
            cells = [" ".join((c or "").split()) for c in row]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            blocks.append("\n".join(rows))
    return "\n\n".join(blocks)


def extract_pdf_pages(pdf_path: str | Path) -> list[ExtractedPage]:
    """Extract text and structured tables from every page of a PDF."""
    path = Path(pdf_path)
    pages: list[ExtractedPage] = []
    with pdfplumber.open(path) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            raw_text = page.extract_text() or ""
            raw_tables = page.extract_tables() or []
            norm_tables = [
                [[" ".join((cell or "").split()) for cell in row] for row in tbl]
                for tbl in raw_tables
            ]
            cleaned = clean_extracted_text(raw_text)
            if norm_tables:
                table_md = format_table_rows(raw_tables)
                if table_md:
                    cleaned = f"{cleaned}\n\n[EXTRACTED_TABLE]\n{table_md}"
            pages.append(
                ExtractedPage(
                    page_number=idx,
                    raw_text=raw_text,
                    cleaned_text=cleaned,
                    tables=norm_tables,
                )
            )
    return pages


def _split_page_into_sections(page_text: str, doc_type: DocType) -> list[tuple[str, str]]:
    """Split a cleaned page into `(section_id, section_text)` segments."""
    if doc_type == "hospital_bill":
        parts = page_text.split("[EXTRACTED_TABLE]", maxsplit=1)
        segments: list[tuple[str, str]] = [("BILL_SUMMARY", parts[0].strip())]
        if len(parts) == 2 and parts[1].strip():
            segments.append(("BILL_LINE_ITEMS", parts[1].strip()))
        return [(sec, txt) for sec, txt in segments if txt]

    sections: list[tuple[str, str]] = []
    current_sec = "PREAMBLE"
    buffer: list[str] = []

    for line in page_text.splitlines():
        match = _SECTION_HEADER_RE.match(line)
        if match:
            if buffer:
                sections.append((current_sec, "\n".join(buffer).strip()))
            current_sec = match.group(1).upper()
            buffer = [line]
        else:
            buffer.append(line)

    if buffer:
        sections.append((current_sec, "\n".join(buffer).strip()))

    # Drop tiny title-only preamble if real policy sections follow on page 1
    if len(sections) > 1 and sections[0][0] == "PREAMBLE" and len(sections[0][1]) < 220:
        sections = sections[1:]
    return sections


def chunk_text_with_overlap(
    text: str,
    chunk_size: int = 512,
    chunk_overlap: int = 80,
) -> list[str]:
    """Split text into overlapping character windows breaking cleanly at word boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must satisfy 0 <= chunk_overlap < chunk_size")

    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    step = chunk_size - chunk_overlap
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            # Snap end back to nearest whitespace so we never slice mid-word
            ws = cleaned.rfind(" ", start + step // 2, end)
            if ws > start:
                end = ws
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(start + 1, end - chunk_overlap)
    return chunks


def ingest_pdf_document(
    pdf_path: str | Path,
    doc_type: DocType,
    doc_id: str | None = None,
    chunk_size: int = 512,
    chunk_overlap: int = 80,
    mask_pii: bool = True,
    respect_sections: bool = True,
) -> tuple[CanonicalDocument, list[DocumentChunk], PIIMasker | None]:
    """Full ingestion pipeline: extract PDF + tables -> clean -> optional PII mask -> tag & chunk."""
    path = Path(pdf_path)
    resolved_doc_id = doc_id or path.stem.upper()
    pages = extract_pdf_pages(path)

    masker: PIIMasker | None = PIIMasker() if mask_pii else None
    total_pii_counts: dict[str, int] = {}
    canonical_pages: list[dict[str, object]] = []
    all_chunks: list[DocumentChunk] = []
    chunk_counter = 0

    for page in pages:
        text = page.cleaned_text
        if masker is not None:
            report = masker.mask(text)
            text = report.masked_text
            for k, v in report.counts_by_type.items():
                total_pii_counts[k] = total_pii_counts.get(k, 0) + v

        canonical_pages.append(
            {
                "page": page.page_number,
                "text": text,
                "table_count": len(page.tables),
            }
        )

        if respect_sections:
            segments = _split_page_into_sections(text, doc_type=doc_type)
        else:
            # Tag flat sliding chunks with dominant section ID found inside each chunk
            segments = [("FULL_PAGE", text)]

        for sec_id, sec_text in segments:
            pieces = chunk_text_with_overlap(
                sec_text, chunk_size=chunk_size, chunk_overlap=chunk_overlap
            )
            for piece in pieces:
                resolved_sec = sec_id
                if resolved_sec == "FULL_PAGE":
                    m = re.search(r"\b([A-Z]{2}-\d+\.\d+)\b", piece)
                    resolved_sec = m.group(1) if m else "GENERAL"
                all_chunks.append(
                    DocumentChunk(
                        chunk_id=f"{resolved_doc_id}::p{page.page_number}::{resolved_sec}::c{chunk_counter}",
                        doc_id=resolved_doc_id,
                        doc_type=doc_type,
                        page=page.page_number,
                        section=resolved_sec,
                        source_file=path.name,
                        chunk_index=chunk_counter,
                        text=piece,
                    )
                )
                chunk_counter += 1

    canonical = CanonicalDocument(
        doc_id=resolved_doc_id,
        doc_type=doc_type,
        source_file=path.name,
        num_pages=len(pages),
        pii_masked=mask_pii,
        pii_counts=total_pii_counts,
        pages=canonical_pages,
    )
    return canonical, all_chunks, masker
