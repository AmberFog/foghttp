# Benchmarks

Across 40 matched async workloads, the FogHTTP 0.4.2 candidate delivered a
median of 99% of aiohttp's request throughput. The workloads included small
JSON responses, POST bodies, redirects and delayed responses.

## Small JSON response

Each client fetched the same small JSON response with 10 requests in flight.
The client read the body without parsing the JSON. The table shows median
results across three repeats. Higher requests/s and lower p95 latency are better.

| Client | Async requests/s | Async p95 (ms) | Sync requests/s | Sync p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| **FogHTTP 0.4.2** | **11,931** | **1.14** | **14,495** | **0.89** |
| aiohttp 3.14.5 | 15,373 | 0.80 | n/a | n/a |
| HTTPX 0.29.0 | 2,347 | 5.06 | 2,192 | 7.78 |
| HTTPXYZ 0.42.1 | 3,006 | 3.52 | 2,439 | 7.59 |
| Zapros 0.27.0 | 5,632 | 2.11 | 3,718 | 4.50 |
| Zapros 0.27.0 with pyreqwest 0.16.0 | 8,375 | 1.50 | 8,550 | 1.69 |

## Performance by workload

- **Repeated requests and proxies.** FogHTTP handled more requests per second
  than HTTPX and HTTPXYZ in all 84 comparable single-upstream cases and all
  60 comparisons in the proxy suite, which includes direct-connection controls.
- **Compressed responses.** With 10 concurrent async requests, FogHTTP handled
  23% more responses per second than aiohttp for a 64 KiB gzip payload and
  13% fewer for a small gzipped JSON response.
- **Line streaming.** With 10 concurrent sync requests reading a 1 MiB line,
  FogHTTP completed 196 streams/s. HTTPXYZ completed 719 streams/s.

The run finished on 29 November 2026 on an Apple M4 Pro with CPython 3.11.14.
The local HTTP/1.1 server shared a process with the client
and, for async requests, its event loop. [Measured commit](https://github.com/AmberFog/foghttp/commit/9525b26e0b4f51ba447bf860d9b4dc1aea036fbb)
· [Benchmark code and methodology](https://github.com/AmberFog/FogHttpBenchmark)
