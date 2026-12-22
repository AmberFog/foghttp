__all__ = ("ConnectTimeout", "PoolTimeout", "ReadTimeout", "TimeoutError", "WriteTimeout")

from ..timeout_diagnostics import TimeoutDiagnostic, TimeoutPhase
from .base import RequestError


class TimeoutError(RequestError):
    """A timeout occurred for a request or a request phase."""

    def __init__(
        self,
        message: str = "",
        *,
        diagnostic: TimeoutDiagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic

    @property
    def phase(self) -> TimeoutPhase | None:
        return None if self.diagnostic is None else self.diagnostic.phase

    @property
    def elapsed(self) -> float | None:
        return None if self.diagnostic is None else self.diagnostic.elapsed

    @property
    def timeout(self) -> float | None:
        return None if self.diagnostic is None else self.diagnostic.timeout

    @property
    def origin(self) -> str | None:
        return None if self.diagnostic is None else self.diagnostic.origin

    @property
    def redirect_hop(self) -> int | None:
        return None if self.diagnostic is None else self.diagnostic.redirect_hop


class ConnectTimeout(TimeoutError):
    """This exception is only for connection timeouts. The connector can raise NetworkError."""


class ReadTimeout(TimeoutError):
    """A timeout occurred while FogHTTP waited for the next frame of the response body."""


class WriteTimeout(TimeoutError):
    """A timeout occurred while FogHTTP sent the body or waited for the next chunk."""


class PoolTimeout(TimeoutError):
    """The pending queue was full, or a timeout occurred before a request slot or a connection slot was available."""
