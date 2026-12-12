from datetime import datetime
from uuid import UUID

from custom_rag.library.models import BookStatus
from custom_rag.shared.http import ApiModel


class BookSummaryResponse(ApiModel):
    id: UUID
    title: str
    source_filename: str
    status: BookStatus
    created_at: datetime
