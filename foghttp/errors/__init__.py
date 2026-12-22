"""This package exports FogHTTP exceptions."""

__all__ = (
    "ClientClosedError",
    "ConfigurationError",
    "ConnectTimeout",
    "FogHTTPError",
    "HTTPStatusError",
    "LifecycleError",
    "NetworkError",
    "PoolTimeout",
    "ReadTimeout",
    "RequestError",
    "ResponseBodyBudgetExceededError",
    "ResponseBodyTooLargeError",
    "ResponseDecodingError",
    "ResponseError",
    "SSRFError",
    "SSRFViolationReason",
    "TimeoutError",
    "UnclosedClientError",
    "WriteTimeout",
)

from .base import FogHTTPError, NetworkError, RequestError
from .configuration import ConfigurationError
from .lifecycle import ClientClosedError, LifecycleError, UnclosedClientError
from .response import (
    HTTPStatusError,
    ResponseBodyBudgetExceededError,
    ResponseBodyTooLargeError,
    ResponseDecodingError,
    ResponseError,
)
from .ssrf import SSRFError, SSRFViolationReason
from .timeout import ConnectTimeout, PoolTimeout, ReadTimeout, TimeoutError, WriteTimeout
