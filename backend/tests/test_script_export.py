from pathlib import Path

import pymupdf
from docx import Document

from app.agents.report_agent import ReportBuilderAgent


def test_indic_export(tmp_path: Path) -> None:
    sample = "English \u0939\u093f\u0928\u094d\u0926\u0940 \u0c24\u0c46\u0c32\u0c41\u0c17\u0c41"
    sections = [("Feedback", [sample])]
    pdf = tmp_path / "review.pdf"
    word = tmp_path / "review.docx"
    ReportBuilderAgent._write_pdf(pdf, sections)
    ReportBuilderAgent._write_docx(word, sections)
    assert sample in Document(word).paragraphs[1].text
    with pymupdf.open(str(pdf)) as doc:
        fonts = str(doc[0].get_fonts()).lower()
        assert "devanagari" in fonts and "telugu" in fonts, fonts
        assert "English" in doc[0].get_text()
