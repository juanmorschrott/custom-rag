from dataclasses import dataclass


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


def chunk_pages(
    pages: list[PageText], maximum_characters: int, overlap_characters: int
) -> list[TextChunk]:
    if maximum_characters < 1 or not 0 <= overlap_characters < maximum_characters:
        raise ValueError("Chunk size must be positive and overlap smaller than chunk size")

    chunks: list[TextChunk] = []
    for page in pages:
        text = " ".join(page.text.split())
        start = 0

        while start < len(text):
            end = _chunk_end(text, start, maximum_characters)
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append(
                    TextChunk(len(chunks), page.page_number, page.page_number, chunk_text)
                )
            if end == len(text):
                break
            start = _next_start(text, start, end, overlap_characters)

    return chunks


def _chunk_end(text: str, start: int, maximum_characters: int) -> int:
    end = min(start + maximum_characters, len(text))
    if end == len(text):
        return end
    boundary = text.rfind(" ", start, end + 1)
    return boundary if boundary > start else end


def _next_start(text: str, start: int, end: int, overlap_characters: int) -> int:
    next_start = max(end - overlap_characters, start + 1)
    while next_start < len(text) and text[next_start] == " ":
        next_start += 1
    return next_start
