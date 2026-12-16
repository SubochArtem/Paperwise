from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select

from app.modules.documents import public as documents
from app.modules.extraction.events import ExtractionStarted
from app.modules.extraction.models import Extraction
from app.modules.identity.public import CurrentUserDep
from app.shared.config import SettingsDep
from app.shared.db import SessionDep
from app.shared.outbox import publish

router = APIRouter(tags=["extraction"])

NOT_FAILED = "Only failed documents can be rerun"
RERUN_LIMIT_REACHED = "rerun_limit_reached"


@router.post(
    "/documents/{document_id:uuid}/extraction/rerun",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Document not found"},
        status.HTTP_409_CONFLICT: {
            "description": "The document has not failed, or its extraction attempts are used up"
        },
    },
)
async def rerun_extraction(
    document_id: UUID, session: SessionDep, settings: SettingsDep, user: CurrentUserDep
) -> Response:
    document = await documents.get_visible_document(session, user, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if document.status != documents.DocumentStatus.FAILED:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_FAILED)
    attempts = await session.scalar(
        select(func.count()).where(Extraction.document_id == document_id)
    )
    if (attempts or 0) >= settings.extraction_max_attempts:
        raise HTTPException(status.HTTP_409_CONFLICT, RERUN_LIMIT_REACHED)
    if not await documents.start_rerun(session, document_id):
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_FAILED)
    publish(
        session,
        ExtractionStarted(
            document_id=document.id, file_key=document.file_key, mime_type=document.mime_type
        ),
    )
    await session.commit()
    return Response(status_code=status.HTTP_202_ACCEPTED)
