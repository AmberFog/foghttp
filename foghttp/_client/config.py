__all__ = ("ClientConfig",)

from collections.abc import Mapping
from dataclasses import dataclass, field

from .. import _json, opentelemetry, telemetry, timeouts, types
from ..lifecycle_debug import AsyncLifecycleDebugConfig
from ..limits import Limits
from ..policy import RetryPolicy, SSRFPolicy, TransportPolicyHooks
from ..tls import TLSConfig
from .auth import AuthConfig, normalize_auth
from .options import ClientOptions, validate_client_options
from .proxy import (
    ProxyResolver,
    ProxyRules,
    ProxyUrl,
    environment_proxy_config,
    tls_from_trusted_environment,
)
from .request_builder.defaults import DEFAULT_REQUEST_BUILD_DEFAULTS, RequestBuildDefaults
from .runtime.mode import RuntimeMode, runtime_mode


_DEFAULT_LIMITS = Limits()
_DEFAULT_TIMEOUTS = timeouts.Timeouts()


@dataclass(frozen=True, slots=True)
class ClientConfig:
    limits: Limits
    timeouts: timeouts.Timeouts
    follow_redirects: bool
    max_redirects: int
    cookies: bool
    trust_env: bool
    tls: TLSConfig | None
    proxy_resolver: ProxyResolver
    http_proxy: ProxyUrl | None
    https_proxy: ProxyUrl | None
    runtime: RuntimeMode
    runtime_workers: int | None
    policy_hooks: TransportPolicyHooks | None
    retry: RetryPolicy | None
    ssrf: SSRFPolicy | None
    telemetry: telemetry.TelemetryConfig | None
    lifecycle_debug: AsyncLifecycleDebugConfig | None
    request_defaults: RequestBuildDefaults
    json_codec: types.JSONCodec = field(repr=False)
    auth: AuthConfig | None = field(default=None, repr=False)
    auto_accept_encoding: bool = False
    tracing: opentelemetry.OpenTelemetryTracing | None = None

    @classmethod
    def from_options(
        cls,
        options: ClientOptions,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> "ClientConfig":
        validate_client_options(options)
        env_config = environment_proxy_config(environ) if options.trust_env else None
        explicit_proxy = None if options.proxy is None else ProxyUrl.parse(str(options.proxy))
        environment_rules = None if env_config is None else env_config.rules
        proxy_resolver = (
            ProxyResolver.disabled()
            if explicit_proxy is None and environment_rules is None
            else _proxy_resolver(explicit_proxy=explicit_proxy, environment_rules=environment_rules)
        )
        return cls(
            limits=_DEFAULT_LIMITS if options.limits is None else options.limits,
            timeouts=_DEFAULT_TIMEOUTS if options.timeouts is None else options.timeouts,
            follow_redirects=options.follow_redirects,
            max_redirects=options.max_redirects,
            cookies=options.cookies,
            trust_env=options.trust_env,
            tls=tls_from_trusted_environment(explicit_tls=options.tls, env_config=env_config),
            proxy_resolver=proxy_resolver,
            http_proxy=proxy_resolver.routing_proxy("http"),
            https_proxy=proxy_resolver.routing_proxy("https"),
            runtime=runtime_mode(options.runtime, options.runtime_workers),
            runtime_workers=options.runtime_workers,
            policy_hooks=(
                options.policy_hooks if options.policy_hooks is not None and options.policy_hooks.enabled else None
            ),
            retry=options.retry,
            ssrf=options.ssrf,
            telemetry=options.telemetry,
            tracing=options.tracing,
            lifecycle_debug=options.lifecycle_debug,
            auth=normalize_auth(options.auth),
            json_codec=_json if options.json_codec is None else options.json_codec,
            auto_accept_encoding=options.auto_accept_encoding,
            request_defaults=(
                DEFAULT_REQUEST_BUILD_DEFAULTS
                if options.base_url is None and options.headers is None and options.params is None
                else RequestBuildDefaults.from_options(
                    base_url=options.base_url,
                    headers=options.headers,
                    params=options.params,
                )
            ),
        )


def _proxy_resolver(
    *,
    explicit_proxy: ProxyUrl | None,
    environment_rules: ProxyRules | None,
) -> ProxyResolver:
    if explicit_proxy is not None:
        return ProxyResolver.from_explicit(proxy=explicit_proxy, environment=environment_rules)
    if environment_rules is None:
        return ProxyResolver.disabled()
    return ProxyResolver.from_environment(environment_rules)
