import json
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.events import ExtractionCompleted
from app.modules.identity.public import CurrentUser, Role, current_user
from app.modules.validation.events import ValidationCompleted
from app.modules.validation.features.validate_document import ValidateDocument, validate_document
from app.modules.validation.models import ValidationIssue, ValidationRun
from app.modules.validation.router import router
from app.shared.db import get_session
from app.shared.outbox import OutboxMessage
from app.shared.testing import insert_document

INVOICE: dict[str, Any] = {
    "number": "INV-42",
    "issue_date": "2026-12-01",
    "currency": "RUB",
    "supplier": {"name": "OOO Romashka", "tax_id": "7707083893"},
    "lines": [{"quantity": "2", "unit_price": "100.00", "net_amount": "200.00"}],
    "net_total": "200.00",
    "vat_total": "40.00",
    "gross_total": "240.00",
}

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.REVIEWER)
DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)


# Lines sum to 200.00, but the printed totals are internally consistent.
WRONG_NET_TOTAL: dict[str, Any] = {
    **INVOICE,
    "net_total": "250.00",
    "vat_total": "50.00",
    "gross_total": "300.00",
}


# Raw SQL: validation may not import the counterparties module's models.
async def add_counterparty(
    session: AsyncSession, name: str, tax_id: str | None, owner_id: UUID | None = None
) -> UUID:
    counterparty_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO counterparties.counterparties"
            " (id, owner_id, name, tax_id, tax_id_key, aliases, name_keys)"
            " VALUES (:id, :owner_id, :name, :tax_id, :tax_id, '{}', ARRAY[:key])"
        ),
        {
            "id": counterparty_id,
            "owner_id": owner_id,
            "name": name,
            "tax_id": tax_id,
            "key": name.lower(),
        },
    )
    return counterparty_id


@pytest.fixture(autouse=True)
async def romashka(session: AsyncSession) -> UUID:
    return await add_counterparty(session, "Romashka", "7707083893")


@pytest.fixture
def viewer(request: pytest.FixtureRequest) -> CurrentUser:
    user: CurrentUser = getattr(request, "param", STAFF)
    return user


@pytest.fixture
async def client(session: AsyncSession, viewer: CurrentUser) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: viewer
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# Raw SQL: validation may not import the extraction module's models.
async def add_extraction(
    session: AsyncSession,
    data: dict[str, Any] | None,
    *,
    doc_type: str = "invoice",
    document_id: UUID | None = None,
    owner_id: UUID | None = None,
) -> ExtractionCompleted:
    extraction_id = uuid7()
    document_id = await insert_document(session, document_id, owner_id=owner_id)
    attempt = await session.scalar(
        text("SELECT count(*) + 1 FROM extraction.extractions WHERE document_id = :id"),
        {"id": document_id},
    )
    await session.execute(
        text(
            "INSERT INTO extraction.extractions"
            " (id, document_id, attempt, page_count, doc_type, data, prompt_version)"
            " VALUES (:id, :document_id, :attempt, 1, :doc_type, CAST(:data AS jsonb), 'test')"
        ),
        {
            "id": extraction_id,
            "document_id": document_id,
            "attempt": attempt,
            "doc_type": doc_type,
            "data": json.dumps(data) if data is not None else None,
        },
    )
    return ExtractionCompleted(
        document_id=document_id, extraction_id=extraction_id, doc_type=doc_type, page_count=1
    )


async def run(session: AsyncSession, data: dict[str, Any] | None, **kwargs: Any) -> UUID:
    event = await add_extraction(session, data, **kwargs)
    await validate_document(session, event)
    return event.document_id


async def completed(session: AsyncSession) -> list[ValidationCompleted]:
    messages = await session.scalars(
        select(OutboxMessage)
        .where(OutboxMessage.event_type == ValidationCompleted.event_type)
        .order_by(OutboxMessage.created_at, OutboxMessage.id)
    )
    return [ValidationCompleted.model_validate(m.payload) for m in messages]


