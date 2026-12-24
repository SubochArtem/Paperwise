import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.public import CurrentUser, Role, current_user
from app.modules.review.events import DocumentApproved, DocumentRejected
from app.modules.review.features.route_document import route_document
from app.modules.review.models import ApprovedDocument, ReviewTask
from app.modules.review.public import get_approved_document
from app.modules.review.router import router
from app.modules.validation.events import ValidationCompleted
from app.shared.db import get_session
from app.shared.events import Event
from app.shared.outbox import OutboxMessage

REVIEWER = CurrentUser(id=uuid7(), email="reviewer@example.com", role=Role.REVIEWER)
INVOICE: dict[str, Any] = {
    "number": "INV-42",
    "issue_date": "2026-11-30",
    "currency": "RUB",
    "supplier": {"name": "ООО Ромашка", "tax_id": "7707083893"},
    "lines": [{"description": "Paper", "quantity": "2", "gross_amount": "240.00"}],
    "gross_total": "240.00",
}


class FakeCounterpartyAccess:
    def __init__(self) -> None:
        self.visible: set[tuple[UUID, UUID]] = set()

    async def __call__(
        self, session: AsyncSession, user: CurrentUser, counterparty_id: UUID
    ) -> bool:
        return (user.id, counterparty_id) in self.visible


@asynccontextmanager
async def client_for(
    session: AsyncSession, user: CurrentUser, access: FakeCounterpartyAccess | None = None
) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.counterparty_access = access or FakeCounterpartyAccess()

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    async with client_for(session, REVIEWER) as client:
        yield client


# Raw SQL: review may not import the documents or extraction modules' models.
async def pending_review(
    session: AsyncSession,
    *,
    data: dict[str, Any] = INVOICE,
    filename: str = "invoice.pdf",
    owner_id: UUID | None = None,
) -> ReviewTask:
    document_id, extraction_id = uuid7(), uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents"
            " (id, owner_id, file_key, file_hash, filename, mime_type, size_bytes, source, status)"
            " VALUES (:id, :owner_id, :key, :hash, :filename, 'application/pdf', 1, 'upload',"
            " 'needs_review')"
        ),
        {
            "id": document_id,
            "owner_id": owner_id,
            "key": f"k/{document_id}",
            "hash": document_id.hex,
            "filename": filename,
        },
    )
    await session.execute(
        text(
            "INSERT INTO extraction.extractions"
            " (id, document_id, attempt, page_count, doc_type, data, prompt_version)"
            " VALUES (:id, :document_id, 1, 1, 'invoice', CAST(:data AS jsonb), 'test')"
        ),
        {"id": extraction_id, "document_id": document_id, "data": json.dumps(data)},
    )
    await route_document(
        session,
        ValidationCompleted(
            document_id=document_id,
            extraction_id=extraction_id,
            validation_run_id=uuid7(),
            decision="review",
            counterparty_id=uuid7(),
        ),
    )
    task = await session.scalar(select(ReviewTask).where(ReviewTask.document_id == document_id))
    assert task is not None
    return task


async def published[E: Event](session: AsyncSession, event_class: type[E]) -> list[E]:
    messages = await session.scalars(
        select(OutboxMessage).where(OutboxMessage.event_type == event_class.event_type)
    )
    return [event_class.model_validate(m.payload) for m in messages]


async def approve(client: AsyncClient, task_id: UUID, **body: Any) -> dict[str, Any]:
    response = await client.post(f"/api/reviews/{task_id}/approve", json=body)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


async def test_list_pending_queue_oldest_first(client: AsyncClient, session: AsyncSession) -> None:
    first = await pending_review(session, filename="a.pdf")
    second = await pending_review(session, filename="b.pdf")

    body = (await client.get("/api/reviews")).json()

    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [str(first.id), str(second.id)]
    item = body["items"][0]
    assert (item["filename"], item["status"]) == ("a.pdf", "pending")
    assert (item["supplier_name"], item["invoice_number"]) == ("ООО Ромашка", "INV-42")
    assert (item["currency"], item["gross_total"]) == ("RUB", "240.00")
    assert (await client.get("/api/reviews", params={"status": "approved"})).json()["total"] == 0


