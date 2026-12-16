import re
from uuid import uuid7

from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.config import Settings

DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)
STAFF_ONLY_PREFIXES = (
    "/api/export",
    "/api/mailboxes",
    "/api/evals",
    "/api/extraction/settings",
)


async def test_demo_users_are_kept_out_of_admin_routes() -> None:
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[current_user] = lambda: DEMO
    paths = app.openapi()["paths"]
    operations = {(method.upper(), path) for path, item in paths.items() for method in item}
    staff_only = {
        (method.upper(), path)
        for path, item in paths.items()
        for method, operation in item.items()
        if "403" in operation["responses"]
        and operation["responses"]["403"]["description"] == "Not available to demo users"
    }

    assert staff_only == {op for op in operations if op[1].startswith(STAFF_ONLY_PREFIXES)}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for method, path in staff_only:
            url = re.sub(r"\{[^}]+\}", str(uuid7()), path)
            response = await client.request(method, url)
            assert response.status_code == 403, (method, path)
