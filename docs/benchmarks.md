# Benchmarks

These results are for the **FogHTTP 0.4.2 candidate**. The tables show the median
rates from three runs at a concurrency of 10. **Bold** identifies the highest rate
in each row. `n/a` means that no comparable result was available.

FogHTTP had the highest rates for POST redirects, 64 KiB gzip responses
and HTTPS requests through a CONNECT proxy. aiohttp had a higher rate for
small asynchronous JSON responses. HTTPX and HTTPXYZ had higher rates
for 10,000 short lines and for one 1 MiB line.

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

For 40 equivalent async request workloads, the median throughput of FogHTTP was
99% of the throughput of aiohttp. For the small JSON GET, p95 latency was 1.14 ms
with FogHTTP and 0.80 ms with aiohttp.

<a id="repeated-requests-to-one-upstream-and-through-a-proxy"></a>

## Requests to one upstream and requests through a proxy

The table shows requests that completed without errors in one second with the same
client. The GET used a base URL, default headers and query parameters. The CONNECT
rows count completed HTTPS requests through the proxy.

| Mode | Workload | FogHTTP | HTTPX | HTTPXYZ |
| --- | --- | ---: | ---: | ---: |
| Async | GET with client defaults | **9,754** | 2,266 | 2,682 |
| Async | HTTPS through CONNECT | **11,156** | 1,767 | 3,048 |
| Sync | GET with client defaults | **11,339** | 2,270 | 2,346 |
| Sync | HTTPS through CONNECT | **10,996** | 2,266 | 2,241 |

## Response streaming

The table shows completed response bodies in one second. Each client read the full
body as bytes or read all its lines.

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

The default line reader in aiohttp rejected the 1 MiB line.

The team completed the run on 29 November 2026. It used the FogHTTP 0.4.2
candidate, CPython 3.11.14 and an Apple M4 Pro with local HTTP/1.1. The other
clients were aiohttp 3.14.5, HTTPX 0.29.0, HTTPXYZ 0.42.1 and Zapros 0.27.0.
Zapros used its default backend or pyreqwest 0.16.0.
[Measured commit](https://github.com/AmberFog/foghttp/commit/9525b26e0b4f51ba447bf860d9b4dc1aea036fbb)
· [Benchmark code and methodology](https://github.com/AmberFog/FogHttpBenchmark)
