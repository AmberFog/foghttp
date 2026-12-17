import pytest

from foghttp import AsyncClient, Client, FogHTTPError
from foghttp.status_codes.redirect import FOUND
from foghttp.status_codes.success import OK
from tests.client_keepalive.assertions import assert_reused_connection_stats

from .constants import DECOMPRESSED_BODY, GZIP_ENCODING_PATH, GZIP_HIGH_RATIO_PATH, GZIP_REDIRECT_PATH, INTEGRITY_BODY
from .helpers import get_buffered
from .integrity_cases import GZIP_FAILURES
from .server import ResponseDecompressionServer


async def test_buffered_gzip_accepts_exact_body_and_transient_budget(
    response_decompression_server: ResponseDecompressionServer,
    gzip_client: Client | AsyncClient,
) -> None:
    response = await get_buffered(gzip_client, f"{response_decompression_server.url}{GZIP_HIGH_RATIO_PATH}")
    stats = gzip_client.stats()

    assert response.status_code == OK
    assert response.content == INTEGRITY_BODY
    assert stats.buffered_response_bytes == 0
    assert stats.buffered_response_budget_rejections == 0


async def test_buffered_gzip_preserves_decoded_redirect_history(
    response_decompression_server: ResponseDecompressionServer,
    gzip_client: Client | AsyncClient,
) -> None:
    response = await get_buffered(gzip_client, f"{response_decompression_server.url}{GZIP_REDIRECT_PATH}")

    assert response.status_code == OK
    assert response.content == DECOMPRESSED_BODY
    assert len(response.history) == 1
    redirect = response.history[0]
    assert redirect.status_code == FOUND
    assert redirect.content == INTEGRITY_BODY
    assert "content-encoding" not in redirect.headers
    assert "content-length" not in redirect.headers
    assert gzip_client.stats().buffered_response_bytes == 0


@pytest.mark.parametrize(("path", "gzip_limits", "expected_error", "rejections"), GZIP_FAILURES)
async def test_buffered_gzip_failure_releases_slot_and_reuses_connection(
    response_decompression_server: ResponseDecompressionServer,
    gzip_client: Client | AsyncClient,
    path: str,
    expected_error: type[FogHTTPError],
    rejections: int,
) -> None:
    with pytest.raises(expected_error) as caught:
        await get_buffered(gzip_client, f"{response_decompression_server.url}{path}")

    failed = gzip_client.stats()
    assert type(caught.value) is expected_error
    assert failed.failed_requests == 1
    assert failed.active_requests == 0
    assert failed.pending_requests == 0
    assert failed.buffered_response_bytes == 0
    assert failed.buffered_response_budget_rejections == rejections
    assert failed.response_body_aborted == 1
    assert_reused_connection_stats(failed, expected_request_count=1)

    recovery = await get_buffered(gzip_client, f"{response_decompression_server.url}{GZIP_ENCODING_PATH}")
    stats = gzip_client.stats()
    assert recovery.status_code == OK
    assert recovery.content == DECOMPRESSED_BODY
    assert stats.connections_opened == 1
    assert stats.connections_reused == 1
    assert stats.failed_requests == 1
    assert stats.active_requests == 0
    assert stats.pending_requests == 0
    assert stats.buffered_response_bytes == 0
    assert stats.buffered_response_budget_rejections == rejections
