from http import HTTPStatus
import json
from typing import Any
from unittest.mock import MagicMock, Mock, call

import pytest

import foghttp
from tests.client_retry.server import RetryTestServer


@pytest.mark.parametrize("status", [HTTPStatus.TEMPORARY_REDIRECT, HTTPStatus.PERMANENT_REDIRECT])
async def test_prepared_json_survives_same_origin_redirect_with_another_client(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    sync_http_server: str,
    status: int,
) -> None:
    url = f"{sync_http_server}/redirect/{status}"
    source = Mock(spec_set=foghttp.JSONCodec)
    payload = object()
    encoded = b'{"custom":true}'
    source.encode.return_value = encoded
    with foghttp.Client(json_codec=source) as builder:
        request = builder.build_request("POST", url, json=payload)
    assert request.content == encoded
    assert request.headers["content-type"] == "application/json"

    response = await client.send(request) if isinstance(client, foghttp.AsyncClient) else client.send(request)

    assert response.status_code == HTTPStatus.OK
    assert json.loads(response.content)["body"].encode() == encoded
    source.encode.assert_called_once_with(payload)
    codec.encode.assert_not_called()
    codec.decode.assert_not_called()
    assert len(response.history) == 1
    redirect = response.history[0]
    assert redirect.status_code == status
    assert redirect.json() is codec.decode.return_value
    assert response.json() is codec.decode.return_value
    assert codec.decode.call_args_list == [call(b""), call(response.content)]
    source.decode.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"json": None}, id="no-body"),
        pytest.param({"content": b"raw"}, id="raw"),
        pytest.param({"data": {"field": "value"}}, id="form"),
        pytest.param({"files": {"file": ("message.txt", b"raw")}}, id="multipart"),
    ],
)
def test_non_json_bodies_bypass_codec(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    body: dict[str, Any],
) -> None:
    client.build_request("POST", "https://example.invalid", **body)

    codec.encode.assert_not_called()
    codec.decode.assert_not_called()


@pytest.mark.parametrize(
    "invalid_result",
    [None, "text", MagicMock(spec=bytes)],
    ids=["exception", "text-result", "not-real-bytes"],
)
async def test_encoding_failure_prevents_network_calls(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    retry_server: RetryTestServer,
    *,
    invalid_result: object,
) -> None:
    error = ValueError("custom encoder failed")
    if invalid_result is not None:
        codec.encode.return_value = invalid_result
    else:
        codec.encode.side_effect = error

    expected_error = TypeError if invalid_result is not None else ValueError
    payload = False
    if isinstance(client, foghttp.AsyncClient):
        with pytest.raises(expected_error) as caught:
            await client.post(retry_server.url, json=payload)
    else:
        with pytest.raises(expected_error) as caught:
            client.post(retry_server.url, json=payload)

    if invalid_result is not None:
        assert "must return bytes" in str(caught.value)
    else:
        assert caught.value is error
    codec.encode.assert_called_once_with(payload)
    assert client.stats().total_requests == 0
    assert retry_server.snapshot().requests == ()
