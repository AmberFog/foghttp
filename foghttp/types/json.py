__all__ = ("JSONCodec",)

from abc import abstractmethod
from typing import Any, Protocol


class JSONCodec(Protocol):
    """Synchronous JSON serialization for a client and its buffered responses."""

    @abstractmethod
    def encode(self, value: object, /) -> bytes: ...

    @abstractmethod
    def decode(self, data: bytes, /) -> Any: ...
