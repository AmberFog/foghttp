# Retry Policy

Retries are off by default. Pass a `RetryPolicy` to either client to retry
eligible response statuses and network errors before headers arrive.

```python
import foghttp

with foghttp.Client(retry=foghttp.RetryPolicy(retries=2)) as client:
    response = client.get("https://api.example.com/items")
    response.raise_for_status()
```

`retries` is the number of additional sends allowed by retry decisions across
one logical request. With no redirects, a policy with `retries=2` can therefore
make at most three attempts. Redirect hops are bounded separately by
`max_redirects`. The same policy contract is available on `Client` and
`AsyncClient`, including buffered and streaming response entry points. For a
streaming response, retries finish before the response object is exposed. Failures while the caller consumes the returned response body are not retried.

## Defaults

| Option | Default | Meaning |
|---|---:|---|
| `retries` | `2` | Additional attempts after the initial send. |
| `backoff` | `0.1` | Base exponential delay in seconds. |
| `jitter` | `0.1` | Maximum random delay added to each backoff, in seconds. |
| `retry_on.statuses` | `429`, `502`, `503`, `504` | Response statuses eligible for retry. |
| `retry_on.exceptions` | `NetworkError` | Pre-header transport failure eligible for retry. |
| `methods` | `GET`, `HEAD`, `OPTIONS`, `QUERY`, `TRACE` | Methods eligible for automatic retry. |

The delay before retry number `n`, starting at zero, is
`backoff * 2**n + uniform(0, jitter)`. A valid `Retry-After` delta or HTTP date
on a retryable response is honored as a minimum delay. Backoff and response
draining remain inside the request's shared `Timeouts.total` budget, including
any redirect hops in the same logical request. Malformed `Retry-After` values
are ignored, and accepted server delays are capped by the same duration ceiling
as local numeric options.

Pass `RetryConditions` to choose statuses and exception types.

```python
conditions = foghttp.RetryConditions(
    statuses=(429, 503),
    exceptions=(foghttp.NetworkError,),
)

retry = foghttp.RetryPolicy(
    retries=3,
    backoff=0.2,
    jitter=0.05,
    retry_on=conditions,
)
```

Use an empty tuple to disable a trigger category. The current exception
contract supports `NetworkError` only. Local upload-provider failures and
FogHTTP timeout exceptions are not classified as retryable network failures.
Response-body failures after headers are also not retried.

## Method And Body Safety

`POST` is deliberately absent from the default method set. This prevents an
automatic retry from duplicating a side effect. Applications can explicitly
replace `methods` when the endpoint guarantees that repeating the operation is safe.

```python
retry = foghttp.RetryPolicy(methods=("GET", "PUT", "POST"))
```

Method eligibility is necessary but not sufficient. A non-empty request body
must also be replayable.

| Body source | Replayable |
|---|---|
| `bytes`, `str`, `json=`, encoded `data=` | Yes |
| bytes-like multipart parts | Yes |
| zero-argument stream or multipart factory | Yes, if it returns equivalent fresh content |
| direct iterator, async iterator, or file-like `content=` | No |
| direct file or stream multipart part | No |

RFC 10008 classifies `QUERY` as safe and idempotent, so it is enabled by
default. A body-bearing QUERY is still retried only when its provider is
replayable. If a matching response or network failure occurs with a
non-replayable body, FogHTTP returns the response or raises the original error
without a second send and records `block_non_replayable` with reason
`non_replayable_body`.

There is no public `body_replayable=True` escape hatch. Use a zero-argument
factory when a stream can be recreated safely for every attempt.

## Ordering And Resources

Retry runs inside the Rust transport policy pipeline. Redirect classification
has priority for a response that is both a redirect and listed in retry
statuses. Each new retry attempt reruns route selection and lightweight
`before_send`/`on_response_headers` policy hooks.

Before retrying a status response, FogHTTP drains its body under the configured
read and total deadlines. A clean keep-alive connection can then return to the
pool. A connection that fails before headers is not reused. The request slot is
released before backoff, so sleeping retries do not occupy active transport
capacity. Cancelling an async request cancels its pending backoff and releases
the logical request lifecycle.

## Observability

A request made by a client with `RetryPolicy` exposes one immutable,
request-scoped `RetryTrace` when transport execution returns a buffered or
streaming response, or raises a terminal `FogHTTPError`. Responses provide it
as `response.retry_trace`. Terminal `FogHTTPError` instances provide the same
property. Errors raised before native transport execution are outside this
contract. A client without a retry policy returns `None`, so the default path
does not collect attempt history or allocate terminal trace values.

```python
try:
    response = client.get("https://api.example.com/items")
except foghttp.FogHTTPError as error:
    trace = error.retry_trace
else:
    trace = response.retry_trace

if trace is not None:
    for attempt in trace.attempts:
        print(attempt.attempt, attempt.decision, attempt.reason)
```

| Field | Meaning |
|---|---|
| `attempts` | Ordered immutable tuple, bounded to at most `retries + 1` entries. |
| `outcome` | `response` when the transport returned a response object, or `error` when it raised. |
| `status_code` | Final response status, otherwise `None`. |
| `error_type` | Diagnostic name of the final public exception class, otherwise `None`. |
| `elapsed` | Total logical-request time in seconds through the returned response or error. |

Each `RetryAttempt` describes one policy cycle. Redirects stay within that
cycle. Policy or pool errors can finish it before any socket send. The trace
includes the terminal attempt. `decision` and `reason` are `None` if policy
made no decision on that attempt. A terminal method restriction, replay block
or exhaustion retains its decision and reason.

Attempt numbers start at 1 and `redirect_hop` at 0. `decision_elapsed` and
`completed_elapsed` are seconds from the start of the logical request.
`backoff` is the selected delay. Cancellation or timeout can shorten it.
A buffered attempt can contain both a status and a subsequent body error.
A timeout during backoff belongs to the logical trace and leaves the preceding
attempt intact.

`RetryTraceOutcome.RESPONSE` means that a response was returned, including a
4xx or 5xx. `HTTPStatusError` retains the response trace. For a stream, the
trace ends at headers. Cancellation can end the native task before it delivers
any trace or events to Python. A rare failure to attach a trace reports via
`sys.unraisablehook` while preserving the terminal request error.

Traces expose the normalized origin, method, timings and decision fields.
They omit paths, query strings, credentials, headers and bodies. Telemetry
delivers `RETRY_DECISION` records when the transport returns, including the
trigger, decision, reason, attempt, backoff and elapsed nanoseconds as of the
decision. A later body failure can appear on the trace without changing that
event. See [Telemetry](./telemetry.md).
