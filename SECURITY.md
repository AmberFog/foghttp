# Security Policy

If you find a possible security problem, send a private report. If the private
reporting channel on GitHub is available, use it. If necessary, get a private
channel from the maintainer. Do not publish information about the vulnerability.
[Report a vulnerability](https://github.com/AmberFog/foghttp/security/advisories/new)

## Supported Versions

Before version `0.5.0`, FogHTTP gives no guarantee of backward compatibility. The
maintainer will try to correct security problems on the active development branch
and in the last published release.

| Version | Security support |
|---|---|
| `main` | The maintainer makes security corrections here first. |
| Last published release | The maintainer will try to supply corrections and patch releases. |
| Previous releases | No guarantee. |

If you think that a previous release has a vulnerability, send a report. The
maintainer will select the safer alternative, a backport or a new release.

## Reporting a Vulnerability

If private reporting is not available, contact
[GefMar](https://github.com/GefMar). Use
[Discussions](https://github.com/AmberFog/foghttp/discussions) only to get a
private channel. Include this data in the private report.

- FogHTTP version or commit with the problem
- Python version, operating system, and platform
- Client type (`Client`, `AsyncClient` or the two clients)
- A small proof of concept or the steps to reproduce the problem
- Possible effect and the attack scenario that you think will occur
- Public disclosure status
- Logs or diagnostics without secrets

Do not send active credentials, private certificates, production tokens or
customer data. Examples without sensitive data are sufficient.

<a id="what-counts-as-security-sensitive"></a>

## Security problems

These areas of FogHTTP are important for security.

- TLS certificate verification and trust boundaries for custom CAs
- A configuration error that lets the client use HTTPS without certificate
  verification
- Redirect behavior across origins or from HTTPS to HTTP
- Forwarding of `Authorization`, `Proxy-Authorization`, `Cookie`, `Origin`, or
  `Referer`
- Request body replay across origins
- URL credentials, token-like query parameters, or secrets in repr/error output
- Redaction of sensitive headers
- Request or response body leakage in diagnostics
- SSRF risks in redirects, URL normalization, proxies, `trust_env` or subsequent
  changes to environment settings
- Header smuggling or unsafe manual framing headers
- Decompression, buffering, and response-body memory limits
- Denial of service through connection, request, pending queue, runtime, or
  response memory exhaustion
- Resource leaks during cancellation, close, timeout or runtime shutdown (tasks,
  sockets, permits or poisoned connections in the pool)
- Panics, aborts or undefined behavior after untrusted input

## Current Security Design

FogHTTP uses these security controls.

- FogHTTP validates HTTPS certificates.
- You cannot use `verify=False`.
- You can use WebPKI roots, WebPKI roots with custom CA files or only custom CA
  files.
- The default for redirects is off.
- On a cross-origin redirect, FogHTTP removes `Authorization`, `Cookie`, `Origin`,
  `Referer` and headers that authentication set. Other headers can contain
  credentials. For example, FogHTTP can send `X-API-Key` from the caller to the
  new origin. Refer to [Redirects](docs/redirects.md#security-policy).
- FogHTTP rejects HTTPS-to-HTTP redirects.
- FogHTTP does not send the initial body to a different origin.
- The safe request API rejects headers that the transport manages (for example,
  `Host`, `Content-Length` and `Transfer-Encoding`).
- Request and response representations do not show body bytes. FogHTTP masks URL
  credentials and known secret values in headers and query parameters. Application
  callbacks can read the initial values.
- The default limits for buffered responses are 10 MiB for each body and 100 MiB
  for each client.
- Each client has default limits of 100 active requests and 1000 pending requests.
  You can also set a limit on active requests for each origin.

Reports of violations of these guarantees are very important to the maintainer.

## Dependency Monitoring

The GitHub dependency graph and Dependabot alerts monitor Cargo and Python
dependencies on `main`. Dependabot security updates are active for Cargo and
Python. The repository configuration uses `cargo` for `Cargo.toml` and
`Cargo.lock` and `uv` for `pyproject.toml` and `uv.lock`.

The setting `open-pull-requests-limit: 0` in `.github/dependabot.yml` disables
Dependabot pull requests for version updates. It does not disable security
updates. Before the project enables version updates, the maintainers must select a
schedule and a triage policy.

Pull requests do not have mandatory `cargo audit` or `pip-audit` checks. A new
repository audit will start as a scheduled or manual workflow. Before an audit can
block pull requests, the project must have a triage policy and an allowlist
policy.

## Coordinated Disclosure

The maintainer will try to do these tasks.

- Send confirmation of the report in a reasonable time.
- Identify the applicable versions or commits.
- Tell the reporter about the work on the correction.
- If the reporter wants credit, give credit to the reporter.
- When a correction is available, publish a clear advisory or release note.

Do not publish private reports or exploit details before the end of coordinated
disclosure. Give the project time to examine the problem and release a correction.

## Out of Scope

This policy usually does not include these reports unless they show a
vulnerability in FogHTTP.

- Attacks that are possible only with arbitrary code execution in the caller
  process
- Requests for functions that FogHTTP does not have (for example, HTTP/2,
  SOCKS/PAC, TLS to proxy endpoints or browser cookie policy). The policy includes
  security problems in available functions. This includes optional stream
  decompression.
- Denial-of-service reports that ignore documented response and request limits
- Problems that occur only because the application disables security in a
  component other than FogHTTP as part of the application design

If you are not sure, send a private report. This prevents accidental public
disclosure and lets the maintainer examine a possible false positive.
