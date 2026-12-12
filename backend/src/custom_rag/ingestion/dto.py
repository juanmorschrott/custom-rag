from dataclasses import dataclass
from enum import StrEnum

from custom_rag.library.service import BookStatus


class ScanOutcome(StrEnum):
    INDEXED = "indexed"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True)
class PageText:
    page_number: int
    text: str


@dataclass(frozen=True, kw_only=True)
class TextChunk:
    ordinal: int
    page_start: int
    page_end: int
    text: str


@dataclass(frozen=True, kw_only=True)
class BookScanResult:
    filename: str
    status: BookStatus
    page_count: int
    chunk_count: int
    message: str
    outcome: ScanOutcome


@dataclass(frozen=True, kw_only=True)
class ScanReport:
    discovered: int
    ingested: int
    skipped: int
    failed: int
    books: list[BookScanResult]
