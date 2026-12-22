"""This package contains the public API for FogHTTP."""

__all__ = (
    "URL",
    "AsyncClient",
    "AsyncLifecycleDebugConfig",
    "AsyncLifecycleDebugRequest",
    "AsyncLifecycleDebugRequestMode",
    "AsyncLifecycleDebugSnapshot",
    "AsyncStreamResponse",
    "Auth",
    "AuthHook",
    "AuthRequest",
    "Client",
    "ClientClosedError",
    "ConfigurationError",
    "ConnectTimeout",
    "FogHTTPError",
    "HTTPStatusError",
    "Headers",
    "JSONCodec",
    "LifecycleError",
    "Limits",
    "NetworkError",
    "OriginPoolDiagnostics",
    "OriginPressureState",
    "PoolBlockingReason",
    "PoolDiagnostics",
    "PoolTimeout",
    "ProxyDiagnostics",
    "ProxyEndpointDiagnostics",
    "ReadTimeout",
    "Request",
    "RequestError",
    "RequestExtensions",
    "RequestInfo",
    "Response",
    "ResponseBodyBudgetExceededError",
    "ResponseBodyTooLargeError",
    "ResponseDecodingError",
    "ResponseError",
    "RetryAttempt",
    "RetryConditions",
    "RetryPolicy",
    "RetryTrace",
    "RetryTraceOutcome",
    "SSRFError",
    "SSRFPolicy",
    "SSRFViolationReason",
    "StreamResponse",
    "StructuredLoggingTelemetrySink",
    "TLSConfig",
    "TelemetryConfig",
    "TelemetryEvent",
    "TelemetryEventSink",
    "TelemetryEventType",
    "TelemetryHookError",
    "TelemetryHookErrorPolicy",
    "TelemetryRequestMode",
    "TelemetryRequestOutcome",
    "TelemetryRetryDecision",
    "TelemetryRetryReason",
    "TimeoutDiagnostic",
    "TimeoutError",
    "TimeoutPhase",
    "Timeouts",
    "TransportPolicyBodyState",
    "TransportPolicyHooks",
    "TransportPolicyRequest",
    "TransportPolicyRequestHook",
    "TransportPolicyResponse",
    "TransportPolicyResponseHook",
    "TransportState",
    "TransportStats",
    "UnclosedClientError",
    "WriteTimeout",
)

from .async_client import AsyncClient
from .auth import Auth, AuthHook, AuthRequest
from .client import Client
from .errors.base import (
    FogHTTPError,
    NetworkError,
    RequestError,
)
from .errors.configuration import ConfigurationError
from .errors.lifecycle import (
    ClientClosedError,
    LifecycleError,
    UnclosedClientError,
)
from .errors.response import (
    HTTPStatusError,
    ResponseBodyBudgetExceededError,
    ResponseBodyTooLargeError,
    ResponseDecodingError,
    ResponseError,
)
from .errors.ssrf import SSRFError, SSRFViolationReason
from .errors.timeout import (
    ConnectTimeout,
    PoolTimeout,
    ReadTimeout,
    TimeoutError,
    WriteTimeout,
)
from .headers import Headers
from .lifecycle_debug import (
    AsyncLifecycleDebugConfig,
    AsyncLifecycleDebugRequest,
    AsyncLifecycleDebugRequestMode,
    AsyncLifecycleDebugSnapshot,
)
from .limits import Limits
from .policy import (
    TransportPolicyBodyState,
    TransportPolicyHooks,
    TransportPolicyRequest,
    TransportPolicyRequestHook,
    TransportPolicyResponse,
    TransportPolicyResponseHook,
)
from .pool_diagnostics import OriginPoolDiagnostics, PoolBlockingReason, PoolDiagnostics
from .proxy_diagnostics import ProxyDiagnostics, ProxyEndpointDiagnostics
from .request import Request
from .request_extensions import RequestExtensions
from .request_info import RequestInfo
from .response import Response
from .retry import RetryConditions, RetryPolicy
from .retry_trace import RetryAttempt, RetryTrace, RetryTraceOutcome
from .ssrf import SSRFPolicy
from .stream_response import AsyncStreamResponse, StreamResponse
from .telemetry import (
    TelemetryConfig,
    TelemetryEvent,
    TelemetryEventSink,
    TelemetryEventType,
    TelemetryHookError,
    TelemetryHookErrorPolicy,
    TelemetryRequestMode,
    TelemetryRequestOutcome,
)
from .telemetry.events import TelemetryRetryDecision, TelemetryRetryReason
from .telemetry.logging import StructuredLoggingTelemetrySink
from .timeout_diagnostics import TimeoutDiagnostic, TimeoutPhase
from .timeouts import Timeouts
from .tls import TLSConfig
from .transport_state import OriginPressureState, TransportState
from .transport_stats import TransportStats
from .types import JSONCodec
from .url import URL
