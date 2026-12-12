import pytest

from custom_rag.ingestion.dto import PageText
from custom_rag.ingestion.service.chunking import chunk_pages
from custom_rag.library.service import ChapterBoundary


def test_splits_text_with_overlap_and_page_metadata() -> None:
    chunks = chunk_pages([PageText(4, "abcdefghijklmnopqrst")], 10, 3)

    assert [chunk.text for chunk in chunks] == ["abcdefghij", "hijklmnopq", "opqrst"]
    assert [chunk.ordinal for chunk in chunks] == [0, 1, 2]
    assert all((chunk.page_start, chunk.page_end) == (4, 4) for chunk in chunks)


def test_preserves_paragraphs_and_code_indentation_while_skipping_blank_pages() -> None:
    code_page = (
        "Intro   paragraph.\r\n\r\n\r\n"
        "def allocate(batch, line):\n"
        "    batch.allocate(line)   \n"
        "    return batch.available_quantity\n"
    )
    chunks = chunk_pages([PageText(1, " \n\t "), PageText(2, code_page)], 300, 20)

    assert len(chunks) == 1
    assert (chunks[0].page_start, chunks[0].page_end) == (2, 2)
    assert chunks[0].text == (
        "Intro paragraph.\n\n"
        "def allocate(batch, line):\n"
        "    batch.allocate(line)\n"
        "    return batch.available_quantity"
    )


def test_chunks_cross_page_boundaries_and_track_page_ranges() -> None:
    pages = [
        PageText(1, "First page ends mid sentence with"),
        PageText(2, "continuation on page two.\n\nSecond paragraph on page two."),
        PageText(3, "Third page adds more details about distributed locks."),
    ]

    chunks = chunk_pages(pages, 75, 15)

    assert len(chunks) >= 2
    assert chunks[0].page_start == 1
    assert chunks[0].page_end == 2
    assert "with\ncontinuation on page two." in chunks[0].text
    assert chunks[-1].page_end == 3
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))


def test_respects_chapter_boundaries_while_crossing_pages_within_a_chapter() -> None:
    pages = [
        PageText(1, "Chapter one starts here."),
        PageText(2, "Chapter one continues on page two."),
        PageText(3, "Chapter two begins on page three."),
        PageText(4, "Chapter two finishes on page four."),
    ]
    chapters = [
        ChapterBoundary(chapter_number=1, title="Foundations", page_start=1, page_end=2),
        ChapterBoundary(chapter_number=2, title="Patterns", page_start=3, page_end=4),
    ]

    chunks = chunk_pages(pages, 200, 20, chapters=chapters)

    assert len(chunks) == 2
    assert (chunks[0].page_start, chunks[0].page_end) == (1, 2)
    assert chunks[0].text == "Chapter one starts here.\n\nChapter one continues on page two."
    assert (chunks[1].page_start, chunks[1].page_end) == (3, 4)
    assert (
        chunks[1].text == "Chapter two begins on page three.\n\nChapter two finishes on page four."
    )


def test_prefers_paragraph_boundary_and_avoids_mid_word_overlap_start() -> None:
    text = (
        "First paragraph explains transactional outbox.\n\n"
        "Second paragraph discusses idempotent consumers.\n\n"
        "Third paragraph covers visibility timeouts."
    )

    chunks = chunk_pages([PageText(10, text)], 100, 25)

    assert len(chunks) == 2
    assert chunks[0].text == (
        "First paragraph explains transactional outbox.\n\n"
        "Second paragraph discusses idempotent consumers."
    )
    assert chunks[1].text.startswith("idempotent consumers.") or chunks[1].text.startswith(
        "consumers."
    )
    assert "Third paragraph covers visibility timeouts." in chunks[1].text


def test_preserves_leading_indentation_when_overlap_lands_on_indented_code() -> None:
    code = (
        "def allocate(self, line):\n"
        "    if self.can_allocate(line):\n"
        "        self._allocations.add(line)\n"
        "    return self.available_quantity"
    )

    chunks = chunk_pages([PageText(1, code)], 65, 30)

    assert len(chunks) >= 2
    assert chunks[1].text.startswith("    if self.can_allocate(line):")


def test_handles_zero_overlap_without_dropping_content() -> None:
    chunks = chunk_pages([PageText(1, "alpha beta gamma delta")], 10, 0)

    assert [chunk.text for chunk in chunks] == ["alpha beta", "gamma", "delta"]


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (10, -1), (10, 10)])
def test_rejects_invalid_chunk_configuration(size: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="Chunk size"):
        chunk_pages([], size, overlap)
