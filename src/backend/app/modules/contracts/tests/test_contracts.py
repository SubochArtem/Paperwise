import json
from collections.abc import AsyncIterator
from datetime import date
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.contracts import public as contracts
from app.modules.contracts.events import ContractAnalyzed, ContractExpiring
from app.modules.contracts.features.analyze_contract import analyze_contract
from app.modules.contracts.features.register_contract import register_contract
from app.modules.contracts.features.remind_expiring import remind_expiring
from app.modules.contracts.models import ContractAnalysis, RegisteredContract
from app.modules.contracts.router import router
from app.modules.extraction.events import ExtractionCompleted
from app.modules.identity.public import CurrentUser, Role, current_user
from app.modules.review.events import DocumentApproved
from app.shared.db import get_session
from app.shared.events import Event
from app.shared.outbox import OutboxMessage

ADMIN = CurrentUser(id=uuid7(), email="admin@example.com", role=Role.ADMIN)
DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)

CONTRACT: dict[str, Any] = {
    "number": "17/2026",
    "signed_date": "2026-01-15",
    "subject": "Техническая поддержка",
    "supplier": {"name": "ООО «Вектор»", "tax_id": "7707083893", "bank_account": "4070281000"},
    "customer": {"name": "ООО «Ромашка»", "tax_id": "7743013901"},
    "currency": "RUB",
    "total_amount": "1200000.00",
    "start_date": "2026-01-15",
    "end_date": "2099-06-30",
    "auto_renewal": True,
    "risk_flags": [{"category": "unlimited_liability", "quote": "Все убытки"}],
}


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    async with client_as(session, ADMIN) as c:
        yield c


def client_as(session: AsyncSession, user: CurrentUser) -> AsyncClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: user
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# Raw SQL: contracts may not import other modules' models.
async def extracted(
    session: AsyncSession,
    data: dict[str, Any] = CONTRACT,
    *,
    doc_type: str = "contract",
    owner_id: UUID | None = None,
) -> ExtractionCompleted:
    document_id, extraction_id = uuid7(), uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents"
            " (id, owner_id, file_key, file_hash, filename, mime_type, size_bytes, source, status)"
            " VALUES (:id, :owner_id, :key, :hash, 'contract.pdf', 'application/pdf', 1, 'upload',"
            " 'validating')"
        ),
        {
            "id": document_id,
            "owner_id": owner_id,
            "key": f"k/{document_id}",
            "hash": document_id.hex,
        },
    )
    await session.execute(
        text(
            "INSERT INTO extraction.extractions"
            " (id, document_id, attempt, page_count, doc_type, data, prompt_version)"
            " VALUES (:id, :document_id, 1, 3, :doc_type, CAST(:data AS jsonb), 'test')"
        ),
        {
            "id": extraction_id,
            "document_id": document_id,
            "doc_type": doc_type,
            "data": json.dumps(data),
        },
    )
    return ExtractionCompleted(
        document_id=document_id, extraction_id=extraction_id, doc_type=doc_type, page_count=3
    )


async def approve(
    session: AsyncSession, event: ExtractionCompleted, data: dict[str, Any] = CONTRACT
) -> DocumentApproved:
    await session.execute(
        text(
            "INSERT INTO review.approved_documents"
            " (document_id, extraction_id, doc_type, data, approved_by)"
            " VALUES (:document_id, :extraction_id, 'contract', CAST(:data AS jsonb), 'system')"
        ),
        {
            "document_id": event.document_id,
            "extraction_id": event.extraction_id,
            "data": json.dumps(data),
        },
    )
    approved = DocumentApproved(
        document_id=event.document_id,
        extraction_id=event.extraction_id,
        approved_by="system",
        doc_type="contract",
    )
    await register_contract(session, approved)
    return approved


async def published[E: Event](session: AsyncSession, event_class: type[E]) -> list[E]:
    messages = await session.scalars(
        select(OutboxMessage).where(OutboxMessage.event_type == event_class.event_type)
    )
    return [event_class.model_validate(m.payload) for m in messages]


async def test_contract_is_analysed_and_sent_to_review(session: AsyncSession) -> None:
    event = await extracted(session)

    await analyze_contract(session, event)

    [analysis] = await session.scalars(select(ContractAnalysis))
    assert (analysis.document_id, analysis.decision) == (event.document_id, "review")
    [message] = await published(session, ContractAnalyzed)
    assert (message.analysis_id, message.decision) == (analysis.id, "review")


async def test_clean_contract_is_auto(session: AsyncSession) -> None:
    clean = {**CONTRACT, "auto_renewal": False, "risk_flags": []}
    event = await extracted(session, clean)

    await analyze_contract(session, event)

    [message] = await published(session, ContractAnalyzed)
    assert message.decision == "auto"


async def test_other_documents_are_ignored(session: AsyncSession) -> None:
    await analyze_contract(session, await extracted(session, {}, doc_type="invoice"))

    assert list(await session.scalars(select(ContractAnalysis))) == []
    assert await published(session, ContractAnalyzed) == []