async def issue_rules(session: AsyncSession, document_id: UUID) -> list[str]:
    rows = await session.scalars(
        select(ValidationIssue.rule_code)
        .join(ValidationRun, ValidationRun.id == ValidationIssue.run_id)
        .where(ValidationRun.document_id == document_id)
        .order_by(ValidationIssue.id)
    )
    return list(rows)


async def test_valid_invoice_is_auto(session: AsyncSession, romashka: UUID) -> None:
    event = await add_extraction(session, INVOICE)

    await validate_document(session, event)

    run = await session.scalar(select(ValidationRun))
    assert run is not None
    assert (run.document_id, run.extraction_id) == (event.document_id, event.extraction_id)
    assert run.decision == "auto"
    assert run.counterparty_id == romashka
    assert (run.supplier_key, run.number_key, run.currency) == ("tax:7707083893", "INV42", "RUB")
    assert str(run.gross_total) == "240.00"
    assert await issue_rules(session, event.document_id) == []
    [published] = await completed(session)
    assert published.document_id == event.document_id
    assert published.validation_run_id == run.id
    assert published.decision == "auto"
    assert published.counterparty_id == romashka


async def test_unknown_supplier_goes_to_review(session: AsyncSession) -> None:
    document_id = await run(session, {**INVOICE, "supplier": {"name": "Vasilek"}})

    assert await issue_rules(session, document_id) == ["unknown_counterparty"]
    [published] = await completed(session)
    assert (published.decision, published.counterparty_id) == ("review", None)


async def test_supplier_matched_by_name(session: AsyncSession) -> None:
    acme = await add_counterparty(session, "acme", None)

    document_id = await run(session, {**INVOICE, "supplier": {"name": "ACME Ltd"}})

    assert await issue_rules(session, document_id) == []
    [published] = await completed(session)
    assert (published.decision, published.counterparty_id) == ("auto", acme)


async def test_wrong_totals_go_to_review(session: AsyncSession) -> None:
    document_id = await run(session, WRONG_NET_TOTAL)

    assert await issue_rules(session, document_id) == ["net_total_mismatch"]
    [published] = await completed(session)
    assert published.decision == "review"


async def test_amount_above_limit_goes_to_review(session: AsyncSession) -> None:
    event = await add_extraction(session, INVOICE)

    await ValidateDocument({"RUB": Decimal(200)})(session, event)

    assert await issue_rules(session, event.document_id) == ["amount_above_limit"]
    [published] = await completed(session)
    assert published.decision == "review"


async def test_other_document_goes_to_review(session: AsyncSession) -> None:
    document_id = await run(session, None, doc_type="other")

    assert await issue_rules(session, document_id) == ["not_invoice"]
    run_row = await session.scalar(select(ValidationRun))
    assert run_row is not None
    assert (run_row.supplier_key, run_row.gross_total) == (None, None)


async def test_duplicate_of_another_document(session: AsyncSession) -> None:
    first = await run(session, INVOICE)
    second = await run(session, {**INVOICE, "number": "inv 42"})

    assert await issue_rules(session, first) == []
    assert await issue_rules(session, second) == ["duplicate"]
    issue = await session.scalar(select(ValidationIssue))
    assert issue is not None
    assert issue.params == {"document_id": str(first)}


# Raw SQL: validation may not import the review module's models.
async def reject(session: AsyncSession, document_id: UUID) -> None:
    await session.execute(
        text(
            "INSERT INTO review.review_tasks"
            " (id, document_id, extraction_id, validation_run_id, status)"
            " VALUES (:id, :document_id, :id, :id, 'rejected')"
        ),
        {"id": uuid7(), "document_id": document_id},
    )


async def test_rejected_document_is_not_a_duplicate(session: AsyncSession) -> None:
    first = await run(session, INVOICE)
    await reject(session, first)

    second = await run(session, INVOICE)

    assert await issue_rules(session, second) == []


async def test_rejected_documents_are_not_supplier_history(session: AsyncSession) -> None:
    for number in ("A-1", "A-2", "A-3"):
        await reject(session, await run(session, {**INVOICE, "number": number}))

    big = await run(session, {**INVOICE, "number": "A-4", **_totals("2400.00")})

    assert "amount_anomaly" not in await issue_rules(session, big)


