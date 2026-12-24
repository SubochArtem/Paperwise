from collections.abc import AsyncIterator, Iterator

import pytest
from botocore.exceptions import ClientError
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

from app.infrastructure.s3 import S3FileStorage, open_s3_storage
from app.shared.config import Settings


@pytest.fixture(scope="module")
def s3_endpoint_url() -> Iterator[str]:
    container = (
        DockerContainer("chrislusf/seaweedfs:4.56")
        .with_command("server -s3 -s3.port=8333")
        .with_exposed_ports(8333)
        .waiting_for(HttpWaitStrategy(8333, "/healthz").for_status_code(200))
    )
    with container:
        host = container.get_container_host_ip()
        yield f"http://{host}:{container.get_exposed_port(8333)}"


@pytest.fixture
async def storage(s3_endpoint_url: str) -> AsyncIterator[S3FileStorage]:
    settings = Settings(app_env="test", s3_endpoint_url=s3_endpoint_url, s3_bucket="test-bucket")
    async with open_s3_storage(settings) as storage:
        yield storage


async def test_put_and_get_roundtrip(storage: S3FileStorage) -> None:
    await storage.put("documents/ab/abc", b"%PDF-1.7", "application/pdf")

    assert await storage.get("documents/ab/abc") == b"%PDF-1.7"


async def test_delete_removes_object_and_ignores_missing(storage: S3FileStorage) -> None:
    await storage.put("documents/cd/cde", b"%PDF-1.7", "application/pdf")

    await storage.delete("documents/cd/cde")
    await storage.delete("documents/cd/cde")

    with pytest.raises(ClientError):
        await storage.get("documents/cd/cde")


async def test_ensure_bucket_is_idempotent(storage: S3FileStorage) -> None:
    await storage.ensure_bucket()
    await storage.ensure_bucket()
