# Contributing to FogHTTP

FogHTTP is an HTTP client for Python services. Changes should preserve explicit
client ownership, predictable resource use and safe handling of credentials.
Public interfaces may change before 0.5.0.

## Project Channels

- Ask questions or discuss the roadmap in [GitHub Discussions](https://github.com/AmberFog/foghttp/discussions).
- Report bugs and propose features in [GitHub Issues](https://github.com/AmberFog/foghttp/issues).
- Submit patches through [pull requests](https://github.com/AmberFog/foghttp/pulls).
- Report suspected vulnerabilities privately. [Security policy](./SECURITY.md)

The maintainer is [GefMar](https://github.com/GefMar). Keep discussions focused
on the project and follow the [Code of Conduct](./CODE_OF_CONDUCT.md).

## Good Contributions

Useful changes include bug fixes with regression tests, clearer documentation,
measured performance improvements and small compatibility fixes. New features
should fit the existing resource and security model.

## Before You Start

Read the [current limitations](./docs/limitations.md) and search existing
issues. Discuss large changes, new public APIs, Rust transport changes and
changes to production behavior in an issue before implementation.

## Development Setup

Use GIL-enabled CPython 3.11 through 3.15, Rust 1.88 or
later, and `uv`. From the repository root, build the extension in place with
the same command as CI:

```bash
uv run --locked --extra dev --with "maturin>=1.7,<2" maturin develop --locked --skip-install
```

Run the tests for the behavior you changed. Before submitting, run the full
Python checks. CI measures coverage on Python 3.14 with a 98% floor.

```bash
uv run --locked --extra dev coverage run -m pytest
uv run --locked --extra dev coverage report -m
uv run --locked --extra dev pre-commit run --all-files --show-diff-on-failure
```

For Rust changes, also run:

```bash
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked --all-targets
```

To check example imports without contacting their network endpoints, run
`uv run --locked --extra dev pytest -q tests/examples`.

## Engineering Expectations

- Keep sync and async request semantics consistent. Test resource ownership
  on failure, cancellation, timeout and close as well as success.
- A convenience API that owns a client must satisfy the existing lifecycle
  and test contract, including borrowed clients and runtime shutdown.
  [Explicit client ownership](./docs/lifecycle.md#explicit-client-ownership)
- Keep TLS verification enabled. Preserve restrictions on credential forwarding,
  body replay and HTTPS downgrades. Keep secrets and bodies out of diagnostics.
- When changing the Python/Rust boundary, review locking, GIL handling,
  cancellation and error mapping. [PyO3 boundary notes](./docs/pyo3-boundary.md)

## Performance Regressions

For changes to a hot path or resource lifecycle, describe the expected cost
under load. Use a targeted before/after benchmark or profile when the impact
on latency, throughput, memory, threads or contention is unclear.

## AI-Assisted Contributions

AI tools are permitted. The human author must be able to design, write,
explain, debug and maintain the work independently, review it before
submission and answer questions about its behavior. The same test, security
and performance requirements apply.

## Code Style

Follow existing module boundaries and type conventions. Test observable
behavior through the public API where possible. For either `foo.rs` or
`foo/mod.rs`, put Rust unit tests and their helpers in `foo/tests.rs` and
include them with `#[cfg(test)] mod tests;`. Preserve private visibility and
existing focused test modules.

## Commit Messages

Use Conventional Commits, for example `fix(redirects): block scheme downgrade redirects`.
If the change relates to an issue, reference it with `Refs #123`. Use `Fixes #123` or
`Closes #123` only when the commit resolves it.

## Pull Request Checklist

- Keep the patch focused and link related issues.
- Include regression coverage for behavior changes, including sensitive failure paths.
- Update types, examples, public documentation and limitations when the interface changes.
- Run Python tests, example imports, pre-commit and the applicable Rust checks.
- For release PRs, attach the [example and benchmark smoke evidence](./docs/packaging.md#release-benchmark-smoke).
