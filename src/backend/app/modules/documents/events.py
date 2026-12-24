from typing import ClassVar
from uuid import UUID

from app.shared.events import Event


class DocumentReceived(Event):
    event_type: ClassVar[str] = "documents.DocumentReceived"

    document_id: UUID
    file_key: str
    mime_type: str
    source: str


class DocumentDeleted(Event):
    """Every module removes its rows of the document; the file goes when no document uses it."""

    event_type: ClassVar[str] = "documents.DocumentDeleted"

    document_id: UUID
    file_key: str
