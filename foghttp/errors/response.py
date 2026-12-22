__all__ = (
    "HTTPStatusError",
    "ResponseBodyBudgetExceededError",
    "ResponseBodyTooLargeError",
    "ResponseDecodingError",
    "ResponseError",
)

from typing import TYPE_CHECKING

from .base import FogHTTPError


if TYPE_CHECKING:
    from ..retry_trace import RetryTrace


class ResponseError(FogHTTPError):
    """This is the base exception for errors in response processing."""


class ResponseBodyTooLargeError(ResponseError):
    """The byte count for a buffered body or a decoded stream layer is more than the applicable limit."""


class ResponseBodyBudgetExceededError(ResponseError):
    """The total memory necessary for buffered responses or for stream decoders is more than the applicable limit."""


class ResponseDecodingError(ResponseError):
    """You enabled content decoding for a stream and FogHTTP cannot decode the content."""


class HTTPStatusError(ResponseError):
    """For buffered and streaming responses, raise_for_status() raises this error for status codes 400 thru 599."""

    def __init__(
        self,
        message: str,
        *,
        response: object,
        retry_trace: "RetryTrace | None" = None,
    ) -> None:
        super().__init__(message)
        self.response = response
        self._retry_trace = retry_trace
