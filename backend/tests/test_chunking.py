import pytest

from custom_rag.ingestion.dto import PageText
from custom_rag.ingestion.service.chunking import TextChunker


def test_splits_text_with_overlap_and_page_metadata() -> None:
    chunks = TextChunker.chunk_pages([PageText(4, "abcdefghijklmnopqrst")], 10, 3)

    assert [chunk.text for chunk in chunks] == ["abcdefghij", "hijklmnopq", "opqrst"]
    assert [chunk.ordinal for chunk in chunks] == [0, 1, 2]
    assert all((chunk.page_start, chunk.page_end) == (4, 4) for chunk in chunks)


def test_normalizes_whitespace_and_skips_blank_pages() -> None:
    chunks = TextChunker.chunk_pages(
        [PageText(1, " \n\t "), PageText(2, "Useful \n text")],
        20,
        2,
    )

    assert [(chunk.page_start, chunk.text) for chunk in chunks] == [(2, "Useful text")]


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (10, -1), (10, 10)])
def test_rejects_invalid_chunk_configuration(size: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="Chunk size"):
        TextChunker.chunk_pages([], size, overlap)
