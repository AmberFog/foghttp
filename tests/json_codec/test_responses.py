import gc
from unittest.mock import Mock, call
import weakref

import pytest

import foghttp
from tests.client_retry.constants import STATUS_THEN_OK_PATH
from tests.client_retry.server import RetryTestServer
from tests.client_streaming.streaming_history_sources import start_streaming_history_server


def test_response_keeps_decoder_without_retaining_client_or_changing_value_semantics(
    codec: Mock,
    sync_http_server: str,
) -> None:
    with foghttp.Client(json_codec=codec) as client:
        client_ref = weakref.ref(client)
        response = client.get(sync_http_server)
    del client
    gc.collect()
    assert client_ref() is None

    plain = foghttp.Response(
        status_code=response.status_code,
        headers=response.headers,
        content=response.content,
        url=response.url,
        request=response.request,
        http_version=response.http_version,
        elapsed=response.elapsed,
    )
    assert plain == response
    assert repr(plain) == repr(response)
    assert plain.json()["request_line"] == "GET / HTTP/1.1"
    assert response.json() is codec.decode.return_value
    codec.decode.assert_called_once_with(response.content)


async def test_retry_replays_bytes_and_decodes_lazily_after_client_close(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    retry_server: RetryTestServer,
) -> None:
    encoded = b'{"value":"custom"}'
    url = retry_server.url + STATUS_THEN_OK_PATH
    codec.encode.return_value = encoded
    codec.decode.side_effect = ["first", "second"]
    if isinstance(client, foghttp.AsyncClient):
        response = await client.post(url, json=0)
        await client.aclose()
    else:
        response = client.post(url, json=0)
        client.close()

    codec.encode.assert_called_once_with(0)
    codec.decode.assert_not_called()
    assert [attempt.body for attempt in retry_server.snapshot().requests] == [encoded, encoded]
    assert response.content == encoded
    assert response.json() == "first"
    assert response.json() == "second"
    assert codec.decode.call_args_list == [call(encoded), call(encoded)]


async def test_stream_history_retains_decoder_for_each_redirect(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
) -> None:
    bodies = (b'{"hop":1}', b'{"hop":2}')
    codec.decode.side_effect = bytes
    with start_streaming_history_server(bodies) as server:
        if isinstance(client, foghttp.AsyncClient):
            async with client.stream("GET", server.start_url) as response:
                history = response.history
        else:
            with client.stream("GET", server.start_url) as response:
                history = response.history

    codec.decode.assert_not_called()
    assert tuple(hop.json() for hop in history) == bodies
    assert codec.decode.call_args_list == [call(body) for body in bodies]
    codec.encode.assert_not_called()


async def test_decode_error_is_propagated_without_fallback_or_retry(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    retry_server: RetryTestServer,
) -> None:
    error = ValueError("custom decoder failed")
    codec.decode.side_effect = error
    body = b'{"valid":true}'
    if isinstance(client, foghttp.AsyncClient):
        response = await client.post(retry_server.url, content=body)
    else:
        response = client.post(retry_server.url, content=body)

    with pytest.raises(ValueError, match="custom decoder failed") as caught:
        response.json()

    assert caught.value is error
    codec.decode.assert_called_once_with(body)
    codec.encode.assert_not_called()
    assert len(retry_server.snapshot().requests) == 1
