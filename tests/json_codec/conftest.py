__all__ = ("retry_server",)

from collections.abc import AsyncIterator
from unittest.mock import Mock

import pytest

import foghttp
from tests.client_retry.conftest import retry_server


@pytest.fixture
def codec() -> Mock:
    return Mock(spec_set=foghttp.JSONCodec)


@pytest.fixture(params=[foghttp.Client, foghttp.AsyncClient], ids=["sync", "async"])
async def client(request: pytest.FixtureRequest, codec: Mock) -> AsyncIterator[foghttp.Client | foghttp.AsyncClient]:
    retry = foghttp.RetryPolicy(retries=1, methods=("POST",), backoff=0, jitter=0)
    if request.param is foghttp.Client:
        with foghttp.Client(json_codec=codec, follow_redirects=True, retry=retry) as sync_client:
            yield sync_client
    else:
        async with foghttp.AsyncClient(json_codec=codec, follow_redirects=True, retry=retry) as async_client:
            yield async_client
