# Packaging And Python Compatibility

FogHTTP ships a Rust extension built with PyO3. Published CPython wheels target
the stable `cp311-abi3` ABI, matching the package minimum of Python 3.11. One
wheel per supported operating-system and architecture pair covers the
GIL-enabled CPython 3.11-3.15 validation matrix instead of requiring a
separate wheel for every supported CPython minor version. The ABI may remain
compatible with newer Python versions, but FogHTTP does not claim that support
until the full suite and exact wheel pass the release validation matrix.

FogHTTP 0.4.2 adds GIL-enabled CPython 3.15 to the required validation matrix.
FogHTTP 0.4.1 was validated on CPython 3.11-3.14.

## Release Matrix

The release workflow builds these wheel artifacts once per release:

| Platform | Architectures | Install smoke |
|---|---|---|
| Linux (`manylinux2014`) | `x86_64`, `aarch64` | The `x86_64` wheel is installed on CPython 3.11-3.15; `aarch64` is cross-built and ABI-audited |
| macOS | `x86_64`, `aarch64` | Each wheel is installed on CPython 3.11-3.15 on its native runner |
| Windows | `x64` | The wheel is installed on CPython 3.11-3.15 |

A source distribution is published alongside the wheels. The supported
OS/architecture set is independent from the stable-ABI decision.

### Linux Dependency Floors

FogHTTP's own wheels keep their `manylinux2014` tag (glibc 2.17). Runtime
dependencies have their own platform requirements:

| CPython | orjson constraint | Linux binary dependency floor |
|---|---|---|
| 3.11-3.14 | `>=3.11,<4` | glibc 2.17, unchanged |
| 3.15 | `>=3.13,<4` | glibc 2.39 (`manylinux_2_39`) |

These floors apply to both Linux architectures. Python 3.15's newer orjson
wheels do not raise the floor for older interpreters. The chosen Python
distribution can have additional OS requirements. A successful smoke on a
modern runner is not native execution evidence for the oldest supported OS;
binary dependency resolution at the declared floor is checked separately.

## Trade-offs

The stable ABI reduces native release compilations from twenty-five to five and
tests compatibility against the artifact users will actually install. It also
constrains FogHTTP to PyO3's Python 3.11 Limited API surface. PyO3 cannot use
every CPython-version-specific API or optimization in this mode, so FogHTTP
does not treat abi3 itself as a performance improvement. Runtime performance
claims remain subject to the project's benchmark suite and measured evidence.

## Validation Policy

The `abi3-py311` feature is enabled in the normal Cargo dependency graph, not
only in the release command. Rust checks therefore reject use of a CPython API
outside PyO3's Python 3.11 Limited API surface before release.

Pull-request CI builds one Linux `cp311-abi3` wheel, audits it with
`abi3audit --strict`, and installs that exact artifact on CPython 3.11-3.15.
The release workflow repeats the ABI audit for every platform wheel and runs
the install smoke described above. The smoke exercises imports, URL handling,
every top-level `examples/*.py` file under a non-`__main__` module name, and real
sync and async requests against a local HTTP server. Example imports use the
installed wheel and do not make outbound network requests. Native builds use
`Cargo.lock` with `maturin --locked` so Rust dependency resolution cannot drift
in CI or during a release.

Full-suite jobs select the matrix interpreter explicitly and consume `uv.lock`
with `uv --locked`; coverage remains on Python 3.14 with a 98% floor. Wheel
smoke instead uses ordinary pip resolution from package metadata and requires
binary dependencies, so an implicit source build cannot hide a missing wheel.

### Exact Candidate And Source Archive Gate

CI covers pull requests into `main` and any branch matching `release/**`.
Both CI and Release call `full_checks.yml` from the caller's own commit.
That workflow owns the pre-commit, Rust stable/MSRV and complete CPython
3.11-3.15 suites. Release reruns these checks for its own immutable event
commit. A version match or a successful run for another PR, branch head or
synthetic merge is insufficient.
Every source checkout takes its immutable revision directly from `github.sha`
and verifies the checked-out commit against the runner's `GITHUB_SHA`. The
shared workflow uses its caller's event SHA. Job outputs carry evidence for
the gates. Required jobs must all report `success`; missing, failed, cancelled
and skipped results cannot qualify a candidate.

The source-distribution producer records the candidate SHA, archive filename
and SHA-256 in the separate `sdist-provenance` artifact. The `sdist-smoke` job
downloads that exact archive, verifies its identity and `Cargo.lock`, and
rebuilds a wheel in a fresh environment outside the checkout. Pip's build
isolation stays enabled, caches are disabled, and Maturin receives `--locked`.
The rebuilt wheel passes the existing isolated install smoke, including both
Python and native module origins, URL handling, examples and real local sync
and async requests. Its receipt retains the source SHA and archive/rebuilt-wheel
digests; the source archive is checked again after the smoke.

