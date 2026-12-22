<a id="streaming-boundary-copy-experiment"></a>

# Copy experiment at the streaming boundary

This experiment removed one copy of a Rust frame at the Python boundary. For one
64 KiB frame, the median conversion time decreased from 1,742 ns to 667 ns. For
two frames with a total size of 256 KiB, the median increased by 9.7%. The
measurement ranges overlap for two frames. These data do not show a general
improvement in HTTP throughput. For client comparisons, refer to
[Benchmarks](./benchmarks.md).

The candidate included the download patch from TASK-324 on baseline commit
`5a60ffd35f9d861064877a6cda401daf60e2cf03`. The upload observations are for these
builds.

<a id="protocol-chosen-before-candidate-measurements"></a>

## Measurement protocol before the candidate tests

The primary metric was boundary conversion time in nanoseconds for one frame of 64
or 256 KiB. The baseline pilot used three new processes. The ranges were 1776 to
1927 ns for 64 KiB and 6923 to 6950 ns for 256 KiB. The acceptance criterion was a
repeatable improvement of more than this variation and a minimum of 10%. The
coalesced and 4 KiB tests were controls. They could not replace the primary
metric.

In the full stream pilot (64 KiB, concurrency 1), throughput changed by
approximately 6%. First-item latency changed by approximately 9%. For ranges
without overlap, the team set these local thresholds for investigation.

- Throughput decreases by more than 10%.

- First-item latency increases by more than 20% and by more than 100 us.

- Retained or peak client memory increases by more than 2 MiB at concurrency 1 or
  10 MiB at concurrency 10.

These thresholds give no API guarantees and are not for shared CI. If the results
have noise or overlap, record them without a claim about end-to-end speed. For
measurement noise, do the test again only one time. Then, stop.

Use release builds, the same host and toolchain, CPython 3.14.0 and orjson 3.11.9
from the lockfile. The Rust measurement test has the `ignored` status. It calls
the production coalescer for ready frames and the PyO3 byte constructor. Its
initial frame handoff agrees with `read_next_chunk` (`to_vec()` for the baseline,
owned `Bytes` for the candidate). The test includes the initial conversion. It
does not measure transport, future scheduling, fixture allocation or full request
throughput.

The Python controls use installed wheels in isolated environments with `-I`. Each
test uses a different server process, the same client for related requests and the
same warmup. Use a new client process for each test and repetition.

Measure 1 MiB responses with 4, 64 and 256 KiB wire chunks. Do tests with
synchronous and asynchronous clients at concurrency 1 and 10. Add 64 KiB controls
for drip, first-chunk close, lines and buffered responses. Record raw output,
build identity and extension identity. RSS includes the client interpreter and
runtime and does not include the server. RSS does not give allocation counts or
show that there are no leaks.

## Results

After the correctness checks, each test ran three times in pairs of new processes.
The baseline and candidate changed positions for each pair. The agents ran no
other builds or tests at the same time. For raw samples, refer to
[conversion](streaming-boundary-conversion.csv) and
[HTTP controls](streaming-boundary-controls.csv).

The controls include 168 runs (28 cases x 2 builds x 3 repetitions). Each run
reported zero failures to open a connection and zero active requests after the
measurement batch. An intentional close before EOF can increase the counters for
aborted requests and failures.

### Boundary Conversion

The table shows the median time in nanoseconds for each output chunk (minimum to
maximum). If the delta is negative, the time decreased. Sizes are for the total
output. In tests with two frames, each frame supplies half of the output.

| KiB | Frames | Baseline ns | Candidate ns | Time delta |
| --- | --- | --- | --- | --- |
| 4 | 1 | 126.0 (124.1-130.3) | 66.2 (66.1-73.4) | -47.5% |
| 4 | 2 | 181.0 (177.3-197.9) | 140.7 (131.1-143.4) | -22.3% |
| 64 | 1 | 1742.4 (1732.8-1852.7) | 667.4 (661.9-698.9) | -61.7% |
| 64 | 2 | 2656.9 (2457.1-2929.8) | 1492.0 (1415.7-1580.3) | -43.8% |
| 256 | 1 | 6818.5 (6598.2-6850.6) | 3284.1 (3236.0-3766.2) | -51.8% |
| 256 | 2 | 6539.8 (6452.1-6850.8) | 7173.6 (6415.8-7753.6) | +9.7% |

The single-frame results were sufficient for acceptance of the download change.
The two-frame control at 256 KiB has a slower median and the ranges overlap. These
data do not show if the time changed for the coalesced frames.

<a id="whole-stream-controls"></a>

### Full-stream controls

The table shows differences between medians for throughput, first-item latency in
microseconds and client RSS in MiB. The RSS columns give peak RSS and RSS after
client close. For buffered responses, first-item latency is the time to get the
full response. The line count in bytes does not include delimiters. For a partial
read, the transport chunk size can change the byte count. Compare throughput only
for the same test and mode.