async def test_rerun_of_the_same_document_is_not_a_duplicate(session: AsyncSession) -> None:
    document_id = await run(session, INVOICE)
    await run(session, INVOICE, document_id=document_id)

    assert [e.decision for e in await completed(session)] == ["auto", "auto"]


async def test_only_latest_run_of_a_document_counts(session: AsyncSession) -> None:
    first = await run(session, {**INVOICE, "number": "OLD-1"})
    # The first document was rerun and now has another number.
    await run(session, INVOICE, document_id=first)
    second = await run(session, {**INVOICE, "number": "OLD-1"})

    assert await issue_rules(session, second) == []


async def test_amount_anomaly_against_supplier_history(session: AsyncSession) -> None:
    for number in ("A-1", "A-2", "A-3"):
        await run(session, {**INVOICE, "number": number})
    other_currency = await run(
        session, {**INVOICE, "number": "B-1", "currency": "EUR", **_totals("2400.00")}
    )
    big = await run(session, {**INVOICE, "number": "A-4", **_totals("2400.00")})

    assert "amount_anomaly" not in await issue_rules(session, other_currency)
    assert "amount_anomaly" in await issue_rules(session, big)


async def test_get_issues(session: AsyncSession, client: AsyncClient) -> None:
    document_id = await run(session, WRONG_NET_TOTAL)

    response = await client.get(f"/api/documents/{document_id}/issues")

    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "review"
    assert body["issues"] == [
        {
            "rule": "net_total_mismatch",
            "severity": "error",
            "field_path": "net_total",
            "message": "Sum of line net amounts is 200.00, the document says 250.00",
            "params": {"expected": "200.00", "actual": "250.00"},
        }
    ]


async def test_get_issues_returns_latest_run(session: AsyncSession, client: AsyncClient) -> None:
    document_id = await run(session, WRONG_NET_TOTAL)
    await run(session, INVOICE, document_id=document_id)

    body = (await client.get(f"/api/documents/{document_id}/issues")).json()

    assert (body["decision"], body["issues"]) == ("auto", [])


async def test_get_issues_not_validated(client: AsyncClient) -> None:
    response = await client.get(f"/api/documents/{uuid7()}/issues")
    assert response.status_code == 404


def _totals(gross: str) -> dict[str, Any]:
    return {"lines": [], "net_total": None, "vat_total": None, "gross_total": gross}


async def test_demo_document_is_matched_against_the_owner_registry_only(
    session: AsyncSession,
) -> None:
    unknown = await run(session, INVOICE, owner_id=DEMO.id)
    assert await issue_rules(session, unknown) == ["unknown_counterparty"]

    own = await add_counterparty(session, "Romashka", "7707083893", owner_id=DEMO.id)
    await run(session, {**INVOICE, "number": "INV-43"}, owner_id=DEMO.id)
    published = await completed(session)
    assert published[-1].counterparty_id == own


async def test_duplicates_are_not_detected_across_owners(session: AsyncSession) -> None:
    await run(session, INVOICE)
    await add_counterparty(session, "Romashka", "7707083893", owner_id=DEMO.id)

    demo_copy = await run(session, INVOICE, owner_id=DEMO.id)
    demo_duplicate = await run(session, INVOICE, owner_id=DEMO.id)

    assert await issue_rules(session, demo_copy) == []
    assert await issue_rules(session, demo_duplicate) == ["duplicate"]


@pytest.mark.parametrize("viewer", [DEMO], indirect=True)
async def test_issues_of_another_owner_are_not_found(
    session: AsyncSession, client: AsyncClient
) -> None:
    other = await run(session, WRONG_NET_TOTAL)
    own = await run(session, WRONG_NET_TOTAL, owner_id=DEMO.id)

    assert (await client.get(f"/api/documents/{other}/issues")).status_code == 404
    assert (await client.get(f"/api/documents/{own}/issues")).status_code == 200


