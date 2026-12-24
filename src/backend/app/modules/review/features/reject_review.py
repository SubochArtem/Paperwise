from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func

from app.modules.documents import public as documents
from app.modules.review.dependencies import ReviewerDep
from app.modules.review.domain import MAX_REJECTION_REASON_LENGTH, ReviewStatus
from app.modules.review.events import DocumentRejected
from app.modules.review.queries import get_visible_task, review_detail
from app.modules.review.schemas import ReviewDetail
from app.shared.db import SessionDep
from app.shared.outbox import publish

router = APIRouter(tags=["review"])
logger = structlog.get_logger(__name__)


class RejectRequest(BaseModel):
    reason: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_REJECTION_REASON_LENGTH
        ),
    ]


@router.post(
    "/reviews/{review_id:uuid}/reject",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Review not found"},
        status.HTTP_409_CONFLICT: {"description": "Review is already completed"},
    },
)
async def reject_review(
    review_id: UUID, body: RejectRequest, session: SessionDep, reviewer: ReviewerDep
) -> ReviewDetail:
    task = await get_visible_task(session, reviewer, review_id, lock=True)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    if task.status != ReviewStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Review is already completed")
    # The document may have been deleted after the task was loaded.
    if await documents.lock_document(session, task.document_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")

    task.status = ReviewStatus.REJECTED
    task.completed_by = str(reviewer.id)
    task.completed_at = func.now()
    task.rejection_reason = body.reason
    publish(
        session,
        DocumentRejected(
            document_id=task.document_id,
            review_task_id=task.id,
            rejected_by=str(reviewer.id),
            reason=body.reason,
        ),
    )
    await session.flush()
    await session.refresh(task)
    logger.info("review_rejected", review_task_id=str(task.id), document_id=str(task.document_id))
    detail = await review_detail(session, task)
    await session.commit()
    return detail
