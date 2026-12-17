import asyncio
from dataclasses import replace

import pytest

from foghttp import AsyncClient, Client, Limits, PoolTimeout, RequestError, Response
from tests.client_resources.helpers import wait_for_async_stats
from tests.streaming_decompression.payloads import EncodedResponse
from tests.streaming_decompression.server import start_decompression_server

from .constants import GZIP_HIGH_RATIO_PATH, GZIP_INVALID_CRC_PATH, GZIP_TRUNCATED_PATH, INTEGRITY_BODY
from .helpers import get_buffered
from .integrity_cases import GZIP_EXACT_LIMITS
from .payloads import GZIP_INTEGRITY_BODIES
from .server import ResponseDecompressionServer


async def test_full_queue_preserves_pending_gzip_and_recovers() -> None:
    gated = EncodedResponse(GZIP_INTEGRITY_BODIES[GZIP_HIGH_RATIO_PATH], gate_after=1)
    # The second decode can start before Python releases the first response's reservation.
    limits = replace(
        GZIP_EXACT_LIMITS,
        max_pending_requests=1,
        max_buffered_response_bytes=2 * len(INTEGRITY_BODY) + len(gated.body),
    )
    with start_decompression_server(gated) as server:
        async with AsyncClient(runtime="shared", limits=limits, trust_env=False) as client:
            async with asyncio.TaskGroup() as requests:
                active = requests.create_task(client.get(server.url))
                await wait_for_async_stats(client, lambda stats: stats.buffered_response_bytes == gated.gate_after)
                pending = requests.create_task(client.get(server.url))
                await wait_for_async_stats(client, lambda stats: stats.pending_requests == 1)

                with pytest.raises(PoolTimeout, match="request acquire queue is full") as caught:
                    await client.get(f"{server.url}/healthy")
                assert caught.value.phase == "pool_acquire"
                assert client.stats().pending_requests == 1
                server.release_tail.set()

            assert active.result().content == pending.result().content == INTEGRITY_BODY
            assert (await client.get(f"{server.url}/healthy")).content == b"healthy"
            stats = client.stats()
            assert stats.failed_requests == stats.pool_acquire_timeouts == 1
            assert stats.active_requests == stats.pending_requests == stats.buffered_response_bytes == 0
            assert stats.buffered_response_budget_rejections == 0


async def test_gzip_failure_and_recovery_preserve_peer_buffer_reservation(
    response_decompression_server: ResponseDecompressionServer,
    gzip_client: Client | AsyncClient,
) -> None:
    gated = EncodedResponse(GZIP_INTEGRITY_BODIES[GZIP_HIGH_RATIO_PATH], gate_after=1)
    with start_decompression_server(gated) as server:
        async with (
            AsyncClient(runtime="shared", limits=GZIP_EXACT_LIMITS, trust_env=False) as peer,
            asyncio.TaskGroup() as requests,
        ):
            waiting = requests.create_task(peer.get(server.url))
            await wait_for_async_stats(peer, lambda stats: stats.buffered_response_bytes == gated.gate_after)

            with pytest.raises(RequestError, match="failed to decode gzip response body"):
                await get_buffered(gzip_client, f"{response_decompression_server.url}{GZIP_INVALID_CRC_PATH}")
            recovery = await get_buffered(gzip_client, f"{response_decompression_server.url}{GZIP_HIGH_RATIO_PATH}")

            assert recovery.content == INTEGRITY_BODY
            stats = gzip_client.stats()
            assert stats.failed_requests == 1
            assert stats.active_requests == 0
            assert stats.pending_requests == 0
            assert stats.buffered_response_bytes == 0
            assert stats.buffered_response_budget_rejections == 0
            assert peer.stats().buffered_response_bytes == gated.gate_after

            server.release_tail.set()
            assert (await waiting).content == INTEGRITY_BODY
            completed = peer.stats()
            assert completed.failed_requests == 0
            assert completed.active_requests == 0
            assert completed.pending_requests == 0
            assert completed.buffered_response_bytes == 0


async def test_mixed_gzip_burst_releases_all_reservations(
    response_decompression_server: ResponseDecompressionServer,
) -> None:
    paths = (GZIP_HIGH_RATIO_PATH, GZIP_INVALID_CRC_PATH, GZIP_HIGH_RATIO_PATH, GZIP_TRUNCATED_PATH) * 2
    base = response_decompression_server.url
    limits = Limits(max_active_requests=len(paths), max_pending_requests=0)
    async with AsyncClient(runtime_workers=2, limits=limits, trust_env=False) as client:
        results = await asyncio.gather(*(client.get(base + path) for path in paths), return_exceptions=True)
        for path, result in zip(paths, results, strict=True):
            if path == GZIP_HIGH_RATIO_PATH:
                assert isinstance(result, Response)
                assert result.content == INTEGRITY_BODY
            else:
                assert type(result) is RequestError

        stats = client.stats()
        assert stats.total_requests == len(paths)
        assert stats.failed_requests == stats.response_body_aborted == len(paths) // 2
        assert stats.buffered_response_budget_rejections == 0
        assert stats.active_requests == stats.pending_requests == stats.buffered_response_bytes == 0
        assert (await client.get(base + GZIP_HIGH_RATIO_PATH)).content == INTEGRITY_BODY
