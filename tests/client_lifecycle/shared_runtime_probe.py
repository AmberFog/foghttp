"""Exercise the first shared transport in a fresh interpreter."""

import asyncio
import os
import sys

import pytest

import foghttp
from foghttp._client.runtime.constants import RUNTIME_WORKERS_ENV
from foghttp.status_codes.success import OK

from .fork_actions import request_with_new_async_client, request_with_new_sync_client, request_with_sync_client


SHARED_WORKERS_ENV = "FOGHTTP_SHARED_RUNTIME_WORKERS"
_INVALID_WORKERS = rf"^{SHARED_WORKERS_ENV} must be an integer between 1 and 32$"


def check_shared_runtime(url: str) -> None:
    os.environ.pop(RUNTIME_WORKERS_ENV, None)
    os.environ[SHARED_WORKERS_ENV] = "2"
    with foghttp.Client() as client:
        os.environ[SHARED_WORKERS_ENV] = "invalid"
        client.stats()
        with pytest.raises(foghttp.ConfigurationError, match=_INVALID_WORKERS):
            client.get(url)

        os.environ[SHARED_WORKERS_ENV] = "1"
        request_with_sync_client(client, url)

    os.environ[SHARED_WORKERS_ENV] = "0"
    request_with_new_async_client(url)


async def check_async_first_use(url: str) -> None:
    os.environ.pop(RUNTIME_WORKERS_ENV, None)
    os.environ[SHARED_WORKERS_ENV] = "0"
    async with foghttp.AsyncClient(trust_env=False) as client:
        with pytest.raises(foghttp.ConfigurationError, match=_INVALID_WORKERS):
            await client.get(url)

        os.environ[SHARED_WORKERS_ENV] = "2"
        if (await client.get(url)).status_code != OK:
            pytest.fail("async retry did not return HTTP 200")


def check_runtime_selection(url: str) -> None:
    os.environ[SHARED_WORKERS_ENV] = "33"
    os.environ.pop(RUNTIME_WORKERS_ENV, None)
    with foghttp.Client(runtime="dedicated") as dedicated:
        request_with_sync_client(dedicated, url)

    os.environ[RUNTIME_WORKERS_ENV] = "2"
    request_with_new_sync_client(url)

    os.environ[RUNTIME_WORKERS_ENV] = "invalid"
    with foghttp.Client(runtime_workers=1) as client:
        request_with_sync_client(client, url)

    with foghttp.Client(runtime="shared") as shared:
        with pytest.raises(foghttp.ConfigurationError, match=_INVALID_WORKERS):
            shared.get(url)

        os.environ[SHARED_WORKERS_ENV] = "32"
        request_with_sync_client(shared, url)


if __name__ == "__main__":
    if sys.argv[1] == "async-first":
        asyncio.run(check_async_first_use(sys.argv[2]))
    else:
        scenarios = {"lifecycle": check_shared_runtime, "selection": check_runtime_selection}
        scenarios[sys.argv[1]](sys.argv[2])
