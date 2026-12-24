"""Imports every module's ORM models so Alembic autogenerate sees the full metadata."""

from app.modules.analytics import models as _analytics  # noqa: F401
from app.modules.billing import models as _billing  # noqa: F401
from app.modules.contracts import models as _contracts  # noqa: F401
from app.modules.counterparties import models as _counterparties  # noqa: F401
from app.modules.documents import models as _documents  # noqa: F401
from app.modules.evals import models as _evals  # noqa: F401
from app.modules.export import models as _export  # noqa: F401
from app.modules.extraction import models as _extraction  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.notifications import models as _notifications  # noqa: F401
from app.modules.review import models as _review  # noqa: F401
from app.modules.validation import models as _validation  # noqa: F401
from app.shared import outbox as _outbox  # noqa: F401
from app.shared.db import Base

__all__ = ["Base"]