async def test_contract_detail(session: AsyncSession, client: AsyncClient) -> None:
    event = await extracted(session)
    await analyze_contract(session, event)

    response = await client.get(f"/api/contracts/{event.document_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "contract.pdf"
    assert body["extracted"]["total_amount"] == "1200000.00"
    assert (body["approved"], body["state"]) == (None, None)
    assert body["analysis"]["decision"] == "review"
    assert [i["rule"] for i in body["analysis"]["issues"]] == ["auto_renewal", "risk_flag"]
    assert body["analysis"]["issues"][1]["params"]["quote"] == "Все убытки"


async def test_approved_contract_is_registered_with_approved_values(
    session: AsyncSession, client: AsyncClient
) -> None:
    event = await extracted(session)
    await analyze_contract(session, event)
    corrected = {**CONTRACT, "end_date": "2099-12-31"}

    approved = await approve(session, event, corrected)
    await register_contract(session, approved)  # a repeated delivery updates in place

    row = await session.get(RegisteredContract, event.document_id)
    assert row is not None
    assert (row.supplier_tax_key, row.supplier_name_key) == ("7707083893", "вектор")
    assert row.end_date == date(2099, 12, 31)
    body = (await client.get(f"/api/contracts/{event.document_id}")).json()
    assert body["approved"]["end_date"] == "2099-12-31"
    assert body["state"] == "active"


async def test_invoice_approval_is_not_registered(session: AsyncSession) -> None:
    await register_contract(
        session,
        DocumentApproved(document_id=uuid7(), extraction_id=uuid7(), approved_by="system"),
    )

    assert list(await session.scalars(select(RegisteredContract))) == []


async def test_approval_of_a_deleted_contract_is_not_registered(session: AsyncSession) -> None:
    await register_contract(
        session,
        DocumentApproved(
            document_id=uuid7(), extraction_id=uuid7(), approved_by="system", doc_type="contract"
        ),
    )

    assert list(await session.scalars(select(RegisteredContract))) == []


async def test_list_orders_by_end_date_and_hides_other_owners(session: AsyncSession) -> None:
    later = await extracted(session)
    sooner = await extracted(session)
    open_ended = await extracted(session)
    demo_owned = await extracted(session, owner_id=DEMO.id)
    await approve(session, later)
    await approve(session, sooner, {**CONTRACT, "end_date": "2026-01-01", "auto_renewal": False})
    await approve(session, open_ended, {**CONTRACT, "end_date": None})
    await approve(session, demo_owned)

    async with client_as(session, ADMIN) as admin:
        body = (await admin.get("/api/contracts")).json()
    assert body["total"] == 4

    async with client_as(session, DEMO) as demo:
        own = (await demo.get("/api/contracts")).json()
        hidden = await demo.get(f"/api/contracts/{later.document_id}")
    assert [i["document_id"] for i in own["items"]] == [str(demo_owned.document_id)]
    assert hidden.status_code == 404

    async with client_as(session, ADMIN) as admin:
        items = (await admin.get("/api/contracts", params={"limit": 3})).json()["items"]
    assert [i["document_id"] for i in items[:1]] == [str(sooner.document_id)]
    assert items[0]["state"] == "expired"


async def test_unknown_or_unanalysed_document_is_not_found(
    session: AsyncSession, client: AsyncClient
) -> None:
    event = await extracted(session)

    assert (await client.get(f"/api/contracts/{event.document_id}")).status_code == 404
    assert (await client.get(f"/api/contracts/{uuid7()}")).status_code == 404


async def test_supplier_contracts_match_by_tax_id_or_name(session: AsyncSession) -> None:
    by_tax = await extracted(session)
    other_tax = await extracted(session)
    no_tax = await extracted(session)
    demo_owned = await extracted(session, owner_id=DEMO.id)
    await approve(session, by_tax)
    other_supplier = {**CONTRACT["supplier"], "tax_id": "7743013901"}
    await approve(session, other_tax, {**CONTRACT, "supplier": other_supplier})
    await approve(session, no_tax, {**CONTRACT, "supplier": {"name": "Вектор, ООО"}})
    await approve(session, demo_owned)

    assert await contracts.has_contracts(session, None)
    assert not await contracts.has_contracts(session, uuid7())
    found = await contracts.supplier_contracts(session, None, "ООО Вектор", "7707083893")
    assert {c.document_id for c in found} == {by_tax.document_id, no_tax.document_id}
    found = await contracts.supplier_contracts(session, None, "Вектор", None)
    assert len(found) == 3
    assert await contracts.supplier_contracts(session, None, None, None) == []
    [own] = await contracts.supplier_contracts(session, DEMO.id, None, "7707083893")
    assert own.document_id == demo_owned.document_id
    assert own.total_amount is not None


async def registered(
    session: AsyncSession, end_date: str, *, owner_id: UUID | None = None, **changes: Any
) -> UUID:
    data = {**CONTRACT, "end_date": end_date, "auto_renewal": False, **changes}
    event = await extracted(session, data, owner_id=owner_id)
    await approve(session, event, data)
    return event.document_id


async def test_expiring_contracts_get_one_reminder_per_threshold(session: AsyncSession) -> None:
    soon = await registered(session, "2026-06-30")
    await registered(session, "2026-08-01")  # beyond 30 days
    await registered(session, "2026-06-10", auto_renewal=True)
    await registered(session, "2026-05-31")  # already ended
    await registered(session, "2026-06-10", owner_id=DEMO.id)

    assert await remind_expiring(session, date(2026, 6, 1)) == 1
    assert await remind_expiring(session, date(2026, 6, 2)) == 0  # sent already
    assert await remind_expiring(session, date(2026, 6, 25)) == 1  # 5 days left: the 7-day one

    reminders = await published(session, ContractExpiring)
    assert [(r.document_id, r.days_left) for r in reminders] == [(soon, 29), (soon, 5)]
    assert reminders[0].number == "17/2026"
    assert reminders[0].supplier_name == "ООО «Вектор»"
    assert reminders[0].end_date == date(2026, 6, 30)