| Client / mode / wire bytes / concurrency | Throughput | First item us | Peak MiB | After close MiB |
| --- | --- | --- | --- | --- |
| sync / bytes / 4096 / 1 | -0.5% | -7 | +1.20 | +1.22 |
| sync / bytes / 4096 / 10 | +0.2% | -11 | +3.06 | +3.11 |
| sync / bytes / 65536 / 1 | +5.9% | -2 | +1.06 | +1.08 |
| sync / bytes / 65536 / 10 | +0.7% | -12 | +4.02 | +4.05 |
| sync / bytes / 262144 / 1 | +1.2% | -2 | +0.52 | +0.50 |
| sync / bytes / 262144 / 10 | -1.0% | -13 | +1.86 | +1.91 |
| sync / drip / 65536 / 1 | +1.0% | +64 | +0.48 | +0.48 |
| sync / drip / 65536 / 10 | -1.8% | +67 | +2.89 | +2.94 |
| sync / close / 65536 / 1 | -14.0% | +36 | -0.03 | -0.08 |
| sync / close / 65536 / 10 | -0.4% | -413 | -0.39 | -0.34 |
| sync / lines / 65536 / 1 | -0.9% | -10 | +0.53 | +0.55 |
| sync / lines / 65536 / 10 | +2.2% | +9 | +0.86 | +0.89 |
| sync / buffered / 65536 / 1 | -6.5% | +20 | +1.34 | +1.36 |
| sync / buffered / 65536 / 10 | +2.1% | +16 | -0.98 | -0.94 |
| async / bytes / 4096 / 1 | +0.2% | -1 | -0.06 | -0.05 |
| async / bytes / 4096 / 10 | +0.8% | -29 | -0.09 | -0.09 |
| async / bytes / 65536 / 1 | +10.3% | -6 | -0.14 | -0.12 |
| async / bytes / 65536 / 10 | +2.4% | +2 | -1.44 | -1.44 |
| async / bytes / 262144 / 1 | +5.3% | -5 | -0.50 | -0.48 |
| async / bytes / 262144 / 10 | +2.9% | -12 | -1.44 | -1.47 |
| async / drip / 65536 / 1 | -0.3% | +98 | -0.05 | -0.06 |
| async / drip / 65536 / 10 | +0.5% | -90 | -1.03 | -1.03 |
| async / close / 65536 / 1 | -5.2% | +28 | -0.27 | -0.28 |
| async / close / 65536 / 10 | +1.0% | +330 | +0.19 | +0.17 |
| async / lines / 65536 / 1 | +1.2% | +21 | +0.09 | +0.09 |
| async / lines / 65536 / 10 | -1.1% | -778 | -0.45 | -0.47 |
| async / buffered / 65536 / 1 | +1.4% | -11 | +0.11 | +0.08 |
| async / buffered / 65536 / 10 | +2.2% | -33 | +2.19 | +2.22 |

For ranges without overlap, no difference was more than the investigation
threshold. These small local controls do not show that HTTP throughput increased
in general. The median throughput change for synchronous close before EOF at
concurrency 1 was -14%. The ranges overlap (20.18 to 24.35 MiB/s for the baseline
and 19.57 to 24.95 MiB/s for the candidate). The rates for requests that stopped
after the first chunk were 2624 to 3150/s and 2539 to 3244/s. These ranges do not
show a clear change in performance.

For full synchronous streams, RSS increased approximately 0.5 to 1.2 MiB at
concurrency 1 and 1.9 to 4.1 MiB at concurrency 10. RSS increased by less than the
specified local memory threshold. The copy count does not show if RSS decreased.
RSS cannot identify the cause of the change (Hyper storage in memory or allocator
reuse).

For asynchronous byte streams, memory use was the same or less in this run. Higher
concurrency and different platform allocators are risks for release profiling. If
the results were not clear, the team did the test again a maximum of one time.

### Build Identity And Reproduction

- The host used macOS 26.6.2 arm64, Rust 1.95.0, the default release profile and
  the system allocator.
- The two Python environments used CPython 3.14.0 and orjson 3.11.9.
- The builds used the same `Cargo.lock` and `uv.lock`, PyO3 0.29.0, bytes 1.12.0
  and Tokio 1.52.3. The minimum stable ABI version was CPython 3.11.
- The baseline wheel SHA-256 was
  `8b86ee79b121e8ab7bd9736b795fe08dd0f7fb502c5db31812c39a237981bb12`.
- The candidate wheel SHA-256 was
  `c4ada7c7093d0e9418537b39d8b0ba737d6a4110c7ce0300752453e97eeb5be5`.
- The local directory `target/task324/` was for JSON logs, wheel environments and
  compiled measurement programs. Git ignores these files. The CSV files contain
  the numeric samples without host paths. Each initial control log gives the
  imported extension path in the installed wheel environment. The tests did not
  import the extension from the source tree.

Use the same interpreter and toolchain for the two historical checkouts. These
commands are for this experiment.

