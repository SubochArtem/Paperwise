from fastapi import APIRouter

from app.modules.notifications.features import (
    create_link_code,
    get_telegram_status,
    unlink_telegram,
    update_telegram_preferences,
)

# Every user links their own chat, demo users included.
router = APIRouter()
router.include_router(get_telegram_status.router)
router.include_router(create_link_code.router)
router.include_router(unlink_telegram.router)
router.include_router(update_telegram_preferences.router)
