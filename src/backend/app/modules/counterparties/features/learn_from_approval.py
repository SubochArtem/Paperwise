from uuid import UUID

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties.domain import (
    MatchMethod,
    learn_from_party,
    match_counterparty,
    name_key,
    tax_id_key,
)
from app.modules.counterparties.models import Counterparty
from app.modules.counterparties.queries import candidates
from app.modules.documents import public as documents
from app.modules.review import public as review
from app.modules.review.events import DocumentApproved

logger = structlog.get_logger(__name__)


async def learn_from_approval(session: AsyncSession, event: DocumentApproved) -> None:
    """An approved invoice registers its supplier or teaches a new spelling of a known one."""
    # A contract's supplier may be the organization itself, which is not a counterparty.
    if event.is_contract:
        return
    document = await documents.lock_document(session, event.document_id)
    if document is None:
        logger.info("counterparty_learning_skipped_deleted", document_id=str(event.document_id))
        return
    approved = await review.get_approved_document(session, event.document_id)
    if approved is None:
        raise LookupError(f"Approved document {event.document_id} not found")
    owner_id = document.owner_id
    supplier = approved.invoice.supplier
    name = " ".join(supplier.name.split()) if supplier.name else None
    tax_id = supplier.tax_id.strip() if supplier.tax_id else None
    log = logger.bind(document_id=str(event.document_id))
    lock_key = tax_id_key(tax_id) or name_key(name)
    if lock_key is None:
        log.info("counterparty_learning_skipped_no_supplier")
        return
    # Two approvals of a new supplier at once must not create two entries.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"counterparties:{owner_id}:{lock_key}"},
    )

    counterparty = await _counterparty_for(
        session, owner_id, name, tax_id, approved.counterparty_id
    )
    if counterparty is None:
        if name is None:
            log.info("counterparty_learning_skipped_no_name")
            return
        counterparty = Counterparty(owner_id=owner_id)
        counterparty.set_identity(name, tax_id, [])
        session.add(counterparty)
        await session.flush()
        log.info("counterparty_registered", counterparty_id=str(counterparty.id))
        return

    changes = learn_from_party(
        counterparty.name, counterparty.tax_id, counterparty.aliases, name, tax_id
    )
    if not changes.changed:
        return
    counterparty.set_identity(
        counterparty.name,
        changes.tax_id or counterparty.tax_id,
        [*counterparty.aliases, *changes.aliases],
    )
    log.info(
        "counterparty_learned",
        counterparty_id=str(counterparty.id),
        aliases=changes.aliases,
        tax_id_added=changes.tax_id is not None,
    )


async def _counterparty_for(
    session: AsyncSession,
    owner_id: UUID | None,
    name: str | None,
    tax_id: str | None,
    approved_id: UUID | None,
) -> Counterparty | None:
    found = match_counterparty(name, tax_id, await candidates(session, owner_id, tax_id))
    if found is not None and found.method == MatchMethod.TAX_ID:
        return await session.get(Counterparty, found.counterparty_id)
    # The entry matched during validation was confirmed by the approval.
    if approved_id is not None:
        approved = await session.get(Counterparty, approved_id)
        tax_key = tax_id_key(tax_id)
        # A reviewer may link an entry of another registry (staff reviewing a demo document);
        # it is not taught, so registries never change each other.
        if (
            approved is not None
            and approved.owner_id == owner_id
            and not (tax_key and approved.tax_id_key and approved.tax_id_key != tax_key)
        ):
            return approved
    if found is not None and not found.tax_id_conflict:
        return await session.get(Counterparty, found.counterparty_id)
    return None