```bash
uv run --frozen --extra dev --with "maturin>=1.7,<2" maturin build --release --locked --out target/task324/build --interpreter .venv/bin/python
uv venv --python .venv/bin/python target/task324/env
uv pip install --python target/task324/env/bin/python target/task324/build/*.whl orjson==3.11.9
target/task324/env/bin/python -I scripts/measure_streaming_boundary.py --client async --mode bytes --size 65536 --concurrency 1 --rounds 128
cargo test --release --locked measure_streaming_boundary_conversion -- --ignored --nocapture
```

For the baseline microbenchmark, add only the ignored measurement function to the
baseline state tests. Keep the initial `data.to_vec()` handoff. The candidate uses
`data.clone()` to supply an owned frame. This adds a reference count operation
that does not occur when the transport moves a frame. The two binaries call the
production coalescer and PyO3 constructor.

Save the compiled test program for each build. Change the build sequence for each
pair of measurements. Do not build the programs again in the measurement loop.
Each test processes 256 MiB for warmup and 256 MiB for measurement. Copy counts do
not give allocation counts or retained memory.

For HTTP controls, use the two clients at concurrency 1 and 10. For bytes, use 4,
64 and 256 KiB. For the four other modes, use 64 KiB. For bytes and buffered
responses, use 128 rounds at concurrency 1 and 32 at concurrency 10. Use 8 rounds
for lines and 16 for drip and close.

Do two warmup rounds in sequence. Use the specified concurrency for each round.
Run each test three times for each build in new processes. Change the build
sequence for each pair. Keep all samples with failures.

### Validation

- The Rust checks included fmt, Clippy with warnings as errors and 252 tests. The
  manual measurement ran independently of the standard test suite.
- MSRV 1.88 checks included 252 tests and a check of all targets and features.
- Python 3.14 passed 155 tests for streaming, boundary behavior, cancellation and
  lifecycle. The full suite of 1774 tests gave the necessary 98% coverage.
- Pre-commit passed for all task files. The mypy checks included 177 project
  files. The team also used mypy independently for the measurement script.
- The release abi3 wheel build and strict abi3audit showed no violations or
  mismatches. The installed wheel passed the smoke test on CPython 3.11, 3.12,
  3.13 and 3.14.
- The Linux/manylinux checks and full pytest runs on Python 3.11 thru 3.13 were CI
  checks without local results.

## Ownership And Scope

| Path | Baseline | Candidate / disposition |
| --- | --- | --- |
| Sync download | Hyper `Bytes` -> copied `Vec` -> copied Python `bytes` | Owned `Bytes` goes through the oneshot channel. After the detached wait and release of the state lock, `PyBytes::new` copies the data one time. |
| Async single-frame download | Same full payload copies, then scheduled future delivery | Owned `Bytes` stays in Rust until Python attachment. The future setter gets a new Python copy. |
| Async coalesced download | The transport immediately copies the initial frame. Buffer extension or reallocation occurs before the Python copy. | For two ready frames, Rust allocates `BytesMut`. It extends the buffer with the same limits and freezes it without a copy. Then, PyO3 makes Python `bytes`. This path can use more than one copy. |
| Immutable upload | Normalization keeps `bytes`. Each raw send attempt copies the data into Rust storage. | No change. The experiment did not select the optional owner-backed conversion in PyO3. |
| Mutable upload or view | Snapshot at normalization, then a copy for the raw send. Retries for a full queue can copy the data again. | No change. With a Python owner, a larger review of lifetime and finalization and a measured benefit are necessary. A read-only view can have mutable storage. |

The upload review included ownership and copies only. The experiment did not
change uploads or measure improvements in upload performance or safety. It did not
change text decoding, line separation, pooling, drivers, cancellation or pressure
policy. Public signatures, dependency features, MSRV and Python versions stayed
the same.

The native ownership types come from
[PyO3 0.29.0](https://github.com/PyO3/pyo3/blob/v0.29.0/src/types/bytes.rs) and
[bytes 1.12.0](https://github.com/tokio-rs/bytes/blob/v1.12.0/src/bytes_mut.rs).
The release comparison uses the benchmark harness. The development script does
tests with installed builds and selected wire chunk sizes independently. It does
not change the harness or the release process.

## Correctness Evidence

- Rust coalescer tests include data before deferred errors, EOF, pending, byte
  target and frame limit. They also show that a sliced frame keeps its data
  without a copy after release of the owner.
- Python synchronous and asynchronous tests show that chunks keep their `bytes`
  type and contents after subsequent reads and response or client shutdown.
- Streaming, GIL, cancellation and lifecycle tests include initial data before
  tail release, empty EOF and read timeout. They also include close and
  cancellation during pending reads, rejected registration, error delivery,
  resource release and recovery.

The experiment did not change the native state transitions or lock sequence. One
frame can keep a larger Hyper allocation until the boundary copy. Python chunks
that the user keeps cannot extend the lifetime of this storage. The RSS data are
only for these workloads. The memory investigation for close before EOF has a
different scope.
