"""Swappable document extraction and clause-boundary chunking (FR-M3-02..06, DL-005)."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.gateway.router import LLMGateway


@dataclass
class PageText:
    """Extracted text anchored to a 1-based source page number."""

    page_number: int
    text: str
    method: str


@dataclass
class DocumentExtractionResult:
    """Full extracted document with per-page provenance and audit metadata."""

    pages: list[PageText]
    extraction_method: str
    provider: str
    model: str
    host: str
    degraded: bool

    @property
    def combined_text(self) -> str:
        return "\n\n".join(
            f"[Page {p.page_number}]\n{p.text}" for p in self.pages if p.text.strip()
        )


class DocumentExtractorInterface(ABC):
    """Swappable PDF/DOCX/Image extractor interface (DL-005)."""

    @abstractmethod
    async def extract(
        self,
        file_path: Path,
        *,
        confidential: bool,
        gateway: LLMGateway,
    ) -> DocumentExtractionResult:
        """Extract page-indexed text from a rights document."""


class PyMuPDFDocxTesseractExtractor(DocumentExtractorInterface):
    """Primary SRS extractor: PyMuPDF (digital PDF), python-docx (DOCX), OCR (scans/images)."""

    async def extract(
        self,
        file_path: Path,
        *,
        confidential: bool,
        gateway: LLMGateway,
    ) -> DocumentExtractionResult:
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return await self._extract_pdf(file_path, confidential=confidential, gateway=gateway)
        if ext == ".docx":
            return self._extract_docx(file_path)
        if ext in (".jpg", ".jpeg", ".png", ".webp"):
            ocr_res = await gateway.ocr(file_path=file_path, confidential=confidential)
            text = str(ocr_res.data.get("text", "")).strip()
            return DocumentExtractionResult(
                pages=[PageText(page_number=1, text=text, method=ocr_res.model)],
                extraction_method="ocr",
                provider=ocr_res.provider,
                model=ocr_res.model,
                host=ocr_res.host,
                degraded=ocr_res.degraded or not text,
            )
        raise ValueError(f"Unsupported contract extension: {ext}")

    async def _extract_pdf(
        self,
        file_path: Path,
        *,
        confidential: bool,
        gateway: LLMGateway,
    ) -> DocumentExtractionResult:
        pages: list[PageText] = []
        method = "pymupdf"
        try:
            import fitz

            with fitz.open(str(file_path)) as doc:
                for idx, page in enumerate(doc, start=1):
                    txt = str(page.get_text("text") or "").strip()
                    pages.append(PageText(page_number=idx, text=txt, method="pymupdf"))
        except Exception:
            # Permissive fallback using pypdf (DL-005)
            from pypdf import PdfReader

            pages.clear()
            method = "pypdf"
            reader = PdfReader(str(file_path))
            for idx, page in enumerate(reader.pages, start=1):
                txt = str(page.extract_text() or "").strip()
                pages.append(PageText(page_number=idx, text=txt, method="pypdf"))

        # Rasterize individual scans so that mixed PDFs retain physical page numbers.
        provider, model, host = "local", method, "localhost"
        degraded = not pages
        missing = [page for page in pages if not page.text.strip()]
        if missing and method == "pymupdf":
            with fitz.open(str(file_path)) as doc, TemporaryDirectory() as folder:
                for page_text in missing:
                    try:
                        page = doc[page_text.page_number - 1]
                        scale = min(2.0, 2400 / max(page.rect.width, page.rect.height, 1))
                        image = Path(folder) / "page.png"
                        page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).save(
                            str(image)
                        )
                        response = await gateway.ocr(file_path=image, confidential=confidential)
                        page_text.text = str(response.data.get("text") or "").strip()
                        page_text.method = response.model
                        provider, model, host = response.provider, response.model, response.host
                        degraded = degraded or response.degraded
                    except Exception:
                        degraded = True
            method = "ocr" if len(missing) == len(pages) else "pymupdf+ocr"
        return DocumentExtractionResult(
            pages=pages,
            extraction_method=method,
            provider=provider,
            model=model,
            host=host,
            degraded=degraded or any(not page.text for page in pages),
        )

    @staticmethod
    def _extract_docx(file_path: Path) -> DocumentExtractionResult:
        from docx import Document

        doc = Document(str(file_path))
        from docx.oxml.ns import qn
        from docx.text.paragraph import Paragraph

        # Word layout is renderer-dependent. Respect explicit page breaks and source order.
        blocks: list[list[str]] = [[]]
        for block in doc.iter_inner_content():
            if isinstance(block, Paragraph):
                if block.paragraph_format.page_break_before and blocks[-1]:
                    blocks.append([])
                for node in block._p.iter():
                    if node.tag == qn("w:br") and node.get(qn("w:type")) == "page":
                        blocks.append([])
                    elif node.tag == qn("w:t"):
                        blocks[-1].append(node.text or "")
                    elif node.tag in (qn("w:br"), qn("w:tab")):
                        blocks[-1].append(" ")
                blocks[-1].append("\n\n")
            else:
                for row in block.rows:
                    blocks[-1].append(" | ".join(c.text.strip() for c in row.cells) + "\n\n")
        pages = [
            PageText(i, "".join(parts).strip(), "python-docx") for i, parts in enumerate(blocks, 1)
        ]
        return DocumentExtractionResult(
            pages=pages,
            extraction_method="python-docx",
            provider="local",
            model="python-docx",
            host="localhost",
            degraded=False,
        )


_HEADING_PATTERN = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+|(?:Section|Clause|Article|ARTICLE|SECTION|CLAUSE)\s+\d+[:.\s])",
    re.MULTILINE,
)


@dataclass
class ClauseChunk:
    """A document chunk bounded along clause/section boundaries (FR-M3-06)."""

    page_number: int
    text: str


class ClauseBoundaryChunker:
    """Split long rights documents along clause/section boundaries preserving page numbers."""

    def __init__(self, *, max_chunk_chars: int = 3500) -> None:
        self.max_chunk_chars = max_chunk_chars

    def chunk(self, pages: list[PageText]) -> list[ClauseChunk]:
        chunks: list[ClauseChunk] = []
        for page in pages:
            raw = page.text.strip()
            if not raw:
                continue
            if len(raw) <= self.max_chunk_chars:
                chunks.append(ClauseChunk(page_number=page.page_number, text=raw))
                continue

            # Split at clause/section headings first, then paragraphs
            split_indices = [m.start() for m in _HEADING_PATTERN.finditer(raw)]
            if not split_indices or split_indices[0] != 0:
                split_indices = [0] + split_indices
            segments: list[str] = []
            for i, start in enumerate(split_indices):
                end = split_indices[i + 1] if i + 1 < len(split_indices) else len(raw)
                seg = raw[start:end].strip()
                if seg:
                    segments.append(seg)

            buffer = ""
            for seg in segments:
                if len(buffer) + len(seg) + 2 <= self.max_chunk_chars:
                    buffer = f"{buffer}\n\n{seg}".strip()
                else:
                    if buffer:
                        chunks.append(ClauseChunk(page_number=page.page_number, text=buffer))
                    if len(seg) <= self.max_chunk_chars:
                        buffer = seg
                    else:
                        for j in range(0, len(seg), self.max_chunk_chars):
                            chunks.append(
                                ClauseChunk(
                                    page_number=page.page_number,
                                    text=seg[j : j + self.max_chunk_chars],
                                )
                            )
                        buffer = ""
            if buffer:
                chunks.append(ClauseChunk(page_number=page.page_number, text=buffer))
        return chunks
