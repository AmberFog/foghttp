__all__ = ("AsyncClient",)

from types import TracebackType
from typing import Any, Literal

import foghttp._foghttp as _foghttp  # noqa: PLR0402

from ._client import tracing, transport
from ._client.config import ClientConfig
from ._client.constants import DEFAULT_MAX_REDIRECTS
from ._client.core import ClientCore
from ._client.lifecycle_debug import (
    AsyncLifecycleDebugTracker,
    LifecycleDebugRequestToken,
    async_lifecycle_debug_leak_message,
)
from ._client.options import ClientOptions
from ._client.raw.errors import raise_public_raw_error
from ._client.raw.lifecycle import close_raw_client
from ._client.request_builder.header_policy import validate_safe_request_headers
from ._client.retry import bind_error_retry_trace
from ._client.stats import stats_from_raw
from ._client.stream_context import AsyncStreamContext, validate_decode_content
from ._client.telemetry import (
    TelemetryRequestContext,
    emit_buffered_response_telemetry,
    emit_request_error_telemetry,
    emit_stream_response_headers_telemetry,
    native_request_id_scope,
    start_request_telemetry,
)
from ._upload_body import AsyncRequestContent
from .auth import Auth
from .errors import LifecycleError
from .headers import HeaderSource
from .lifecycle_debug import (
    AsyncLifecycleDebugConfig,
    AsyncLifecycleDebugRequestMode,
    AsyncLifecycleDebugSnapshot,
)
from .limits import Limits
from .methods import DELETE, GET, HEAD, PATCH, POST, PUT, QUERY
from .opentelemetry import OpenTelemetryTracing
from .policy import TransportPolicyHooks
from .request import Request
from .request_extensions import RequestExtensionsSource
from .response import Response
from .retry import RetryPolicy
from .ssrf import SSRFPolicy
from .stream_response import AsyncStreamResponse
from .stream_response.bindings import bind_stream_lifecycle_debug, bind_stream_telemetry
from .telemetry import TelemetryConfig, TelemetryRequestMode
from .timeouts import Timeouts
from .tls import TLSConfig
from .types import AsyncMultipartFiles, HttpVersions, JSONCodec, QueryParams, RequestData
from .url import URL


