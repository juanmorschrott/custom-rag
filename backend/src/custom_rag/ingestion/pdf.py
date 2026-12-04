import logging
from dataclasses import dataclass
from pathlib import Path

import pymupdf

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChapterBoundary:
    chapter_number: int
    title: str
    page_start: int
    page_end: int


def sanitize_text(text: str) -> str:
    return text.replace("\x00", "").strip()


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    with pymupdf.open(pdf_path) as document:
        return [
            (page_number, sanitize_text(page.get_text(sort=True)))
            for page_number, page in enumerate(document, start=1)
        ]


def detect_chapters(pdf_path: Path) -> list[ChapterBoundary]:
    with pymupdf.open(pdf_path) as document:
        page_count = len(document)
        bookmarks_by_page: dict[int, str] = {}
        parent_titles: list[str] = []

        for bookmark in document.get_toc():
            level, raw_title, page_number = bookmark[:3]
            title = sanitize_text(raw_title)
            if not title:
                continue
            parent_titles = parent_titles[: max(level - 1, 0)]
            parent_titles.append(title)
            if 1 <= page_number <= page_count:
                bookmarks_by_page[page_number] = " / ".join(parent_titles)

    if not bookmarks_by_page:
        return [ChapterBoundary(1, "Unclassified", 1, page_count)]

    bookmarks = sorted(bookmarks_by_page.items())
    chapters: list[ChapterBoundary] = []
    first_bookmark_page = bookmarks[0][0]
    if first_bookmark_page > 1:
        chapters.append(ChapterBoundary(1, "Front matter", 1, first_bookmark_page - 1))

    for index, (page_start, title) in enumerate(bookmarks):
        page_end = bookmarks[index + 1][0] - 1 if index + 1 < len(bookmarks) else page_count
        chapters.append(ChapterBoundary(len(chapters) + 1, title, page_start, page_end))
    return chapters
