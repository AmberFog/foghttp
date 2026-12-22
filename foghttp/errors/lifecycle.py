__all__ = ("ClientClosedError", "LifecycleError", "UnclosedClientError")

from .base import FogHTTPError


class LifecycleError(FogHTTPError):
    """FogHTTP raises this error when you use a client in an incorrect lifecycle state."""


class ClientClosedError(LifecycleError):
    """FogHTTP raises this error when you use a closed client."""


class UnclosedClientError(ResourceWarning):
    """FogHTTP gives this warning when Python finalizes an open client in the process that made the client."""
