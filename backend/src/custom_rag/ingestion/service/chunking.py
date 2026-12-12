import re
from bisect import bisect_left, bisect_right
from collections.abc import Sequence

from custom_rag.ingestion.dto import PageText, TextChunk
from custom_rag.library.service import ChapterBoundary

_SENTENCE_END = re.compile(r"[.!?](?:[\"'”’\)\]]*)(?=\s)")
_INTERNAL_SPACES = re.compile(r"(?<=\S)[ \t]{2,}")
_EXCESS_BLANK_LINES = re.compile(r"\n{3,}")
_PAGE_PARAGRAPH_END = (".", "!", "?", ":", '"', "”", "’", ")", "]", "}")


def chunk_pages(
    pages: Sequence[PageText],
    maximum_characters: int,
    overlap_characters: int,
    chapters: Sequence[ChapterBoundary] | None = None,
) -> list[TextChunk]:
    if maximum_characters < 1 or not 0 <= overlap_characters < maximum_characters:
        raise ValueError("Chunk size must be positive and overlap smaller than chunk size")

    chunks: list[TextChunk] = []
    for group in _group_pages_by_chapter(pages, chapters):
        combined, spans = _join_pages(group)
        if not combined:
            continue
        span_starts = [span_start for span_start, _, _ in spans]
        span_ends = [span_end for _, span_end, _ in spans]

        start = 0
        while start < len(combined):
            end = _chunk_end(combined, start, maximum_characters, overlap_characters)
            trimmed_start, trimmed_end = _trim_slice(combined, start, end)
            if trimmed_start < trimmed_end:
                page_start, page_end = _page_range(
                    spans, span_starts, span_ends, trimmed_start, trimmed_end
                )
                chunks.append(
                    TextChunk(
                        ordinal=len(chunks),
                        page_start=page_start,
                        page_end=page_end,
                        text=combined[trimmed_start:trimmed_end],
                    )
                )
            if end == len(combined):
                break
            start = _next_start(combined, start, end, overlap_characters)
    return chunks


def _group_pages_by_chapter(
    pages: Sequence[PageText], chapters: Sequence[ChapterBoundary] | None
) -> list[list[PageText]]:
    """Group pages per chapter so chunks flow across pages without mixing unrelated chapters."""
    if not pages:
        return []
    if not chapters:
        return [list(pages)]

    buckets: list[list[PageText]] = [[] for _ in chapters]
    for page in pages:
        chapter_index = next(
            (
                index
                for index, chapter in enumerate(chapters)
                if chapter.page_start <= page.page_number <= chapter.page_end
            ),
            0,
        )
        buckets[chapter_index].append(page)
    return [bucket for bucket in buckets if bucket]


def _normalize_page_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [
        _INTERNAL_SPACES.sub(" ", line.rstrip(" \t\f\v")) if line.strip() else ""
        for line in text.split("\n")
    ]
    normalized = _EXCESS_BLANK_LINES.sub("\n\n", "\n".join(lines)).strip("\n")
    return normalized if normalized.strip() else ""


def _join_pages(pages: Sequence[PageText]) -> tuple[str, list[tuple[int, int, int]]]:
    parts: list[str] = []
    spans: list[tuple[int, int, int]] = []
    cursor = 0
    previous_text = ""

    for page in pages:
        normalized = _normalize_page_text(page.text)
        if not normalized:
            continue
        if parts:
            separator = "\n\n" if previous_text.endswith(_PAGE_PARAGRAPH_END) else "\n"
            parts.append(separator)
            cursor += len(separator)
        start = cursor
        parts.append(normalized)
        cursor += len(normalized)
        spans.append((start, cursor, page.page_number))
        previous_text = normalized

    return "".join(parts), spans


def _trim_slice(text: str, start: int, end: int) -> tuple[int, int]:
    trimmed_start = start
    trimmed_end = end
    at_line_start = trimmed_start == 0 or text[trimmed_start - 1] == "\n"
    if at_line_start:
        while trimmed_start < trimmed_end and text[trimmed_start] == "\n":
            trimmed_start += 1
    else:
        while trimmed_start < trimmed_end and text[trimmed_start].isspace():
            trimmed_start += 1
    while trimmed_end > trimmed_start and text[trimmed_end - 1].isspace():
        trimmed_end -= 1
    return trimmed_start, trimmed_end


def _page_range(
    spans: list[tuple[int, int, int]],
    span_starts: list[int],
    span_ends: list[int],
    start: int,
    end: int,
) -> tuple[int, int]:
    first_index = bisect_right(span_ends, start)
    last_index = bisect_left(span_starts, end) - 1
    first_index = min(max(first_index, 0), len(spans) - 1)
    last_index = min(max(last_index, first_index), len(spans) - 1)
    return spans[first_index][2], spans[last_index][2]


def _chunk_end(text: str, start: int, maximum_characters: int, overlap_characters: int) -> int:
    limit = min(start + maximum_characters, len(text))
    if limit == len(text):
        return limit

    min_structural = start + max(maximum_characters // 2, overlap_characters + 1)
    if min_structural < limit:
        paragraph_break = text.rfind("\n\n", min_structural, limit + 2)
        if paragraph_break >= min_structural and paragraph_break <= limit:
            return paragraph_break

        line_break = text.rfind("\n", min_structural, limit + 1)
        if line_break >= min_structural:
            return line_break

        sentence_end = _last_sentence_end(text, min_structural, limit)
        if sentence_end is not None:
            return sentence_end

    word_break = max(
        text.rfind(" ", start, limit + 1),
        text.rfind("\n", start, limit + 1),
        text.rfind("\t", start, limit + 1),
    )
    return word_break if word_break > start else limit


def _last_sentence_end(text: str, min_pos: int, limit: int) -> int | None:
    window = text[min_pos : limit + 1]
    last_end: int | None = None
    for match in _SENTENCE_END.finditer(window):
        candidate = min_pos + match.end()
        if candidate <= limit:
            last_end = candidate
    return last_end


def _first_whitespace(text: str, start: int, end: int) -> int | None:
    for index in range(start, end):
        if text[index].isspace():
            return index
    return None


def _advance_to_clean_start(text: str, pos: int, min_pos: int) -> int:
    line_start = text.rfind("\n", 0, pos) + 1
    if line_start >= min_pos and not text[line_start:pos].strip():
        pos = line_start

    if pos > 0 and text[pos - 1] != "\n":
        while pos < len(text) and text[pos] in " \t\f\v":
            pos += 1

    while pos < len(text):
        if text[pos] == "\n":
            pos += 1
            continue
        line_end = text.find("\n", pos)
        if line_end == -1:
            break
        if not text[pos:line_end].strip():
            pos = line_end + 1
            continue
        break
    return pos


def _next_start(text: str, start: int, end: int, overlap_characters: int) -> int:
    if overlap_characters == 0:
        next_start = _advance_to_clean_start(text, end, start + 1)
    else:
        target = max(end - overlap_characters, start + 1)
        next_start = target
        if target > start and not text[target - 1].isspace() and not text[target].isspace():
            boundary = _first_whitespace(text, target, end)
            if boundary is not None:
                next_start = boundary
        next_start = _advance_to_clean_start(text, next_start, start + 1)

    if next_start <= start:
        return min(end, start + 1)
    if overlap_characters > 0 and next_start >= end:
        fallback = _advance_to_clean_start(text, end, start + 1)
        return fallback if fallback > start else min(end, start + 1)
    return next_start
