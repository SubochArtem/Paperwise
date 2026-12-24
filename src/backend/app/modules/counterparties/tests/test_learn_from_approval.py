import json
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties.features.learn_from_approval import learn_from_approval
from app.modules.counterparties.models import Counterparty
from app.modules.review.events import DocumentApproved
from app.shared.testing import insert_document


# Raw SQL: counterparties may not import the review module's models.
async def approved(
    session: AsyncSession,
    supplier: dict[str, Any],
    counterparty_id: UUID | None = None,
    owner_id: UUID | None = None,
) -> DocumentApproved:
    document_id, extraction_id = await insert_document(session, owner_id=owner_id), uuid7()
    await session.execute(
        text(
            "INSERT INTO review.approved_documents"
            " (document_id, extraction_id, data, counterparty_id, approved_by)"
            " VALUES (:document_id, :extraction_id, CAST(:data AS jsonb), :counterparty_id, 'u1')"
        ),
        {
            "document_id": document_id,
            "extraction_id": extraction_id,
            "data": json.dumps({"number": "INV-1", "supplier": supplier}),
            "counterparty_id": counterparty_id,
        },
    )
    return DocumentApproved(document_id=document_id, extraction_id=extraction_id, approved_by="u1")


async def add(
    session: AsyncSession, name: str, tax_id: str | None = None, aliases: list[str] | None = None
) -> Counterparty:
    counterparty = Counterparty()
    counterparty.set_identity(name, tax_id, aliases or [])
    session.add(counterparty)
    await session.flush()
    return counterparty


async def registry(session: AsyncSession) -> list[tuple[str, str | None, list[str]]]:
    rows = await session.scalars(
        select(Counterparty).order_by(Counterparty.name, Counterparty.tax_id)
    )
    return [(c.name, c.tax_id, c.aliases) for c in rows]


async def test_new_supplier_is_registered(session: AsyncSession) -> None:
    event = await approved(session, {"name": ' ООО  "Ромашка" ', "tax_id": "7707083893"})

    await learn_from_approval(session, event)

    assert await registry(session) == [('ООО "Ромашка"', "7707083893", [])]


async def test_repeated_approval_does_not_duplicate(session: AsyncSession) -> None:
    for _ in range(2):
        await learn_from_approval(session, await approved(session, {"name": "Ромашка"}))

    assert await registry(session) == [("Ромашка", None, [])]


async def test_new_spelling_becomes_an_alias(session: AsyncSession) -> None:
    await add(session, "Ромашка", "7707083893")

    await learn_from_approval(
        session, await approved(session, {"name": "Romashka LLC", "tax_id": "7707083893"})
    )

    assert await registry(session) == [("Ромашка", "7707083893", ["Romashka LLC"])]


async def test_missing_tax_id_is_filled_in(session: AsyncSession) -> None:
    await add(session, "Ромашка")

    await learn_from_approval(
        session, await approved(session, {"name": "ООО Ромашко", "tax_id": "7707083893"})
    )

    assert await registry(session) == [("Ромашка", "7707083893", ["ООО Ромашко"])]


async def test_counterparty_from_validation_is_used(session: AsyncSession) -> None:
    await add(session, "Ромашка")
    chamomile = await add(session, "Chamomile")

    # The reviewer confirmed a match the registry could not make on its own.
    await learn_from_approval(
        session, await approved(session, {"name": "Цветочек"}, counterparty_id=chamomile.id)
    )

    assert await registry(session) == [
        ("Chamomile", None, ["Цветочек"]),
        ("Ромашка", None, []),
    ]


async def test_another_tax_id_registers_a_new_counterparty(session: AsyncSession) -> None:
    known = await add(session, "Ромашка", "7707083893")

    await learn_from_approval(
        session,
        await approved(
            session, {"name": "Ромашка", "tax_id": "500100732259"}, counterparty_id=known.id
        ),
    )

    assert await registry(session) == [
        ("Ромашка", "500100732259", []),
        ("Ромашка", "7707083893", []),
    ]


@pytest.mark.parametrize("supplier", [{}, {"tax_id": "7707083893"}])
async def test_supplier_without_name_is_not_registered(
    session: AsyncSession, supplier: dict[str, Any]
) -> None:
    await learn_from_approval(session, await approved(session, supplier))

    assert await registry(session) == []


async def test_deleted_document_is_skipped(session: AsyncSession) -> None:
    event = DocumentApproved(document_id=uuid7(), extraction_id=uuid7(), approved_by="u1")

    await learn_from_approval(session, event)

    assert await registry(session) == []


async def test_demo_approvals_teach_only_the_owner_registry(session: AsyncSession) -> None:
    owner_id = uuid7()
    org = await add(session, "Ромашка", "7707083893")

    linked = await approved(
        session, {"name": "Romashka", "tax_id": "7707083893"}, org.id, owner_id=owner_id
    )
    await learn_from_approval(session, linked)

    rows = (await session.scalars(select(Counterparty).order_by(Counterparty.id))).all()
    assert [(c.owner_id, c.name, c.aliases) for c in rows] == [
        (None, "Ромашка", []),
        (owner_id, "Romashka", []),
    ]


async def test_contract_parties_are_not_learned(session: AsyncSession) -> None:
    event = await approved(session, {"name": "ООО Ромашка", "tax_id": "7707083893"})

    await learn_from_approval(session, event.model_copy(update={"doc_type": "contract"}))

    assert await registry(session) == []
