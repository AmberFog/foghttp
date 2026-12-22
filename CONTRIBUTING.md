# Contributing to FogHTTP

FogHTTP is an HTTP client for Python services. Make sure that each client has an
owner. Keep resource use in the specified limits. Prevent disclosure of
credentials. Public interfaces can change before 0.5.0.

## Project Channels

- For questions and the project roadmap, use
  [GitHub Discussions](https://github.com/AmberFog/foghttp/discussions).
- For bug reports and feature requests, use
  [GitHub Issues](https://github.com/AmberFog/foghttp/issues).
- Send patches in [pull requests](https://github.com/AmberFog/foghttp/pulls).
- If you think that there is a vulnerability, send a private report.
  [Security policy](./SECURITY.md)

The maintainer is [GefMar](https://github.com/GefMar). Discuss only the project.
Obey the [Code of Conduct](./CODE_OF_CONDUCT.md).

## Good Contributions

Contributions can include bug corrections with regression tests, changes to make
documentation clear and small compatibility corrections. For performance
improvements, include measurements. Use the same resource and security model for
new functions.

## Before You Start

Read the [Protocols and limits](./docs/limitations.md). Search the issues. Before
implementation, discuss large changes, new public APIs, Rust transport changes and
production behavior changes in an issue.

## Development Setup

Use CPython 3.11 thru 3.15 with the GIL, Rust 1.88 or higher and `uv`. From the
repository root, use the CI command to build the extension in place.

```bash
uv run --locked --extra dev --with "maturin>=1.7,<2" maturin develop --locked --skip-install
```

Do the tests for the changed behavior. Before submission, do all Python checks.
CI measures coverage on Python 3.14. The minimum is 98%.

```bash
uv run --locked --extra dev coverage run -m pytest
uv run --locked --extra dev coverage report -m
uv run --locked --extra dev pre-commit run --all-files --show-diff-on-failure
```

For Rust changes, also use these commands.

```bash
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked --all-targets
```

For an import test without network requests, use
`uv run --locked --extra dev pytest -q tests/examples`.

## Engineering Expectations

- Use the same request rules for synchronous and asynchronous clients. Do tests
  for resource ownership after success, failure, cancellation, timeout and close.
- An API that owns a client must obey the lifecycle and test contract. This
  includes borrowed clients and runtime shutdown.
  [Explicit client ownership](./docs/lifecycle.md#explicit-client-ownership)
- Keep TLS verification on. Keep the restrictions on credential forwarding, body
  replay and HTTPS downgrades. Do not include secrets or bodies in diagnostics.
- When you change the Python/Rust boundary, examine locks, GIL use, cancellation
  and error mapping. [PyO3 boundary notes](./docs/pyo3-boundary.md)

## Performance Regressions

For a change to a hot path or resource lifecycle, give an estimate of the cost at
the specified load. If the effect is unknown, compare benchmarks or profiles
before and after the change. Include the applicable measures of latency,
throughput, memory, threads or contention.

## AI-Assisted Contributions

If you cannot design, write, explain, debug and maintain the work independently,
do not use AI tools. Before submission, examine the work. You must answer
questions about its behavior. The project has the same test, security and
performance requirements for all contributions.

## Code Style

Keep the module boundaries and type conventions. If possible, do behavior tests
with the public API. For `foo.rs` or `foo/mod.rs`, put Rust unit tests and their
helpers in `foo/tests.rs`. Include them with `#[cfg(test)] mod tests;`. Keep
private visibility and the modules for groups of related tests.

## Commit Messages

Use Conventional Commits (for example,
`fix(redirects): block scheme downgrade redirects`). For a related issue, use
`Refs #123`. Use `Fixes #123` or `Closes #123` only if the commit closes the
issue.

## Pull Request Checklist

- Include only related changes in the patch. Link the applicable issues.
- Include regression tests for behavior changes. Include security and resource
  failures.
- If the interface changes, update types, examples, public documentation and
  limits.
- Run Python tests, example imports, pre-commit and the applicable Rust checks.
- For release PRs, attach the
  [results of the example tests and the benchmark smoke test](./docs/packaging.md#release-benchmark-smoke).
