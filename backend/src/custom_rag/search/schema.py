from pydantic import BaseModel, field_validator

from custom_rag.shared.http import ApiModel


class SearchRequest(BaseModel):
    query: str

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must not be blank")
        return value


class SearchResultResponse(ApiModel):
    book_title: str
    chapter: str
    page_start: int
    page_end: int
    excerpt: str
    relevance: float | None


class SearchResponse(ApiModel):
    query: str
    answer: str
    results: list[SearchResultResponse]
