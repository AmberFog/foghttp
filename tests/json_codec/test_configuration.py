from collections.abc import AsyncIterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import foghttp
from foghttp.messages import BODY_PARAMETER_CONFLICT


@pytest.mark.parametrize("client_type", [foghttp.Client, foghttp.AsyncClient])
@pytest.mark.parametrize(
    ("codec", "method"),
    [
        (object(), "encode"),
        (SimpleNamespace(encode=bytes), "decode"),
        (SimpleNamespace(encode=None, decode=str), "encode"),
        (SimpleNamespace(encode=bytes, decode="secret"), "decode"),
        (SimpleNamespace(encode=AsyncMock(), decode=str), "encode"),
        (SimpleNamespace(encode=bytes, decode=AsyncMock()), "decode"),
    ],
)
def test_invalid_codec_fails_at_construction(
    client_type: type[foghttp.Client | foghttp.AsyncClient],
    codec: object,
    method: str,
) -> None:
    with pytest.raises(TypeError, match=rf"json_codec\.{method}") as error:
        client_type(json_codec=codec)

    assert "secret" not in str(error.value)


def test_conflicting_body_sources_fail_before_encoding(codec: Mock) -> None:
    with foghttp.Client(json_codec=codec) as client, pytest.raises(ValueError, match=BODY_PARAMETER_CONFLICT):
        client.build_request("POST", "https://example.invalid", json={}, data={})

    codec.encode.assert_not_called()


def test_hidden_coroutines_are_rejected_and_closed(codec: Mock, sync_http_server: str) -> None:
    codec.encode.return_value = AsyncMock()()
    codec.decode.return_value = AsyncMock()()
    with foghttp.Client(json_codec=codec) as client:
        with pytest.raises(TypeError, match="must return bytes"):
            client.build_request("POST", sync_http_server, json=[])
        response = client.get(sync_http_server)

    with pytest.raises(TypeError, match="must be synchronous"):
        response.json()

    assert codec.encode.return_value.cr_frame is None
    assert codec.decode.return_value.cr_frame is None


def test_sync_wrapper_cannot_return_async_generator(codec: Mock, sync_http_server: str) -> None:
    async def items() -> AsyncIterator[int]:
        yield 1

    codec.decode.return_value = items()
    with foghttp.Client(json_codec=codec) as client:
        response = client.get(sync_http_server)

    with pytest.raises(TypeError, match="must be synchronous"):
        response.json()
