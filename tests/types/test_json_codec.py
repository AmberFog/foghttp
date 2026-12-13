import json
from typing import Any, assert_type

import foghttp


class CustomCodec:
    def encode(self, payload: object) -> bytes:
        return json.dumps(payload, sort_keys=True).encode()

    def decode(self, body: bytes) -> dict[str, Any]:
        return dict(json.loads(body))


async def test_codec_accepts_structural_implementations() -> None:
    codec: foghttp.JSONCodec = CustomCodec()
    assert_type(codec.encode({}), bytes)
    assert_type(codec.decode(b"{}"), Any)

    with foghttp.Client(json_codec=codec) as client:
        request = client.build_request("POST", "https://example.invalid", json={"z": 1, "a": 2})
    async with foghttp.AsyncClient(json_codec=codec) as async_client:
        other = async_client.build_request("POST", "https://example.invalid", json={"z": 1, "a": 2})

    assert request.content == other.content == b'{"a": 2, "z": 1}'
