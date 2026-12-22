__all__ = ("FogHTTPError", "NetworkError", "RequestError")

from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from ..retry_trace import RetryTrace


class FogHTTPError(Exception):
    """This class is the base exception for all FogHTTP errors."""

    _retry_trace: "RetryTrace | None" = None

    @property
    def retry_trace(self) -> "RetryTrace | None":
        return self._retry_trace


class RequestError(FogHTTPError):
    """FogHTTP raises this error when it cannot complete a request."""


class NetworkError(RequestError):
    """A transport failure occurred before the response headers were available."""
