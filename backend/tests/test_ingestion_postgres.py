import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select

from custom_rag.ingestion.dto import IndexChapter, IndexChunk
from custom_rag.ingestion.models import Book, BookChunk, BookStatus, Chapter
from custom_rag.ingestion.service import IndexService


@pytest.mark.skipif(
    not os.environ.get("CUSTOM_RAG_TEST_POSTGRES_URL"),
    reason="Set CUSTOM_RAG_TEST_POSTGRES_URL to a PostgreSQL database with pgvector",
)
def test_index_replacement_and_retrieval_are_atomic() -> None:
    url = os.environ["CUSTOM_RAG_TEST_POSTGRES_URL"]
    schema = f"custom_rag_test_{uuid4().hex}"
    admin_engine = create_engine(url)
    test_engine = create_engine(url, connect_args={"options": f"-csearch_path={schema},public"})
    schema_created = False
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        schema_created = True
        SQLModel.metadata.create_all(
            test_engine,
            tables=[Book.__table__, Chapter.__table__, BookChunk.__table__],
            checkfirst=False,
        )
        with test_engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE vector_store "
                    "(id UUID PRIMARY KEY, content TEXT, metadata JSON, embedding vector(3))"
                )
            )
            table_schemas = connection.execute(
                text("SELECT tablename, schemaname FROM pg_tables WHERE schemaname = :schema"),
                {"schema": schema},
            ).all()
            assert {row.tablename for row in table_schemas} == {
                "books",
                "chapters",
                "book_chunks",
                "vector_store",
            }

        repository = IndexService(test_engine)
        book_id, already_indexed = repository.start_indexing("Book", "book.pdf", "a" * 64)
        assert not already_indexed
        chapters = [IndexChapter(1, "Original chapter", 1, 1)]
        chunks = [IndexChunk(0, 1, 1, "Original", "Original", [1.0, 0.0, 0.0])]
        repository.replace_index(book_id, chapters, chunks)

        passages = repository.find_passages([1.0, 0.0, 0.0], 0.25, 5)
        assert len(passages) == 1
        assert (passages[0].book_title, passages[0].chapter, passages[0].page_start) == (
            "Book",
            "Original chapter",
            1,
        )
        assert passages[0].excerpt == "Original"
        assert repository.start_indexing("Book", "book.pdf", "a" * 64) == (book_id, True)

        duplicate_chunks = [
            IndexChunk(0, 1, 1, "Replacement", "Replacement", [1.0, 0.0, 0.0]),
            IndexChunk(0, 1, 1, "Duplicate", "Duplicate", [0.0, 1.0, 0.0]),
        ]
        with pytest.raises(IntegrityError):
            repository.replace_index(
                book_id, [IndexChapter(1, "Replacement chapter", 1, 1)], duplicate_chunks
            )

        with Session(test_engine) as session:
            assert session.get(Book, book_id).status == BookStatus.INDEXED
            assert session.exec(select(Chapter.title)).all() == ["Original chapter"]
            assert session.exec(select(BookChunk.content)).all() == ["Original"]
        assert repository.find_passages([1.0, 0.0, 0.0], 0.25, 5) == passages

        with pytest.raises(DataError):
            repository.replace_index(
                book_id,
                [IndexChapter(1, "Invalid chapter", 1, 1)],
                [IndexChunk(0, 1, 1, "Invalid", "Invalid", [1.0, 0.0])],
            )
        with Session(test_engine) as session:
            assert session.exec(select(Chapter.title)).all() == ["Original chapter"]
            assert session.exec(select(BookChunk.content)).all() == ["Original"]
        assert repository.find_passages([1.0, 0.0, 0.0], 0.25, 5) == passages

        other_id, _ = repository.start_indexing("Other book", "other.pdf", "b" * 64)
        repository.replace_index(
            other_id,
            [IndexChapter(1, "Other chapter", 1, 2)],
            [
                IndexChunk(0, 1, 1, "Relevant", "Relevant", [0.8, 0.6, 0.0]),
                IndexChunk(1, 2, 2, "Irrelevant", "Irrelevant", [0.0, 1.0, 0.0]),
            ],
        )
        results = repository.find_passages([1.0, 0.0, 0.0], 0.25, 5)
        assert [result.excerpt for result in results] == ["Original", "Relevant"]
        assert results[1].relevance == pytest.approx(0.8)
        assert len(repository.find_passages([1.0, 0.0, 0.0], 0.25, 1)) == 1

        repository.replace_index(
            book_id,
            [IndexChapter(1, "Updated chapter", 1, 1)],
            [IndexChunk(0, 1, 1, "Updated", "Updated", [1.0, 0.0, 0.0])],
        )
        results = repository.find_passages([1.0, 0.0, 0.0], 0.25, 5)
        assert [result.excerpt for result in results] == ["Updated", "Relevant"]
        assert results[0].chapter == "Updated chapter"
    finally:
        test_engine.dispose()
        if schema_created:
            with admin_engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()
