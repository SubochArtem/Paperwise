from uuid import uuid7

import pytest

from app.modules.documents import domain


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"%PDF-1.7\n...", "application/pdf"),
        (b"\x89PNG\r\n\x1a\n\x00\x00", "image/png"),
        (b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg"),
        (b"PK\x03\x04", None),
        (b"<html>", None),
        (b"", None),
    ],
)
def test_detect_mime_type(data: bytes, expected: str | None) -> None:
    assert domain.detect_mime_type(data) == expected


def test_file_key_is_content_addressed() -> None:
    sha256 = domain.file_hash(b"invoice")

    assert len(sha256) == 64
    assert domain.file_key(sha256) == f"documents/{sha256[:2]}/{sha256}"


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("invoice.pdf", "invoice.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\scan 01.jpg", "scan 01.jpg"),
        ("  bad\x00name\n.pdf ", "badname.pdf"),
        ("", "document"),
        (None, "document"),
        ("dir/", "dir"),
    ],
)
def test_clean_filename(filename: str | None, expected: str) -> None:
    assert domain.clean_filename(filename) == expected


def test_clean_filename_truncates_and_keeps_extension() -> None:
    name = domain.clean_filename("a" * 300 + ".pdf")

    assert len(name) == domain.MAX_FILENAME_LENGTH
    assert name.endswith(".pdf")


S = domain.DocumentStatus


def test_every_status_has_transitions() -> None:
    assert set(domain.ALLOWED_TRANSITIONS) == set(S)


@pytest.mark.parametrize(
    ("from_status", "to_status"),
    [
        (S.RECEIVED, S.EXTRACTING),
        (S.EXTRACTING, S.VALIDATING),
        (S.VALIDATING, S.NEEDS_REVIEW),
        (S.VALIDATING, S.APPROVED),
        (S.NEEDS_REVIEW, S.APPROVED),
        (S.NEEDS_REVIEW, S.REJECTED),
        (S.APPROVED, S.EXPORTED),
        (S.EXTRACTING, S.FAILED),
        (S.FAILED, S.EXTRACTING),
        (S.RECEIVED, S.NEEDS_REVIEW),
        (S.EXTRACTING, S.EXPORTED),
    ],
)
def test_allowed_transitions(from_status: S, to_status: S) -> None:
    assert domain.can_transition(from_status, to_status)


@pytest.mark.parametrize(
    ("from_status", "to_status"),
    [
        (S.RECEIVED, S.RECEIVED),
        (S.VALIDATING, S.EXTRACTING),
        (S.NEEDS_REVIEW, S.VALIDATING),
        (S.APPROVED, S.NEEDS_REVIEW),
        (S.APPROVED, S.REJECTED),
        (S.APPROVED, S.FAILED),
        (S.NEEDS_REVIEW, S.FAILED),
        (S.REJECTED, S.APPROVED),
        (S.REJECTED, S.EXPORTED),
        (S.EXPORTED, S.APPROVED),
        (S.FAILED, S.RECEIVED),
    ],
)
def test_forbidden_transitions(from_status: S, to_status: S) -> None:
    assert not domain.can_transition(from_status, to_status)


@pytest.mark.parametrize("status", list(S))
def test_no_transition_back_to_received(status: S) -> None:
    assert not domain.can_transition(status, S.RECEIVED)


def test_api_uploader_is_read_from_the_source_reference() -> None:
    user_id = uuid7()

    assert domain.uploaded_via_api_by("api", str(user_id)) == user_id
    assert domain.uploaded_via_api_by("api", None) is None
    assert domain.uploaded_via_api_by("api", "garbage") is None
    assert domain.uploaded_via_api_by("telegram", str(user_id)) is None
