from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties.models import Counterparty
from app.modules.documents.models import Document
from app.modules.extraction.public import Invoice, Party
from app.modules.review.models import ApprovedDocument
from app.supplier_examples import ApprovedSupplierExamples

SUPPLIER = Party(name="Acme LLC", tax_id="7707083893")


async def add_document(session: AsyncSession, owner_id: UUID | None) -> UUID:
    document = Document(
        owner_id=owner_id,
        file_key="k",
        file_hash=uuid7().hex,
        filename="a.pdf",
        mime_type="application/pdf",
        size_bytes=1,
        source="upload",
        status="extracting",
    )
    session.add(document)
    await session.flush()
    return document.id


async def add_counterparty(session: AsyncSession, owner_id: UUID | None) -> Counterparty:
    counterparty = Counterparty(owner_id=owner_id)
    counterparty.set_identity("Acme LLC", "7707083893", [])
    session.add(counterparty)
    await session.flush()
    return counterparty


async def add_approved(
    session: AsyncSession, counterparty: Counterparty, number: str, owner_id: UUID | None = None
) -> None:
    session.add(
        ApprovedDocument(
            document_id=await add_document(session, owner_id),
            extraction_id=uuid7(),
            data=Invoice(number=number, supplier=SUPPLIER).model_dump(mode="json"),
            counterparty_id=counterparty.id,
            approved_by="system",
        )
    )
    await session.flush()


async def test_needs_known_supplier_with_enough_history(session: AsyncSession) -> None:
    finder = ApprovedSupplierExamples()
    document_id = await add_document(session, None)
    assert await finder(session, document_id, SUPPLIER) == []

    counterparty = await add_counterparty(session, None)
    await add_approved(session, counterparty, "1")
    assert await finder(session, document_id, SUPPLIER) == []

    await add_approved(session, counterparty, "2")
    await add_approved(session, counterparty, "3")
    examples = await finder(session, document_id, SUPPLIER)
    assert len(examples) == 2


async def test_uses_only_the_registry_of_the_document_owner(session: AsyncSession) -> None:
    finder = ApprovedSupplierExamples()
    counterparty = await add_counterparty(session, None)
    for number in ("1", "2"):
        await add_approved(session, counterparty, number)

    demo_document = await add_document(session, uuid7())

    assert await finder(session, demo_document, SUPPLIER) == []


async def test_ignores_documents_of_other_owners_linked_to_the_entry(session: AsyncSession) -> None:
    finder = ApprovedSupplierExamples()
    counterparty = await add_counterparty(session, None)
    await add_approved(session, counterparty, "1")
    for number in ("2", "3"):
        await add_approved(session, counterparty, number, owner_id=uuid7())

    assert await finder(session, await add_document(session, None), SUPPLIER) == []
