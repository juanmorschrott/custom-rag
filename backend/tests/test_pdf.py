from pathlib import Path

import pymupdf

from custom_rag.ingestion.service.pdf import detect_chapters, extract_pages, sanitize_text
from custom_rag.library.service import ChapterBoundary


def test_extracts_text_with_one_based_page_numbers(tmp_path: Path) -> None:
    pdf_path = tmp_path / "two-pages.pdf"
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "First page")
    document.new_page().insert_text((72, 72), "Second page")
    document.save(pdf_path)
    document.close()

    assert extract_pages(pdf_path) == [(1, "First page"), (2, "Second page")]


def test_derives_chapter_ranges_from_bookmarks(tmp_path: Path) -> None:
    pdf_path = tmp_path / "book.pdf"
    document = pymupdf.open()
    for _ in range(4):
        document.new_page()
    document.set_toc([[1, "Foundations", 2], [1, "Design", 3]])
    document.save(pdf_path)
    document.close()

    assert detect_chapters(pdf_path) == [
        ChapterBoundary(chapter_number=1, title="Front matter", page_start=1, page_end=1),
        ChapterBoundary(chapter_number=2, title="Foundations", page_start=2, page_end=2),
        ChapterBoundary(chapter_number=3, title="Design", page_start=3, page_end=4),
    ]


def test_uses_unclassified_chapter_without_bookmarks(tmp_path: Path) -> None:
    pdf_path = tmp_path / "no-bookmarks.pdf"
    document = pymupdf.open()
    document.new_page()
    document.new_page()
    document.save(pdf_path)
    document.close()

    assert detect_chapters(pdf_path) == [
        ChapterBoundary(chapter_number=1, title="Unclassified", page_start=1, page_end=2)
    ]


def test_removes_null_bytes() -> None:
    assert sanitize_text("text before\x00 and after") == "text before and after"
