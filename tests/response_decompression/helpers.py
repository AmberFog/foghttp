__all__ = ("budget_below_decoding_transient_size", "get_buffered")

from foghttp import AsyncClient, Client, Response

from .constants import DECODED_TOO_LARGE_BODY
from .payloads import gzip_body


def budget_below_decoding_transient_size() -> int:
    encoded_size = len(gzip_body(DECODED_TOO_LARGE_BODY))
    decoded_size = len(DECODED_TOO_LARGE_BODY)
    return encoded_size + decoded_size - 1


async def get_buffered(client: Client | AsyncClient, url: str) -> Response:
    return await client.get(url) if isinstance(client, AsyncClient) else client.get(url)
