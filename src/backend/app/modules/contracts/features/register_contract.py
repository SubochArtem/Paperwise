import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.contracts.models import RegisteredContract
from app.modules.counterparties import public as counterparties
from app.modules.documents import public as documents
from app.modules.review import public as review
from app.modules.review.events import DocumentApproved

logger = structlog.get_logger(__name__)


async def register_contract(session: AsyncSession, event: DocumentApproved) -> None:
    if not event.is_contract:
        return
    if await documents.lock_document(session, event.document_id) is None:
        logger.info("contract_registration_skipped_deleted", document_id=str(event.document_id))
        return
    approved = await review.get_approved_contract(session, event.document_id)
    if approved is None:
        raise LookupError(f"Approved contract {event.document_id} not found")
    contract = approved.contract
    values = {
        "number": contract.number,
        "signed_date": contract.signed_date,
        "subject": contract.subject,
        "supplier_name": contract.supplier.name,
        "supplier_tax_key": counterparties.tax_id_key(contract.supplier.tax_id),
        "supplier_name_key": counterparties.name_key(contract.supplier.name),
        "customer_name": contract.customer.name,
        "customer_tax_key": counterparties.tax_id_key(contract.customer.tax_id),
        "currency": contract.currency,
        "total_amount": contract.total_amount,
        "amount_includes_vat": contract.amount_includes_vat,
        "start_date": contract.start_date,
        "end_date": contract.end_date,
        "auto_renewal": contract.auto_renewal,
        "approved_at": approved.approved_at,
    }
    await session.execute(
        insert(RegisteredContract)
        .values(document_id=event.document_id, **values)
        .on_conflict_do_update(index_elements=[RegisteredContract.document_id], set_=values)
    )
    logger.info("contract_registered", document_id=str(event.document_id))
