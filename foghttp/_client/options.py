__all__ = ("ClientOptions", "validate_client_options")

from dataclasses import dataclass, field

from .. import opentelemetry, policy, telemetry, timeouts
from .._validation import boolean, callables
from ..auth import Auth
from ..headers import HeaderSource
from ..lifecycle_debug import AsyncLifecycleDebugConfig
from ..limits import Limits
from ..messages import (
    HTTP_VERSION_UNSUPPORTED,
    MAX_REDIRECTS_INVALID,
)
from ..tls import TLSConfig
from ..types import HttpVersions, JSONCodec, QueryParams
from ..url import URL
from .runtime.validation import validate_runtime_options


@dataclass(frozen=True, slots=True)
class ClientOptions:
    base_url: str | URL | None
    headers: HeaderSource
    params: QueryParams
    limits: Limits | None
    timeouts: timeouts.Timeouts | None
    http_versions: HttpVersions
    follow_redirects: bool
    max_redirects: int
    cookies: bool
    trust_env: bool
    proxy: str | URL | None
    tls: TLSConfig | None
    runtime: str | None
    runtime_workers: int | None
    policy_hooks: policy.TransportPolicyHooks | None
    retry: policy.RetryPolicy | None
    ssrf: policy.SSRFPolicy | None
    telemetry: telemetry.TelemetryConfig | None
    lifecycle_debug: AsyncLifecycleDebugConfig | None
    auth: Auth = field(default=None, repr=False)
    json_codec: JSONCodec | None = field(default=None, repr=False)
    auto_accept_encoding: bool = False
    tracing: opentelemetry.OpenTelemetryTracing | None = None


def validate_client_options(options: ClientOptions) -> None:
    if options.json_codec is not None:
        _validate_json_codec(options.json_codec)
    tracing: object = options.tracing
    if tracing is not None and not isinstance(tracing, opentelemetry.OpenTelemetryTracing):
        msg = "tracing must be an OpenTelemetryTracing instance or None"
        raise TypeError(msg)
    boolean.validate_bool(options.auto_accept_encoding, name="auto_accept_encoding")
    if options.max_redirects < 0:
        raise ValueError(MAX_REDIRECTS_INVALID)
    validate_runtime_options(
        runtime=options.runtime,
        runtime_workers=options.runtime_workers,
    )
    if options.http_versions and options.http_versions != ["HTTP/1.1"]:
        raise NotImplementedError(HTTP_VERSION_UNSUPPORTED)


def _validate_json_codec(codec: JSONCodec) -> None:
    for name in ("encode", "decode"):
        method = getattr(codec, name, None)
        if not callable(method) or callables.is_async_callable(method):
            msg = f"json_codec.{name} must be a synchronous callable"
            raise TypeError(msg)
