from datetime import UTC, datetime, timedelta
from uuid import uuid7

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import public
from app.modules.documents.domain import DocumentSource, DocumentStatus
from app.modules.documents.models import StatusHistory
from app.modules.documents.tests.factories import PDF, add_document
from app.modules.documents.tests.fakes import InMemoryFileStorage


async def test_list_returns_newest_first_with_total(
    client: AsyncClient, session: AsyncSession
) -> None:
    documents = [await add_document(session, filename=f"{i}.pdf") for i in range(3)]

    response = await client.get("/api/documents", params={"limit": 2})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [str(documents[2].id), str(documents[1].id)]
    assert body["items"][0]["filename"] == "2.pdf"
    assert body["items"][0]["status"] == "received"

    rest = (await client.get("/api/documents", params={"limit": 2, "offset": 2})).json()
    assert [item["id"] for item in rest["items"]] == [str(documents[0].id)]


async def test_list_filters_by_status(client: AsyncClient, session: AsyncSession) -> None:
    await add_document(session, status=DocumentStatus.RECEIVED)
    review = await add_document(session, status=DocumentStatus.NEEDS_REVIEW)
    failed = await add_document(session, status=DocumentStatus.FAILED)

    response = await client.get("/api/documents", params={"status": ["needs_review", "failed"]})

    body = response.json()
    assert body["total"] == 2
    assert {item["id"] for item in body["items"]} == {str(review.id), str(failed.id)}


async def test_list_filters_by_source_and_change_time(
    client: AsyncClient, session: AsyncSession
) -> None:
    await add_document(session)
    old = await add_document(session, source=DocumentSource.API)
    recent = await add_document(session, source=DocumentSource.API)
    now = datetime.now(UTC)
    old.updated_at = now - timedelta(days=2)
    recent.updated_at = now
    await session.flush()

    by_source = (await client.get("/api/documents", params={"source": "api"})).json()
    assert {item["id"] for item in by_source["items"]} == {str(old.id), str(recent.id)}
    assert by_source["items"][0]["source"] == "api"

    since = (now - timedelta(days=1)).isoformat()
    changed = await client.get("/api/documents", params={"source": "api", "updated_since": since})
    assert [item["id"] for item in changed.json()["items"]] == [str(recent.id)]


async def test_list_searches_file_names(client: AsyncClient, session: AsyncSession) -> None:
    march = await add_document(session, filename="Invoice_March.pdf")
    await add_document(session, filename="act-april.pdf")
    percent = await add_document(session, filename="100%_paid.pdf")

    found = (await client.get("/api/documents", params={"q": " invoice_m "})).json()
    assert [item["id"] for item in found["items"]] == [str(march.id)]

    literal = (await client.get("/api/documents", params={"q": "%"})).json()
    assert [item["id"] for item in literal["items"]] == [str(percent.id)]

    underscore = (await client.get("/api/documents", params={"q": "e_m"})).json()
    assert [item["id"] for item in underscore["items"]] == [str(march.id)]


async def test_list_filters_by_type_counterparty_and_receipt_time(
    client: AsyncClient, session: AsyncSession
) -> None:
    supplier = uuid7()
    invoice = await add_document(session)
    invoice.doc_type, invoice.counterparty_id = "invoice", supplier
    contract = await add_document(session)
    contract.doc_type, contract.counterparty_id = "contract", supplier
    act = await add_document(session)
    act.doc_type = "act"
    now = datetime.now(UTC)
    invoice.created_at = now - timedelta(days=10)
    contract.created_at = now - timedelta(days=3)
    act.created_at = now
    await session.flush()

    by_type = (await client.get("/api/documents", params={"doc_type": ["invoice", "act"]})).json()
    assert {item["id"] for item in by_type["items"]} == {str(invoice.id), str(act.id)}

    by_counterparty = await client.get("/api/documents", params={"counterparty_id": str(supplier)})
    assert {item["id"] for item in by_counterparty.json()["items"]} == {
        str(invoice.id),
        str(contract.id),
    }

    window = {
        "received_from": (now - timedelta(days=5)).isoformat(),
        "received_before": (now - timedelta(days=1)).isoformat(),
    }
    in_window = (await client.get("/api/documents", params=window)).json()
    assert [item["id"] for item in in_window["items"]] == [str(contract.id)]


async def test_list_rejects_unknown_status_and_bad_limit(client: AsyncClient) -> None:
    assert (await client.get("/api/documents", params={"status": "nope"})).status_code == 422
    assert (await client.get("/api/documents", params={"source": "fax"})).status_code == 422
    assert (await client.get("/api/documents", params={"limit": 0})).status_code == 422
    assert (await client.get("/api/documents", params={"limit": 201})).status_code == 422


async def test_get_returns_details_with_history(client: AsyncClient, session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.EXTRACTING)
    session.add_all(
        [
            StatusHistory(document_id=document.id, to_status=DocumentStatus.RECEIVED),
            StatusHistory(
                document_id=document.id,
                from_status=DocumentStatus.RECEIVED,
                to_status=DocumentStatus.EXTRACTING,
            ),
        ]
    )
    await session.flush()

    response = await client.get(f"/api/documents/{document.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(document.id)
    assert body["status"] == "extracting"
    assert [(h["from_status"], h["to_status"]) for h in body["history"]] == [
        (None, "received"),
        ("received", "extracting"),
    ]


async def test_get_unknown_document_is_404(client: AsyncClient) -> None:
    assert (await client.get(f"/api/documents/{uuid7()}")).status_code == 404
    assert (await client.get("/api/documents/not-a-uuid")).status_code == 404


async def test_file_is_served_inline_with_original_name(
    client: AsyncClient, session: AsyncSession, storage: InMemoryFileStorage
) -> None:
    document = await add_document(session, filename="Счёт 42.pdf", data=PDF)
    await storage.put(document.file_key, PDF, "application/pdf")

    response = await client.get(f"/api/documents/{document.id}/file")

    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        "inline; filename*=UTF-8''%D0%A1%D1%87%D1%91%D1%82%2042.pdf"
    )

    download = await client.get(f"/api/documents/{document.id}/file", params={"download": True})
    assert download.headers["content-disposition"].startswith("attachment;")


async def test_file_of_unknown_document_is_404(client: AsyncClient) -> None:
    assert (await client.get(f"/api/documents/{uuid7()}/file")).status_code == 404


async def test_public_get_document(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.VALIDATING)

    info = await public.get_document(session, document.id)

    assert info is not None
    assert info.file_key == document.file_key
    assert info.status is DocumentStatus.VALIDATING
    assert await public.get_document(session, uuid7()) is None
