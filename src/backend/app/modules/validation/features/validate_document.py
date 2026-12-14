from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.modules.contracts import public as contracts
from app.modules.counterparties import public as counterparties
from app.modules.documents import public as documents
from app.modules.extraction import public as extraction
from app.modules.extraction.events import ExtractionCompleted
from app.modules.review import public as review
from app.modules.validation.domain import (
    ANOMALY_HISTORY_SIZE,
    InvoiceKey,
    PriorInvoice,
    SupplierContracts,
    contract_amount,
    decide,
    invoice_contract,
    invoice_key,
    invoice_net_total,
    validate,
)
from app.modules.validation.events import ValidationCompleted
from app.modules.validation.models import ValidationIssue, ValidationRun
from app.shared.outbox import publish

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class ValidateDocument:
    amount_limits: Mapping[str, Decimal]

    async def __call__(self, session: AsyncSession, event: ExtractionCompleted) -> None:
        await validate_document(session, event, self.amount_limits)


async def validate_document(
    session: AsyncSession,
    event: ExtractionCompleted,
    amount_limits: Mapping[str, Decimal] | None = None,
) -> None:
    if event.doc_type == extraction.DocType.CONTRACT:
        return  # analysed by the contracts module
    result = await extraction.get_extraction(session, event.extraction_id)
    if result is None:
        raise LookupError(f"Extraction {event.extraction_id} not found")
    document = await documents.get_document(session, event.document_id)
    if document is None:
        raise LookupError(f"Document {event.document_id} not found")
    # Registry, duplicates and anomalies are judged within the owner's data only.
    owner_id = document.owner_id

    financial = result.doc_type in extraction.FINANCIAL_TYPES
    invoice = result.invoice if financial else None
    key = invoice_key(invoice, result.doc_type) if invoice is not None and result.doc_type else None
    counterparty = (
        await counterparties.match(
            session, owner_id, invoice.supplier.name, invoice.supplier.tax_id
        )
        if invoice is not None
        else None
    )
    prior = (
        await _same_number(session, key, event.document_id, owner_id)
        if key and key.number_key
        else []
    )
    totals = (
        await _supplier_totals(session, key, event.document_id, owner_id)
        if key and key.supplier_key
        else []
    )

    supplier_contracts = (
        await _supplier_contracts(session, invoice, event.document_id, owner_id)
        if invoice is not None
        else None
    )
    contract = (
        invoice_contract(supplier_contracts.contracts, invoice)
        if supplier_contracts is not None and invoice is not None
        else None
    )

    issues = validate(
        result.doc_type,
        result.invoice,
        today=datetime.now(UTC).date(),
        counterparty=counterparty,
        prior=prior,
        supplier_totals=totals,
        amount_limits=amount_limits,
        contracts=supplier_contracts,
    )
    decision = decide(issues)

    run = ValidationRun(
        document_id=event.document_id,
        extraction_id=event.extraction_id,
        decision=decision,
        counterparty_id=counterparty.counterparty_id if counterparty else None,
        doc_type=key.doc_type if key else None,
        supplier_key=key.supplier_key if key else None,
        number_key=key.number_key if key else None,
        currency=key.currency if key else None,
        gross_total=key.gross_total if key else None,
        net_total=invoice_net_total(invoice) if invoice is not None else None,
        contract_document_id=contract.document_id if contract else None,
    )
    session.add(run)
    await session.flush()
    session.add_all(
        ValidationIssue(
            run_id=run.id,
            rule_code=issue.rule,
            severity=issue.severity,
            field_path=issue.field_path,
            message=issue.message,
            params=dict(issue.params),
        )
        for issue in issues
    )
    logger.info(
        "validation_completed",
        document_id=str(event.document_id),
        decision=decision,
        counterparty_id=str(counterparty.counterparty_id) if counterparty else None,
        issues=[issue.rule.value for issue in issues],
    )
    publish(
        session,
        ValidationCompleted(
            document_id=event.document_id,
            extraction_id=event.extraction_id,
            validation_run_id=run.id,
            decision=decision.value,
            counterparty_id=counterparty.counterparty_id if counterparty else None,
        ),
    )


async def _supplier_contracts(
    session: AsyncSession, invoice: extraction.Invoice, document_id: UUID, owner_id: UUID | None
) -> SupplierContracts | None:
    if not await contracts.has_contracts(session, owner_id):
        return None
    found = await contracts.supplier_contracts(
        session, owner_id, invoice.supplier.name, invoice.supplier.tax_id
    )
    contract = invoice_contract(found, invoice)
    if contract is None:
        return SupplierContracts(found)
    run = _latest_runs_of_other_documents(document_id, owner_id)
    rows = (
        await session.execute(
            select(run.document_id, run.net_total, run.gross_total).where(
                run.contract_document_id == contract.document_id
            )
        )
    ).all()
    rejected = await review.rejected_documents(session, {row.document_id for row in rows})
    amounts = (
        contract_amount(row.net_total, row.gross_total, contract.amount_includes_vat)
        for row in rows
        if row.document_id not in rejected
    )
    return SupplierContracts(found, sum((a for a in amounts if a is not None), Decimal(0)))


def _latest_runs_of_other_documents(
    document_id: UUID, owner_id: UUID | None
) -> type[ValidationRun]:
    # A rerun adds a new run; only the latest one per document describes its current data,
    # so filters must apply on top of this, not inside it.
    latest = (
        select(ValidationRun)
        .where(
            ValidationRun.document_id != document_id,
            ValidationRun.document_id.in_(documents.document_ids_owned_by(owner_id)),
        )
        .ext(distinct_on(ValidationRun.document_id))
        .order_by(
            ValidationRun.document_id, ValidationRun.created_at.desc(), ValidationRun.id.desc()
        )
        .subquery()
    )
    return aliased(ValidationRun, latest)


async def _same_number(
    session: AsyncSession, key: InvoiceKey, document_id: UUID, owner_id: UUID | None
) -> list[PriorInvoice]:
    run = _latest_runs_of_other_documents(document_id, owner_id)
    runs = list(await session.scalars(select(run).where(run.number_key == key.number_key)))
    rejected = await review.rejected_documents(session, {r.document_id for r in runs})
    return [
        PriorInvoice(
            document_id=r.document_id,
            key=InvoiceKey(
                r.doc_type or extraction.DocType.INVOICE.value,
                r.supplier_key,
                r.number_key,
                r.currency,
                r.gross_total,
            ),
        )
        for r in runs
        if r.document_id not in rejected
    ]


async def _supplier_totals(
    session: AsyncSession, key: InvoiceKey, document_id: UUID, owner_id: UUID | None
) -> list[Decimal]:
    run = _latest_runs_of_other_documents(document_id, owner_id)
    rows = (
        await session.execute(
            select(run.document_id, run.gross_total)
            .where(
                run.supplier_key == key.supplier_key,
                run.currency.is_not_distinct_from(key.currency),
                run.gross_total.is_not(None),
            )
            .order_by(run.created_at.desc(), run.id.desc())
            .limit(ANOMALY_HISTORY_SIZE)
        )
    ).all()
    # Rejected documents are not part of the history; the window shrinks slightly instead.
    rejected = await review.rejected_documents(session, {row.document_id for row in rows})
    return [
        row.gross_total
        for row in rows
        if row.gross_total is not None and row.document_id not in rejected
    ]