async def test_contracts_are_left_to_the_contracts_module(session: AsyncSession) -> None:
    document_id = await run(session, {"number": "17/2026"}, doc_type="contract")

    assert await completed(session) == []
    assert await issue_rules(session, document_id) == []


# Raw SQL: validation may not import the contracts module's models.
async def add_contract(
    session: AsyncSession,
    *,
    supplier_tax_key: str | None = "7707083893",
    supplier_name: str = "OOO Romashka",
    total_amount: str | None = "500.00",
    owner_id: UUID | None = None,
    number: str = "17/2026",
) -> UUID:
    document_id = await insert_document(session, owner_id=owner_id, status="approved")
    await session.execute(
        text(
            "INSERT INTO contracts.contracts"
            " (document_id, number, supplier_name, supplier_tax_key, supplier_name_key,"
            "  currency, total_amount, start_date, end_date, approved_at)"
            " VALUES (:id, :number, :name, :tax_key, :name_key, 'RUB', :total,"
            "  '2026-01-01', '2026-12-31', now())"
        ),
        {
            "id": document_id,
            "number": number,
            "name": supplier_name,
            "tax_key": supplier_tax_key,
            "name_key": supplier_name.lower(),
            "total": total_amount,
        },
    )
    return document_id


async def latest_run(session: AsyncSession, document_id: UUID) -> ValidationRun:
    run = await session.scalar(
        select(ValidationRun)
        .where(ValidationRun.document_id == document_id)
        .order_by(ValidationRun.created_at.desc(), ValidationRun.id.desc())
    )
    assert run is not None
    return run


async def test_invoice_is_linked_to_the_supplier_contract(session: AsyncSession) -> None:
    contract_id = await add_contract(session)

    document_id = await run(session, INVOICE)

    assert await issue_rules(session, document_id) == []
    validation_run = await latest_run(session, document_id)
    assert validation_run.contract_document_id == contract_id
    assert str(validation_run.net_total) == "200.00"


async def test_invoice_is_linked_to_the_contract_it_refers_to(session: AsyncSession) -> None:
    referenced = await add_contract(session, number="5-П")
    await add_contract(session)

    document_id = await run(session, {**INVOICE, "contract_number": "№ 5-п"})
    unknown = await run(session, {**INVOICE, "number": "INV-43", "contract_number": "99"})

    assert await issue_rules(session, document_id) == []
    assert (await latest_run(session, document_id)).contract_document_id == referenced
    assert await issue_rules(session, unknown) == ["contract_reference_unknown"]
    assert (await latest_run(session, unknown)).contract_document_id is None


async def test_supplier_without_a_contract_gets_a_warning(session: AsyncSession) -> None:
    await add_contract(session, supplier_tax_key="7743013901", supplier_name="Vasilek")

    document_id = await run(session, INVOICE)

    assert await issue_rules(session, document_id) == ["no_contract"]
    [published] = await completed(session)
    assert published.decision == "auto"


async def test_contract_amount_is_summed_over_invoices(session: AsyncSession) -> None:
    await add_contract(session, total_amount="500.00")
    first = await run(session, INVOICE)
    rejected = await run(session, {**INVOICE, "number": "INV-43"})
    await reject(session, rejected)

    third = await run(session, {**INVOICE, "number": "INV-44"})
    fourth = await run(session, {**INVOICE, "number": "INV-45"})

    assert await issue_rules(session, first) == []
    assert await issue_rules(session, third) == []
    assert await issue_rules(session, fourth) == ["contract_amount_exceeded"]
    issue = await session.scalar(
        select(ValidationIssue).where(ValidationIssue.rule_code == "contract_amount_exceeded")
    )
    assert issue is not None
    assert (issue.params["invoiced"], issue.params["limit"]) == ("720.00", "500.00")


async def test_contracts_of_another_owner_are_not_used(session: AsyncSession) -> None:
    await add_contract(session)
    await add_counterparty(session, "Romashka", "7707083893", owner_id=DEMO.id)

    document_id = await run(session, INVOICE, owner_id=DEMO.id)

    assert await issue_rules(session, document_id) == []
    assert (await latest_run(session, document_id)).contract_document_id is None
