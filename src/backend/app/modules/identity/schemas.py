from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.modules.identity.domain import Role, has_document_quota
from app.modules.identity.models import User


class CurrentUser(BaseModel):
    id: UUID
    email: str
    role: Role

    @classmethod
    def from_model(cls, user: User) -> CurrentUser:
        return cls(id=user.id, email=user.email, role=Role(user.role))


class DocumentQuota(BaseModel):
    limit: int
    used: int
    remaining: int

    @classmethod
    def build(cls, user: User, limit: int) -> DocumentQuota | None:
        if not has_document_quota(Role(user.role)):
            return None
        used = user.documents_uploaded
        return cls(limit=limit, used=used, remaining=max(limit - used, 0))


class Me(CurrentUser):
    # Null for users without a limit.
    document_quota: DocumentQuota | None

    @classmethod
    def build(cls, user: User, quota_limit: int) -> Me:
        return cls(
            **CurrentUser.from_model(user).model_dump(),
            document_quota=DocumentQuota.build(user, quota_limit),
        )


class ApiKeyInfo(BaseModel):
    id: UUID
    name: str
    hint: str
    created_at: datetime
    last_used_at: datetime | None
