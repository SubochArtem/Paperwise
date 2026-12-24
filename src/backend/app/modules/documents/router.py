from fastapi import APIRouter

from app.modules.documents.features import (
    delete_document,
    get_document,
    get_document_file,
    list_documents,
    mailboxes,
    stream_document_statuses,
    upload_document,
)

router = APIRouter()
router.include_router(upload_document.router)
router.include_router(stream_document_statuses.router)
router.include_router(list_documents.router)
router.include_router(get_document.router)
router.include_router(get_document_file.router)
router.include_router(delete_document.router)
router.include_router(mailboxes.router)
