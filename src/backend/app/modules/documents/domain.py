import hashlib
from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from uuid import UUID

MAX_FILENAME_LENGTH = 255
DEFAULT_FILENAME = "document"
MAX_STATUS_REASON_LENGTH = 1000


class DocumentStatus(StrEnum):
    RECEIVED = "received"
    EXTRACTING = "extracting"
    VALIDATING = "validating"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPORTED = "exported"
    FAILED = "failed"


_S = DocumentStatus

# Forward skips are allowed because event delivery is unordered: when a later event overtakes an
# earlier one, the earlier one arrives afterwards and is ignored as stale.
ALLOWED_TRANSITIONS: dict[DocumentStatus, frozenset[DocumentStatus]] = {
    _S.RECEIVED: frozenset(
        {
            _S.EXTRACTING,
            _S.VALIDATING,
            _S.NEEDS_REVIEW,
            _S.APPROVED,
            _S.REJECTED,
            _S.EXPORTED,
            _S.FAILED,
        }
    ),
    _S.EXTRACTING: frozenset(
        {_S.VALIDATING, _S.NEEDS_REVIEW, _S.APPROVED, _S.REJECTED, _S.EXPORTED, _S.FAILED}
    ),
    _S.VALIDATING: frozenset({_S.NEEDS_REVIEW, _S.APPROVED, _S.REJECTED, _S.EXPORTED, _S.FAILED}),
    _S.NEEDS_REVIEW: frozenset({_S.APPROVED, _S.REJECTED, _S.EXPORTED}),
    _S.APPROVED: frozenset({_S.EXPORTED}),
    _S.REJECTED: frozenset(),
    _S.EXPORTED: frozenset(),
    _S.FAILED: frozenset(
        {_S.EXTRACTING, _S.VALIDATING, _S.NEEDS_REVIEW, _S.APPROVED, _S.REJECTED, _S.EXPORTED}
    ),
}


# The pipeline still writes rows for a document in these states, so deleting it then would leave
# rows behind.
_IN_PROCESSING = frozenset({_S.RECEIVED, _S.EXTRACTING, _S.VALIDATING})


def can_delete(status: DocumentStatus) -> bool:
    return status not in _IN_PROCESSING


def can_transition(from_status: DocumentStatus, to_status: DocumentStatus) -> bool:
    return to_status in ALLOWED_TRANSITIONS[from_status]


class DocumentSource(StrEnum):
    UPLOAD = "upload"
    EMAIL = "email"
    TELEGRAM = "telegram"
    API = "api"


def uploaded_via_api_by(source: str, source_ref: str | None) -> UUID | None:
    """The user whose API key sent the document; its id is kept as the source reference."""
    if source != DocumentSource.API or source_ref is None:
        return None
    try:
        return UUID(source_ref)
    except ValueError:
        return None


_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def detect_mime_type(data: bytes) -> str | None:
    """Detects the type from file content; client-supplied content types are not trusted."""
    for signature, mime_type in _SIGNATURES:
        if data.startswith(signature):
            return mime_type
    return None


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_key(sha256: str) -> str:
    return f"documents/{sha256[:2]}/{sha256}"


def clean_filename(filename: str | None) -> str:
    if not filename:
        return DEFAULT_FILENAME
    name = PureWindowsPath(PurePosixPath(filename).name).name.strip()
    name = "".join(char for char in name if char.isprintable())
    if len(name) > MAX_FILENAME_LENGTH:
        stem, dot, suffix = name.rpartition(".")
        if dot and len(suffix) < MAX_FILENAME_LENGTH // 2:
            name = stem[: MAX_FILENAME_LENGTH - len(suffix) - 1] + "." + suffix
        else:
            name = name[:MAX_FILENAME_LENGTH]
    return name or DEFAULT_FILENAME


MAX_SOURCE_REF_LENGTH = 500


def email_source_ref(sender: str, subject: str) -> str:
    return f"{sender}: {subject}".strip()[:MAX_SOURCE_REF_LENGTH]
