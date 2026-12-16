from fastapi import APIRouter

from app.modules.identity.features import (
    create_api_key,
    get_me,
    get_quota,
    google_sign_in,
    list_api_keys,
    login,
    logout,
    revoke_api_key,
)

router = APIRouter()
router.include_router(login.router)
router.include_router(logout.router)
router.include_router(get_me.router)
router.include_router(get_quota.router)
router.include_router(google_sign_in.router)
router.include_router(list_api_keys.router)
router.include_router(create_api_key.router)
router.include_router(revoke_api_key.router)