`release-gate` requires the full-check and sdist receipts to name that same
candidate, alongside every wheel audit and native smoke. Before the ABI audit,
the workflow requires exactly one wheel for each of the five release targets.
It records a SHA-256 digest covering every wheel filename and its contents.
Publication recomputes that digest after downloading the wheels. It separately
verifies the source archive against its provenance and adds it to the five wheels.
Quality receipts, provenance and the locally rebuilt qualification wheel are
kept out of the distribution directory. All artifacts are from the current
workflow run; no historical-run lookup or approval of an older SHA is used.

Record `full-checks-evidence`, `sdist-provenance`, `sdist-rebuild-evidence`
and `release-evidence` with the run URL and immutable candidate SHA in the
release-readiness record. A local test of this wiring does not execute the
GitHub scheduler or establish a complete platform-matrix result.

### Release Benchmark Smoke

Run the benchmark smoke before publishing. Use the
[FogHttpBenchmark repository](https://github.com/AmberFog/FogHttpBenchmark)
to compare the exact candidate with a baseline on the same host. A maintainer
reviews timing changes. Normal pull-request CI has no wall-clock threshold.

Start from a clean benchmark checkout at a recorded full SHA. Pin the
candidate by full SHA and verify the lock. Only the manifest and lockfile may
change after pinning. Commit any other harness change before taking the
baseline and candidate measurements.

```bash
candidate_sha="<full-candidate-commit-sha>"
uv add "foghttp @ git+https://github.com/AmberFog/foghttp.git" \
  --rev "$candidate_sha"
uv lock --check
uv run --locked foghttp-benchmark \
  --suite request-builder \
  --clients foghttp \
  --modes async,sync \
  --iterations 100 \
  --warmup 10 \
  --repeats 3 \
  --scenarios absolute-url,json-body,send-prepared-get \
  --no-progress \
  --output-dir "results/release-smoke-${candidate_sha}"
```

Use the same host, Python, harness revision and workload options for the
baseline. The release tag, candidate and FogHTTP lock entry must resolve to
the same full SHA. Verify the report's FogHTTP package version, successful
exit, valid rows and zero unexpected measured or warmup errors. Missing
warmup results leave the smoke unverified. Rerun with a harness that records
them or obtain an explicit maintainer waiver. Classify or
rerun warning, invalid or needs-rerun results. Explain any other dependency
changes and record the maintainer's timing decision. For a change to a
specific hot path or resource lifecycle, also run its full benchmark suite.

Retain the following in the release-readiness issue or pull request:

- Candidate version, release tag and full SHA. Baseline version and full SHA.
- Source-example and installed-wheel smoke run URLs and outcomes for each
  supported CPython version in the CI matrix.
- For each benchmark run, the harness SHA and clean-start status, manifest
  and lockfile SHA-256 digests, retained files or reproducible patch,
  resolved FogHTTP SHA and reported package version.
- Host, Python, exact command, retained report URI and SHA-256 for both runs.
- Benchmark status, timing decision, reviewer and rationale, with any
  warnings, reruns or waiver.

Both example smokes must pass. The benchmark requires a valid comparison
with no apparent regression or an explicit maintainer waiver recording the
approver and reason. Missing evidence, local-only artifacts, unrecorded harness
changes, mismatched digests or incomparable baselines leave the gate open.
Requalify if the candidate code changes or the release tag moves.

### Non-Publishing Native Verification

The `Release` workflow also accepts a manual `workflow_dispatch` run. It
builds the same five wheels and source distribution, audits every wheel and
runs the full suites, source rebuild and native install-smoke matrix above.
Manual runs validate matching
Python/Cargo package versions without requiring a release tag. The `publish`
job runs only for a published GitHub Release event; a manual run cannot publish
to PyPI, including when it selects a tag.

Once this workflow configuration is on the default branch, an authorized
maintainer can select a branch through Actions > Release > Run workflow, or:

```shell
gh workflow run release.yml --ref <branch>
```

Record the run URL and source commit, artifact identities, ABI audit and each
platform/Python smoke result. A successful build or intentionally skipped
`publish` job is not evidence that smoke jobs passed. Linux aarch64 remains
cross-build/audit-only. This verification does not create a release or replace
the remaining manual release-readiness checks.

Python versions newer than the 3.11-3.15 validation matrix may be ABI
compatible, but they are not part of the release compatibility claim until
they enter the CI matrix.

## Current Boundary

The current wheels target the classic `abi3` ABI for GIL-enabled CPython. That
ABI cannot be loaded by free-threaded CPython. PyO3 also supports the separate
`abi3t` stable ABI starting at Python 3.15, but adopting it requires its own
wheel strategy and validation matrix. FogHTTP does not publish `abi3t` wheels
today.
