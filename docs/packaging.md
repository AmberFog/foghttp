# Packaging And Python Compatibility

You can use FogHTTP 0.4.3 with **CPython 3.11 thru 3.15 with the GIL**. The
extension uses the Python 3.11 stable ABI (`cp311-abi3`). Each platform and
architecture combination uses one wheel.

## Release Matrix

The release workflow builds five wheels.

| Platform | Architectures | Installation test |
|---|---|---|
| Linux (`manylinux2014`) | `x86_64`, `aarch64` | The release workflow installs the `x86_64` wheel on each CPython version in the matrix. It builds and audits the `aarch64` wheel without an installation test. |
| macOS | `x86_64`, `aarch64` | The workflow installs each wheel on CPython 3.11 thru 3.15 on the applicable native runner. |
| Windows | `x64` | The workflow installs the wheel on CPython 3.11 thru 3.15. |

The release includes a source distribution and the wheels. The project selects
operating systems and architectures independently of the stable ABI.

### Linux Dependency Floors

The target for the two Linux architectures is `manylinux2014` (glibc 2.17). The
default JSON codec uses the standard library. Thus, you can install the base
package on CPython 3.15 without an `orjson` wheel. Your Python distribution,
optional integrations and custom JSON codecs can have higher requirements. Examine
binary dependencies at the target glibc version independently of runtime tests on
new CI runners.

## Trade-offs

With the stable ABI, the release uses five wheels and the extension uses only the
CPython 3.11 Limited API. The project adds new Python versions to the matrix only
after satisfactory results from the wheel tests and the full test suite.

## Validation Policy

Pull request CI builds and audits the Linux x86_64 wheel with
`abi3audit --strict`. Then, it installs this wheel on each Python version in the
matrix. The release workflow audits all five wheels. It also does the installation
tests for the native targets in the table.

The smoke test examines module origins, URL processing and example imports. It
makes sure that the environment has no `orjson`. It sends GET and JSON POST
requests to a test server and decodes the JSON response with the two clients. The
full suites use `uv.lock` and `Cargo.lock`. The minimum coverage on Python 3.14 is
98%.

<a id="exact-candidate-and-source-archive-gate"></a>

### Checks of the candidate and source archive

For PRs into `main` or `release/**`, CI runs the shared checks for the event
commit. The release workflow does the same checks for the release commit. All
mandatory jobs must give satisfactory results for this SHA. The release record
includes the run URL, commit and these artifacts.

| Evidence | Contents |
| --- | --- |
| `full-checks-evidence` | Results of pre-commit, Rust stable, MSRV and CPython 3.11 thru 3.15 tests on the candidate. |
| `sdist-provenance` | Candidate SHA, source archive name and SHA-256. |
| `sdist-rebuild-evidence` | Results of a clean build of the archive in an isolated environment with the Cargo lockfile from the archive. The installed wheel passed the smoke test. |
| `release-evidence` | Results of the mandatory checks, wheel audits and native smoke tests for the candidate. |

After download, the publication job validates the wheels and source archive again.
The wheel audit supplies a digest for all filenames and file contents. The job
sends only the five audited wheels and the validated source archive to PyPI.
[Release workflow](../.github/workflows/release.yml)

### Release Benchmark Smoke

Before publication, do the manual benchmark smoke test. Use the
[FogHttpBenchmark repository](https://github.com/AmberFog/FogHttpBenchmark) to
compare the candidate commit with a baseline on the same host. A maintainer
examines changes in benchmark times. Pull request CI has no wall-clock threshold.

Start with a clean benchmark checkout at a recorded full SHA. Pin the candidate to
its full SHA. Use `uv lock --check`. Make sure that only the manifest and lockfile
change. Before you measure the baseline and the candidate, commit all other
harness changes.

```bash
: "${candidate_sha:?Set candidate_sha to the full FogHTTP commit SHA}"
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

For the baseline, use the same host, Python, harness revision and workload
options. The release tag, candidate and FogHTTP lock entry must resolve to the
same full SHA. Make sure that the report shows the correct FogHTTP version and
rows. Make sure that the command completed without errors. The report must show no
unexpected errors during warmup or measurement.

If warmup results are missing, the test is not completed. Do the test again with a
harness that records warmup results or get an explicit waiver from a maintainer.
For warning, invalid or needs-rerun results, classify the results or do the tests
again. Explain all other dependency changes. Record the decision of the maintainer
about the times. For a change to a hot path or resource lifecycle, also run the
applicable full benchmark suite.

Keep these records in the release readiness issue or pull request.

- Candidate version, release tag and full SHA. Baseline version and full SHA.
- Run URLs and results for source examples and installed wheel tests on each
  CPython version in the CI matrix.
- For each benchmark run, the harness SHA, clean start status and SHA-256 digests
  of the manifest and lockfile. Include the files or a reproducible patch, the
  resolved FogHTTP SHA and the package version in the report.
- For each run, the host, Python, full command, report URI and SHA-256 of the
  report.
- Benchmark status, decision about the times, reviewer, reason, warnings, repeat
  runs and waivers.

The two example tests must give satisfactory results. Without an explicit
maintainer waiver, the benchmark comparison must agree with the criteria and show
no indication of a regression. The waiver must identify the approver and give the
reason.

Missing evidence, local-only artifacts, unrecorded harness changes, different
digests or baselines that are not compatible prevent acceptance. If the candidate
code changes or the release tag moves, do the qualification again.

### Non-Publishing Native Verification

The default branch must contain the Release workflow. Then, a maintainer with the
necessary permissions can run it manually for a branch. This example is for
`release/0.4.3`.

```shell
gh workflow run release.yml --ref release/0.4.3
```

Manual workflow runs build and validate the wheels and source distribution. The
package version must be the same in `pyproject.toml` and `Cargo.toml`. Manual runs
do not publish artifacts to PyPI. This includes runs for a tag. Record the run
URL, candidate SHA, artifact identities and platform results. Publication is
possible only with a published GitHub Release event and the manual release
evidence in this guide.

## Current Boundary

Classic `abi3` wheels must use the GIL. This release has no FogHTTP wheel for
free-threaded Python.
