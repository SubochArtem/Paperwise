from fastapi import APIRouter

from app.modules.export.features import (
    create_export_target,
    delete_export_target,
    download_approved,
    get_google_sheets_account,
    list_export_targets,
    list_exports,
    retry_export,
    update_export_target,
)

# Scoped by owner: staff manage the organization's targets, a demo user their own sheet.
router = APIRouter()
router.include_router(list_export_targets.router)
router.include_router(get_google_sheets_account.router)
router.include_router(create_export_target.router)
router.include_router(update_export_target.router)
router.include_router(delete_export_target.router)
router.include_router(download_approved.router)
router.include_router(list_exports.router)
router.include_router(retry_export.router)