async def test_get_review(client: AsyncClient, session: AsyncSession) -> None:
    task = await pending_review(session)

    body = (await client.get(f"/api/reviews/{task.id}")).json()

    assert body["document_id"] == str(task.document_id)
    assert body["counterparty_id"] == str(task.counterparty_id)
    assert (body["mime_type"], body["document_status"], body["doc_type"]) == (
        "application/pdf",
        "needs_review",
        "invoice",
    )
    assert body["extracted"]["lines"][0]["description"] == "Paper"
    assert (body["approved"], body["corrections"]) == (None, [])


async def test_unknown_review_is_not_found(client: AsyncClient) -> None:
    unknown = uuid7()
    assert (await client.get(f"/api/reviews/{unknown}")).status_code == 404
    response = await client.post(f"/api/reviews/{unknown}/approve", json={"invoice": INVOICE})
    assert response.status_code == 404
    response = await client.post(f"/api/reviews/{unknown}/reject", json={"reason": "x"})
    assert response.status_code == 404


async def test_approve_unchanged(client: AsyncClient, session: AsyncSession) -> None:
    task = await pending_review(session)

    body = await approve(client, task.id, invoice=INVOICE)

    assert (body["status"], body["completed_by"]) == ("approved", str(REVIEWER.id))
    assert body["completed_at"] is not None
    assert body["corrections"] == []
    assert body["approved"]["gross_total"] == "240.00"
    approved = await get_approved_document(session, task.document_id)
    assert approved is not None
    assert (approved.counterparty_id, approved.approved_by) == (
        task.counterparty_id,
        str(REVIEWER.id),
    )
    [event] = await published(session, DocumentApproved)
    assert (event.document_id, event.extraction_id, event.approved_by) == (
        task.document_id,
        task.extraction_id,
        str(REVIEWER.id),
    )
    assert event.counterparty_id == task.counterparty_id


async def test_approve_with_corrections(client: AsyncClient, session: AsyncSession) -> None:
    task = await pending_review(session)
    matched_id = task.counterparty_id
    corrected = {
        **INVOICE,
        "number": " INV-43 ",
        "currency": "",
        "lines": [{"description": "Paper", "quantity": "2.0", "gross_amount": "250"}],
        "gross_total": "250",
    }

    body = await approve(client, task.id, invoice=corrected, counterparty_id=None)

    assert body["corrections"] == [
        {"field_path": "currency", "old_value": "RUB", "new_value": None},
        {"field_path": "gross_total", "old_value": "240.00", "new_value": "250"},
        {"field_path": "lines[0].gross_amount", "old_value": "240.00", "new_value": "250"},
        {"field_path": "number", "old_value": "INV-42", "new_value": "INV-43"},
        {
            "field_path": "counterparty_id",
            "old_value": str(matched_id),
            "new_value": None,
        },
    ]
    assert body["approved"]["number"] == "INV-43"
    assert body["approved"]["currency"] is None
    assert body["extracted"]["number"] == "INV-42"
    assert body["counterparty_id"] is None
    stored = await session.get(ApprovedDocument, task.document_id)
    assert stored is not None
    assert (stored.data["number"], stored.counterparty_id) == ("INV-43", None)
    [event] = await published(session, DocumentApproved)
    assert event.counterparty_id is None
    listed = (await client.get("/api/reviews", params={"status": "approved"})).json()
    assert listed["items"][0]["invoice_number"] == "INV-43"


async def test_approve_links_only_a_visible_counterparty(session: AsyncSession) -> None:
    task = await pending_review(session)
    matched_id, visible_id, hidden_id = task.counterparty_id, uuid7(), uuid7()
    access = FakeCounterpartyAccess()
    access.visible.add((REVIEWER.id, visible_id))

    async with client_for(session, REVIEWER, access) as client:
        hidden = await client.post(
            f"/api/reviews/{task.id}/approve",
            json={"invoice": INVOICE, "counterparty_id": str(hidden_id)},
        )
        assert hidden.status_code == 422
        assert await session.get(ApprovedDocument, task.document_id) is None

        body = await approve(client, task.id, invoice=INVOICE, counterparty_id=str(visible_id))

    assert body["counterparty_id"] == str(visible_id)
    assert body["corrections"] == [
        {
            "field_path": "counterparty_id",
            "old_value": str(matched_id),
            "new_value": str(visible_id),
        }
    ]


