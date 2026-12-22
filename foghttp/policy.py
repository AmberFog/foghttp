__all__ = (
    "RetryConditions",
    "RetryPolicy",
    "SSRFPolicy",
    "TransportPolicyBodyState",
    "TransportPolicyHooks",
    "TransportPolicyRequest",
    "TransportPolicyRequestHook",
    "TransportPolicyResponse",
    "TransportPolicyResponseHook",
)

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, TypeAlias

from ._redaction import redact_url
from ._validation.callables import is_async_callable
from .request_extensions import (
    RequestExtensions,
    empty_request_extensions,
    normalize_request_extensions,
)
from .retry import RetryConditions, RetryPolicy
from .ssrf import SSRFPolicy


TransportPolicyBodyState: TypeAlias = Literal[
    "empty",
    "replayable",
    "non_replayable",
]


@dataclass(frozen=True, repr=False, slots=True)
class TransportPolicyRequest:
    """A policy hook gets this request snapshot. The extension mapping keeps the same Python objects."""

    method: str
    url: str
    body: TransportPolicyBodyState
    redirect_hop: int
    extensions: RequestExtensions = field(default_factory=empty_request_extensions, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "extensions", normalize_request_extensions(self.extensions))

    def __repr__(self) -> str:
        class_name = self.__class__.__name__
        redacted_url = redact_url(self.url)
        extension_count = len(self.extensions)
        return (
            f"{class_name}(method={self.method!r}, url={redacted_url!r}, "
            f"body={self.body!r}, redirect_hop={self.redirect_hop!r}, "
            f"extensions=<{extension_count} items>)"
        )


@dataclass(frozen=True, repr=False, slots=True)
class TransportPolicyResponse:
    """A policy hook gets the response status, the response headers and a request snapshot."""

    request: TransportPolicyRequest
    status_code: int
    headers: tuple[tuple[str, str], ...]

    def __repr__(self) -> str:
        class_name = self.__class__.__name__
        request = self.request
        status_code = self.status_code
        header_count = len(self.headers)
        return f"{class_name}(request={request!r}, status_code={status_code!r}, headers=<{header_count} headers>)"


TransportPolicyRequestHook: TypeAlias = Callable[[TransportPolicyRequest], None]
TransportPolicyResponseHook: TypeAlias = Callable[[TransportPolicyResponse], None]


@dataclass(frozen=True, slots=True)
class TransportPolicyHooks:
    """You can enable synchronous hooks for the transport policy.

    A hook can raise an exception to reject a request. Hooks must return ``None`` and
    cannot change requests, responses or transport resources.
    """

    before_send: TransportPolicyRequestHook | None = field(default=None, repr=False)
    on_response_headers: TransportPolicyResponseHook | None = field(default=None, repr=False)
    after_response_body: TransportPolicyResponseHook | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        _validate_hook("before_send", self.before_send)
        _validate_hook("on_response_headers", self.on_response_headers)
        _validate_hook("after_response_body", self.after_response_body)

    @property
    def enabled(self) -> bool:
        return any(
            hook is not None
            for hook in (
                self.before_send,
                self.on_response_headers,
                self.after_response_body,
            )
        )


def _validate_hook(name: str, hook: object | None) -> None:
    if hook is None:
        return
    if not callable(hook):
        message = f"{name} transport policy hook must be callable or None"
        raise TypeError(message)
    if is_async_callable(hook):
        message = f"{name} transport policy hook must be synchronous"
        raise TypeError(message)
