__all__ = ("JSONCodec",)

from typing import Any, Protocol


class JSONCodec(Protocol):
    """Synchronous JSON serialization for a client and its buffered responses."""

    def encode(self, value: object, /) -> bytes: ...

    def decode(self, data: bytes, /) -> Any: ...