async def test_reject(client: AsyncClient, session: AsyncSession) -> None:
    task = await pending_review(session)

    response = await client.post(f"/api/reviews/{task.id}/reject", json={"reason": "  Spam  "})

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["rejection_reason"]) == ("rejected", "Spam")
    [event] = await published(session, DocumentRejected)
    assert (event.document_id, event.review_task_id, event.rejected_by, event.reason) == (
        task.document_id,
        task.id,
        str(REVIEWER.id),
        "Spam",
    )
    assert await session.get(ApprovedDocument, task.document_id) is None


async def test_reject_requires_reason(client: AsyncClient, session: AsyncSession) -> None:
    task = await pending_review(session)
    response = await client.post(f"/api/reviews/{task.id}/reject", json={"reason": "  "})
    assert response.status_code == 422


@pytest.mark.parametrize("action", ["approve", "reject"])
async def test_review_of_a_deleted_document_is_not_found(
    client: AsyncClient, session: AsyncSession, action: str
) -> None:
    task = await pending_review(session)
    await session.execute(
        text("DELETE FROM documents.documents WHERE id = :id"), {"id": task.document_id}
    )
    body = {"approve": {"invoice": INVOICE}, "reject": {"reason": "No"}}[action]

    response = await client.post(f"/api/reviews/{task.id}/{action}", json=body)

    assert response.status_code == 404
    assert await published(session, DocumentApproved) == []
    assert await published(session, DocumentRejected) == []


@pytest.mark.parametrize("first", ["approve", "reject"])
@pytest.mark.parametrize("second", ["approve", "reject"])
async def test_completed_review_cannot_be_completed_again(
    client: AsyncClient, session: AsyncSession, first: str, second: str
) -> None:
    task = await pending_review(session)
    bodies = {"approve": {"invoice": INVOICE}, "reject": {"reason": "No"}}
    response = await client.post(f"/api/reviews/{task.id}/{first}", json=bodies[first])
    assert response.status_code == 200

    response = await client.post(f"/api/reviews/{task.id}/{second}", json=bodies[second])

    assert response.status_code == 409
    assert len(await published(session, DocumentApproved)) == (first == "approve")
    assert len(await published(session, DocumentRejected)) == (first == "reject")


async def test_document_review_is_the_latest_task(
    client: AsyncClient, session: AsyncSession
) -> None:
    task = await pending_review(session)

    response = await client.get(f"/api/documents/{task.document_id}/review")
    missing = await client.get(f"/api/documents/{uuid7()}/review")

    assert response.status_code == 200
    assert response.json()["id"] == str(task.id)
    assert response.json()["filename"] == "invoice.pdf"
    assert missing.status_code == 404


async def test_demo_user_sees_and_completes_only_own_reviews(
    client: AsyncClient, session: AsyncSession
) -> None:
    demo = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)
    own = await pending_review(session, owner_id=demo.id, filename="own.pdf")
    other = await pending_review(session, filename="other.pdf")

    async with client_for(session, demo) as demo_client:
        listed = (await demo_client.get("/api/reviews")).json()
        assert [item["id"] for item in listed["items"]] == [str(own.id)]
        assert listed["total"] == 1
        assert (await demo_client.get(f"/api/reviews/{other.id}")).status_code == 404
        document_review = f"/api/documents/{other.document_id}/review"
        assert (await demo_client.get(document_review)).status_code == 404
        rejected = await demo_client.post(f"/api/reviews/{other.id}/reject", json={"reason": "x"})
        assert rejected.status_code == 404
        approved = await demo_client.post(
            f"/api/reviews/{own.id}/approve", json={"invoice": INVOICE}
        )
        assert approved.status_code == 200

    staff_listed = (await client.get("/api/reviews", params={"status": "approved"})).json()
    assert [item["id"] for item in staff_listed["items"]] == [str(own.id)]
    assert (await client.get(f"/api/reviews/{other.id}")).status_code == 200
