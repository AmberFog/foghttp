__all__ = ("ConfigurationError",)

from .base import FogHTTPError


class ConfigurationError(FogHTTPError, ValueError):
    """FogHTTP could not configure the transport or OpenTelemetry tracing."""
