from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class ChapterBoundary:
    chapter_number: int
    title: str
    page_start: int
    page_end: int


@dataclass(frozen=True, kw_only=True)
class IndexChunk:
    ordinal: int
    page_start: int
    page_end: int
    content: str
    embedding: list[float]


@dataclass(frozen=True, kw_only=True)
class Passage:
    book_title: str
    chapter: str
    page_start: int
    page_end: int
    excerpt: str
    relevance: float | None
