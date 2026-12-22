__all__ = ("TelemetryHookError",)

from ..errors.base import FogHTTPError


class TelemetryHookError(FogHTTPError):
    """The telemetry sink raised an exception with on_hook_error="raise".

    If a request error or cancellation occurred first, FogHTTP keeps the request error or
    cancellation.
    """
