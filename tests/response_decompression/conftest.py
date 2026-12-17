from collections.abc import AsyncIterator, Iterator
from functools import partial

import pytest

from foghttp import AsyncClient, Client, Limits

from .integrity_cases import GZIP_EXACT_LIMITS
from .server import ResponseDecompressionServer, start_response_decompression_server


@pytest.fixture
def response_decompression_server() -> Iterator[ResponseDecompressionServer]:
    with start_response_decompression_server() as server:
        yield server


@pytest.fixture
def gzip_limits() -> Limits:
    return GZIP_EXACT_LIMITS


@pytest.fixture(
    params=[
        pytest.param(partial(Client, runtime="shared"), id="sync"),
        pytest.param(partial(AsyncClient, runtime="shared"), id="async-shared"),
        pytest.param(partial(AsyncClient, runtime_workers=1), id="async-single-worker"),
        pytest.param(partial(AsyncClient, runtime_workers=2), id="async-multi-worker"),
    ],
)
async def gzip_client(request: pytest.FixtureRequest, gzip_limits: Limits) -> AsyncIterator[Client | AsyncClient]:
    client: Client | AsyncClient = request.param(limits=gzip_limits, follow_redirects=True, trust_env=False)
    if isinstance(client, Client):
        with client:
            yield client
    else:
        async with client:
            yield client