class AsyncClient(ClientCore):
    _transport: transport.AsyncTransport

    def __init__(
        self,
        *,
        base_url: str | URL | None = None,
        headers: HeaderSource = None,
        auth: Auth = None,
        json_codec: JSONCodec | None = None,
        auto_accept_encoding: bool = False,
        params: QueryParams = None,
        limits: Limits | None = None,
        timeouts: Timeouts | None = None,
        http_versions: HttpVersions = None,
        follow_redirects: bool = False,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        cookies: bool = False,
        trust_env: bool = False,
        proxy: str | URL | None = None,
        tls: TLSConfig | None = None,
        runtime: Literal["shared", "dedicated"] | None = None,
        runtime_workers: int | None = None,
        policy_hooks: TransportPolicyHooks | None = None,
        retry: RetryPolicy | None = None,
        ssrf: SSRFPolicy | None = None,
        telemetry: TelemetryConfig | None = None,
        tracing: OpenTelemetryTracing | None = None,
        lifecycle_debug: AsyncLifecycleDebugConfig | None = None,
    ) -> None:
        config = ClientConfig.from_options(
            ClientOptions(
                base_url=base_url,
                headers=headers,
                auth=auth,
                json_codec=json_codec,
                auto_accept_encoding=auto_accept_encoding,
                params=params,
                limits=limits,
                timeouts=timeouts,
                http_versions=http_versions,
                follow_redirects=follow_redirects,
                max_redirects=max_redirects,
                cookies=cookies,
                trust_env=trust_env,
                proxy=proxy,
                tls=tls,
                runtime=runtime,
                runtime_workers=runtime_workers,
                policy_hooks=policy_hooks,
                retry=retry,
                ssrf=ssrf,
                telemetry=telemetry,
                tracing=tracing,
                lifecycle_debug=lifecycle_debug,
            ),
        )
        self._lifecycle_debug = AsyncLifecycleDebugTracker(config.lifecycle_debug)
        super().__init__(config=config)
        self._transport = self._create_transport()

    async def __aenter__(self) -> "AsyncClient":
        self._ensure_open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._close(raise_strict_lifecycle_errors=exc_type is None)

    async def aclose(self) -> None:
        self._close(raise_strict_lifecycle_errors=True)

    def dump_lifecycle_debug(self) -> AsyncLifecycleDebugSnapshot:
        self._ensure_current_process()
        with self._client_lock:
            return self._lifecycle_debug_snapshot_locked()

    def assert_no_lifecycle_leaks(self) -> None:
        snapshot = self.dump_lifecycle_debug()
        if snapshot.has_leaks:
            raise LifecycleError(async_lifecycle_debug_leak_message(snapshot))

    async def request(
        self,
        method: str,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        self._ensure_open()
        request = self.build_request(
            method,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            auto_accept_encoding=auto_accept_encoding,
        )
        return await self.send(request, timeout=timeout)

    async def send(  # noqa: WPS210, WPS213 - separate lexical owners for debug, telemetry and tracing
        self,
        request: Request,
        *,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        self._ensure_open()
        negotiation = self._request_auto_accept_encoding(request, override=auto_accept_encoding)
        telemetry_context = self._telemetry.request_context(request, mode=TelemetryRequestMode.BUFFERED)
        telemetry_started = False
        request_span = None
        lifecycle_debug_token: LifecycleDebugRequestToken = None
        try:  # noqa: WPS229 - keep admission/start/validation/transport within one cleanup boundary
            lifecycle_debug_token = self._begin_async_request_lifecycle_debug(request, mode="buffered")
            request_span = tracing.start_request_tracing(self._config.tracing, request, mode="buffered")
            telemetry_started = start_request_telemetry(telemetry_context)
            validate_safe_request_headers(request.headers)
            response = await self._transport_send(
                request,
                timeout=timeout,
                telemetry_context=telemetry_context,
                auto_accept_encoding=negotiation,
            )
        except BaseException as error:
            tracing.finish_request_tracing(request_span, error=error)
            bind_error_retry_trace(error)
            self._emit_native_telemetry(telemetry_context, suppress_hook_errors=True)
            emit_request_error_telemetry(
                telemetry_context,
                telemetry_started=telemetry_started,
                error=error,
            )
            raise
        else:
            tracing.finish_request_tracing(request_span, response=response)
            self._emit_native_telemetry(telemetry_context, suppress_hook_errors=False)
            emit_buffered_response_telemetry(telemetry_context, response)
            return response
        finally:
            self._lifecycle_debug.finish_request(lifecycle_debug_token)

    def stream(
        self,
        method: str,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        decode_content: bool = False,
        auto_accept_encoding: bool | None = None,
    ) -> AsyncStreamContext:
        self._ensure_open()
        validate_decode_content(decode_content)
        request = self.build_request(
            method,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            auto_accept_encoding=auto_accept_encoding,
        )
        return AsyncStreamContext(lambda: self._send_stream(request, timeout=timeout, decode_content=decode_content))

    async def get(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            GET,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    async def head(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            HEAD,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    async def post(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            POST,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    async def query(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            QUERY,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    async def put(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            PUT,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    async def patch(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            PATCH,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    async def delete(
        self,
        url: str | URL,
        *,
        headers: HeaderSource = None,
        params: QueryParams = None,
        extensions: RequestExtensionsSource = None,
        content: AsyncRequestContent | None = None,
        data: RequestData = None,
        files: AsyncMultipartFiles | None = None,
        json: Any = None,
        timeout: Timeouts | None = None,
        auto_accept_encoding: bool | None = None,
    ) -> Response:
        return await self.request(
            DELETE,
            url,
            headers=headers,
            params=params,
            extensions=extensions,
            content=content,
            data=data,
            files=files,
            json=json,
            timeout=timeout,
            auto_accept_encoding=auto_accept_encoding,
        )

    def _create_transport(self) -> transport.AsyncTransport:
        return transport.RawAsyncTransport(
            self._raw_client,
            proxy_resolver=self._config.proxy_resolver,
            json_decoder=self._config.json_codec.decode,
        )

    def _close(self, *, raise_strict_lifecycle_errors: bool) -> None:
        if not self._is_current_process():
            self._close_after_fork()
            return

        strict_snapshot = None
        raw_client = None
        with self._client_lock:
            if not self._closed:
                strict_snapshot = self._strict_lifecycle_debug_snapshot_locked()
                self._closed = True
                raw_client = self._client
                self._client = None
        if raw_client is not None:
            close_raw_client(raw_client)
            self._telemetry.emit_native_events(
                raw_client,
                request_id=None,
                suppress_hook_errors=(
                    not raise_strict_lifecycle_errors or (strict_snapshot is not None and strict_snapshot.has_leaks)
                ),
            )
        if raise_strict_lifecycle_errors and strict_snapshot is not None and strict_snapshot.has_leaks:
            raise LifecycleError(async_lifecycle_debug_leak_message(strict_snapshot))

    def _close_after_fork(self) -> None:
        self._closed = True
        self._client = None

    def _begin_async_request_lifecycle_debug(
        self,
        request: Request,
        *,
        mode: AsyncLifecycleDebugRequestMode,
    ) -> LifecycleDebugRequestToken:
        return self._lifecycle_debug.start_request(request, mode=mode)

    async def _send_stream(  # noqa: WPS210, WPS231 - debug ownership transfers to body; tracing ends here
        self,
        request: Request,
        *,
        timeout: Timeouts | None = None,
        decode_content: bool = False,
    ) -> AsyncStreamResponse:
        self._ensure_open()
        telemetry_context = self._telemetry.request_context(request, mode=TelemetryRequestMode.STREAM)
        telemetry_started = False
        lifecycle_debug_bound = False
        request_span = None
        lifecycle_debug_token: LifecycleDebugRequestToken = None
        try:  # noqa: WPS229 - keep admission/start/validation/transport within one cleanup boundary
            lifecycle_debug_token = self._begin_async_request_lifecycle_debug(request, mode="stream")
            request_span = tracing.start_request_tracing(self._config.tracing, request, mode="stream")
            telemetry_started = start_request_telemetry(telemetry_context)
            validate_safe_request_headers(request.headers)
            response = await self._transport_stream(
                request,
                timeout=timeout,
                telemetry_context=telemetry_context,
                decode_content=decode_content,
            )
        except BaseException as error:
            tracing.finish_request_tracing(request_span, error=error)
            self._emit_stream_request_error_telemetry(
                telemetry_context,
                telemetry_started=telemetry_started,
                error=error,
            )
            raise
        else:
            tracing.finish_stream_tracing(request_span, response)
            if lifecycle_debug_token is not None:
                bind_stream_lifecycle_debug(
                    response,
                    lambda: self._lifecycle_debug.finish_request(lifecycle_debug_token),
                )
                lifecycle_debug_bound = True

            _bind_stream_response_telemetry(
                self,
                telemetry_context,
                response,
            )
            return response
        finally:
            if not lifecycle_debug_bound:
                self._lifecycle_debug.finish_request(lifecycle_debug_token)

    async def _transport_send(
        self,
        request: Request,
        *,
        timeout: Timeouts | None,
        telemetry_context: TelemetryRequestContext | None,
        auto_accept_encoding: bool,
    ) -> Response:
        request_timeouts = self._request_timeouts(timeout)
        if telemetry_context is None:
            return await self._transport.send(
                request,
                timeouts=request_timeouts,
                auto_accept_encoding=auto_accept_encoding,
            )
        with native_request_id_scope(telemetry_context.data.request_id):
            return await self._transport.send(
                request,
                timeouts=request_timeouts,
                auto_accept_encoding=auto_accept_encoding,
            )

    async def _transport_stream(
        self,
        request: Request,
        *,
        timeout: Timeouts | None,
        telemetry_context: TelemetryRequestContext | None,
        decode_content: bool = False,
    ) -> AsyncStreamResponse:
        request_timeouts = self._request_timeouts(timeout)
        negotiation = self._request_auto_accept_encoding(request)
        if telemetry_context is None:
            return await self._transport.stream(
                request,
                timeouts=request_timeouts,
                decode_content=decode_content,
                auto_accept_encoding=negotiation,
            )
        with native_request_id_scope(telemetry_context.data.request_id):
            return await self._transport.stream(
                request,
                timeouts=request_timeouts,
                decode_content=decode_content,
                auto_accept_encoding=negotiation,
            )

    def _strict_lifecycle_debug_snapshot_locked(self) -> AsyncLifecycleDebugSnapshot | None:
        if not self._lifecycle_debug.strict:
            return None
        return self._lifecycle_debug_snapshot_locked()

    def _lifecycle_debug_snapshot_locked(self) -> AsyncLifecycleDebugSnapshot:
        raw_client = self._client
        try:
            raw_stats = None if raw_client is None else raw_client.stats()
        except _foghttp.FogHttpError as exc:
            raise_public_raw_error(exc)
        stats = None if raw_stats is None else stats_from_raw(raw=raw_stats)
        return self._lifecycle_debug.snapshot(
            closed=self._closed,
            stats=stats,
        )

    def _unclosed_client_message(self) -> str:
        return self._lifecycle_debug.unclosed_warning_message(super()._unclosed_client_message())


def _bind_stream_response_telemetry(
    client: AsyncClient,
    telemetry_context: TelemetryRequestContext | None,
    response: AsyncStreamResponse,
) -> None:
    if telemetry_context is None:
        return
    native_telemetry_drain = client._native_telemetry_drain(telemetry_context)  # noqa: SLF001

    try:
        if native_telemetry_drain is not None:
            native_telemetry_drain(suppress_hook_errors=False)
        emit_stream_response_headers_telemetry(telemetry_context, response)
    except BaseException:
        response.close()
        if native_telemetry_drain is not None:
            native_telemetry_drain(suppress_hook_errors=True)
        raise
    bind_stream_telemetry(response, telemetry_context, native_telemetry_drain)
