# Benchmarks

At 10 concurrent requests, FogHTTP led on POST redirects, 64 KiB gzip
responses and HTTPS requests through a CONNECT proxy. aiohttp served small
JSON responses faster in async mode. HTTPX and HTTPXYZ were faster than
FogHTTP when reading 10,000 short lines or one 1 MiB line.

The tables show median rates over three repeats. **Bold** marks the highest
measured rate in each row. `n/a` means there was no comparable result.

## Requests per second

| Mode | Workload | FogHTTP | aiohttp | HTTPX | HTTPXYZ | Zapros | Zapros + pyreqwest |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Async | GET small JSON | 11,931 | **15,373** | 2,347 | 3,006 | 5,632 | 8,375 |
| Async | POST JSON echo | 11,011 | **12,842** | 2,307 | 2,552 | 5,109 | 8,076 |
| Async | POST with a 307 redirect | **8,374** | 7,666 | 1,169 | 1,402 | 2,572 | 4,210 |
| Async | GET small gzipped JSON | 11,489 | **13,222** | 2,465 | 2,905 | 5,708 | 7,995 |
| Async | GET gzip, 64 KiB decoded | **11,286** | 9,209 | 2,299 | 2,735 | 4,813 | 6,654 |
| Sync | GET small JSON | **14,495** | n/a | 2,192 | 2,439 | 3,718 | 8,550 |
| Sync | POST JSON echo | **13,313** | n/a | 2,195 | 2,290 | 3,548 | 8,306 |
| Sync | POST with a 307 redirect | **9,905** | n/a | 1,147 | 1,191 | 1,749 | 4,336 |
| Sync | GET small gzipped JSON | **14,095** | n/a | 2,322 | 2,350 | 3,717 | 7,045 |
| Sync | GET gzip, 64 KiB decoded | **13,427** | n/a | 2,211 | 2,327 | 3,357 | 5,924 |

Across 40 matched async request workloads, FogHTTP delivered a median of 99%
of aiohttp's throughput. For the small JSON GET, p95 latency was 1.14 ms with
FogHTTP and 0.80 ms with aiohttp.

## Repeated requests to one upstream and through a proxy

Successful requests per second with a reused client. The GET used a base
URL, default headers and query parameters. The CONNECT rows count completed
HTTPS requests through the proxy.

| Mode | Workload | FogHTTP | HTTPX | HTTPXYZ |
| --- | --- | ---: | ---: | ---: |
| Async | GET with client defaults | **9,754** | 2,266 | 2,682 |
| Async | HTTPS via CONNECT | **11,156** | 1,767 | 3,048 |
| Sync | GET with client defaults | **11,339** | 2,270 | 2,346 |
| Sync | HTTPS via CONNECT | **10,996** | 2,266 | 2,241 |

## Response streaming

Completed response bodies per second. Each client read the entire body as
bytes or iterated over all its lines.

| Mode | Workload | FogHTTP | aiohttp | HTTPX | HTTPXYZ |
| --- | --- | ---: | ---: | ---: | ---: |
| Async | 64 KiB as bytes | 5,745 | **9,489** | 2,070 | 2,801 |
| Async | 1 MiB as bytes | **1,415** | 1,295 | 741 | 804 |
| Async | 10,000 short lines | 196 | 113 | 495 | **544** |
| Async | One 1 MiB line | 250 | n/a | 616 | **670** |
| Sync | 64 KiB as bytes | **5,113** | n/a | 2,165 | 2,263 |
| Sync | 1 MiB as bytes | **2,090** | n/a | 1,123 | 1,176 |
| Sync | 10,000 short lines | 184 | n/a | 576 | **597** |
| Sync | One 1 MiB line | 196 | n/a | 676 | **719** |

aiohttp's default line reader rejected the 1 MiB line.

The run finished on 29 November 2026 with the FogHTTP 0.4.2 candidate, CPython
3.11.14 and an Apple M4 Pro on local HTTP/1.1. Peers were aiohttp 3.14.5,
HTTPX 0.29.0, HTTPXYZ 0.42.1 and Zapros 0.27.0 with its default backend or
pyreqwest 0.16.0. [Measured commit](https://github.com/AmberFog/foghttp/commit/9525b26e0b4f51ba447bf860d9b4dc1aea036fbb) · [Benchmark code and methodology](https://github.com/AmberFog/FogHttpBenchmark)
