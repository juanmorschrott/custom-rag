from pathlib import Path

import pymupdf

from custom_rag.ingestion.dto import ChapterBoundary
from custom_rag.ingestion.service.pdf import PdfReader


def test_extracts_text_with_one_based_page_numbers(tmp_path: Path) -> None:
    pdf_path = tmp_path / "two-pages.pdf"
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "First page")
    document.new_page().insert_text((72, 72), "Second page")
    document.save(pdf_path)
    document.close()

    assert PdfReader.extract_pages(pdf_path) == [(1, "First page"), (2, "Second page")]


def test_derives_chapter_ranges_from_bookmarks(tmp_path: Path) -> None:
    pdf_path = tmp_path / "book.pdf"
    document = pymupdf.open()
    for _ in range(4):
        document.new_page()
    document.set_toc([[1, "Foundations", 2], [1, "Design", 3]])
    document.save(pdf_path)
    document.close()

    assert PdfReader.detect_chapters(pdf_path) == [
        ChapterBoundary(1, "Front matter", 1, 1),
        ChapterBoundary(2, "Foundations", 2, 2),
        ChapterBoundary(3, "Design", 3, 4),
    ]


def test_uses_unclassified_chapter_without_bookmarks(tmp_path: Path) -> None:
    pdf_path = tmp_path / "no-bookmarks.pdf"
    document = pymupdf.open()
    document.new_page()
    document.new_page()
    document.save(pdf_path)
    document.close()

    assert PdfReader.detect_chapters(pdf_path) == [ChapterBoundary(1, "Unclassified", 1, 2)]


def test_removes_null_bytes() -> None:
    assert PdfReader.sanitize_text("text before\x00 and after") == "text before and after"
