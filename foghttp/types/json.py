__all__ = ("JSONCodec",)

from abc import abstractmethod
from typing import Any, Protocol


class JSONCodec(Protocol):
    """This protocol is for synchronous JSON encoding and decoding in a client and its buffered responses."""

    @abstractmethod
    def encode(self, value: object, /) -> bytes: ...

    @abstractmethod
    def decode(self, data: bytes, /) -> Any: ...
