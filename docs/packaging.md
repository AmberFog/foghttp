# Packaging And Python Compatibility

FogHTTP 0.4.2 targets **GIL-enabled CPython 3.11 through 3.15**. The native
extension uses the Python 3.11 stable ABI (`cp311-abi3`), so each platform
gets one wheel shared by all five Python versions. The previous 0.4.1 release
was validated through Python 3.14.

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

Using the stable ABI keeps the release build to five wheels and restricts the
extension to CPython's 3.11 Limited API. Newer Python versions enter the
support matrix after the wheel and full test suite pass.

## Validation Policy

Pull-request CI builds and audits the Linux x86_64 wheel with
`abi3audit --strict`, then installs that artifact on each supported Python.
Release repeats the audit on all five wheels and the install smoke on the
native targets above. The smoke checks module origins, URL handling, example
imports and sync/async requests to a local HTTP server. It uses binary
dependencies resolved from package metadata. The full suites use `uv.lock`
and `Cargo.lock`, with a 98% coverage floor on Python 3.14.

### Exact Candidate And Source Archive Gate

For PRs into `main` or `release/**`, CI runs the shared checks for its event
commit. Release runs them again for the exact release commit. Required jobs
must succeed for that SHA. The release-readiness record includes the run URL,
commit and these artifacts:

| Evidence | What it verifies |
| --- | --- |
| `full-checks-evidence` | Pre-commit, Rust stable and MSRV, and CPython 3.11–3.15 tests ran on the candidate. |
| `sdist-provenance` | Candidate SHA, source archive name and SHA-256. |
| `sdist-rebuild-evidence` | A clean, isolated build of that archive used the shipped Cargo lockfile and passed the installed-wheel smoke. |
| `release-evidence` | The candidate passed the required checks, wheel audits and native smoke tests. |

Publication verifies the wheel set and source archive again after download.
The wheel audit supplies a digest covering every filename and its contents.
Only the five audited wheels and the verified source archive go to PyPI.
[Release workflow](../.github/workflows/release.yml)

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

An authorized maintainer can run the Release workflow manually against a
branch once the workflow is on the default branch:

```shell
gh workflow run release.yml --ref <branch>
```

Manual runs build and check the wheels and source distribution. They require
matching package versions in `pyproject.toml` and `Cargo.toml`. They skip
publication even when run against a tag. Record the run URL, candidate SHA, artifact identities and platform
results. Publication requires a published GitHub Release event and the manual
release evidence above.

## Current Boundary

Classic `abi3` wheels require the GIL. Free-threaded Python needs a different
wheel strategy and has no supported FogHTTP wheel in this release.
