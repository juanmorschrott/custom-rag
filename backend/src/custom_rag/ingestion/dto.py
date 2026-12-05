from dataclasses import dataclass
from enum import StrEnum

from custom_rag.ingestion.models import BookStatus


class ScanOutcome(StrEnum):
    INDEXED = "indexed"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True)
class PageText:
    page_number: int
    text: str


@dataclass(frozen=True)
class TextChunk:
    ordinal: int
    page_start: int
    page_end: int
    text: str


@dataclass(frozen=True)
class ChapterBoundary:
    chapter_number: int
    title: str
    page_start: int
    page_end: int


@dataclass(frozen=True)
class IndexChapter:
    chapter_number: int
    title: str
    page_start: int
    page_end: int


@dataclass(frozen=True)
class IndexChunk:
    ordinal: int
    page_start: int
    page_end: int
    text: str
    embedding_text: str
    embedding: list[float]


@dataclass(frozen=True)
class Passage:
    book_title: str
    chapter: str
    page_start: int
    page_end: int
    excerpt: str
    relevance: float | None


@dataclass(frozen=True)
class BookScanResult:
    filename: str
    status: BookStatus
    page_count: int
    chunk_count: int
    message: str
    outcome: ScanOutcome


@dataclass(frozen=True)
class ScanReport:
    discovered: int
    ingested: int
    skipped: int
    failed: int
    books: list[BookScanResult]
