# Retry Policy

The default for retries is off. Use `RetryPolicy` with `Client` or `AsyncClient`.
FogHTTP can retry a request after specified response statuses. A network error can
cause a retry only before FogHTTP gets response headers.

```python
import foghttp

with foghttp.Client(retry=foghttp.RetryPolicy(retries=2)) as client:
    response = client.get("https://httpbin.org/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

`retries` sets the maximum number of retries for one logical request. Without
redirects, FogHTTP can make a maximum of three attempts with `retries=2`.
`max_redirects` sets a different limit for redirects.

FogHTTP uses the same rules for buffered and streaming requests with `Client` and
`AsyncClient`. For streams, retries stop before you get the response object.
FogHTTP cannot retry the request if an error occurs while you read the stream.

## Defaults

| Option | Default | Meaning |
|---|---:|---|
| `retries` | `2` | Maximum number of retries after the initial send. |
| `backoff` | `0.1` | Base exponential delay in seconds. |
| `jitter` | `0.1` | Maximum random delay in seconds that FogHTTP adds to each backoff. |
| `retry_on.statuses` | `429`, `502`, `503`, `504` | Response statuses that can cause a retry. |
| `retry_on.exceptions` | `NetworkError` | Transport failure that can cause a retry before FogHTTP gets the response headers. |
| `methods` | `GET`, `HEAD`, `OPTIONS`, `QUERY`, `TRACE` | Methods for automatic retries. |

The initial value of `n` is 0. The delay is `backoff * 2**n + uniform(0, jitter)`.
FogHTTP uses the first `Retry-After` value that it can read as seconds or an HTTP
date. If this interval is longer, FogHTTP uses it. The maximum delay is 2147483647
seconds. The shared `Timeouts.total` deadline includes body reads, redirects and
delays.

Use `RetryConditions` to select statuses and exception types.

```python
import foghttp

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

with foghttp.Client(retry=retry) as client:
    print(client.get("https://httpbin.org/status/503").status_code)  # 503
```

Use an empty tuple to disable a trigger category. `NetworkError` is the only
permitted exception type. Local upload errors and FogHTTP timeouts do not cause
network retries. After FogHTTP gets response headers, body errors do not cause
retries.

## Method And Body Safety

The default method set does not include `POST`. This prevents an automatic retry
that can cause the same side effect again. Change `methods` only for endpoints
that guarantee a safe retry.

```python
import foghttp

retry = foghttp.RetryPolicy(methods=("GET", "PUT", "POST"))
print(sorted(retry.methods))  # ['GET', 'POST', 'PUT']
```

FogHTTP can retry a request only if the policy includes its method. For a nonempty
body, FogHTTP must also have a source that it can read again.

| Body source | Replayable |
|---|---|
| `bytes`, `str`, `json=`, encoded `data=` | Yes |
| bytes-like multipart parts | Yes |
| zero-argument stream or multipart factory | Yes, if it returns a new source with equivalent contents |
| direct iterator, async iterator, or file-like `content=` | No |
| direct file or stream multipart part | No |

RFC 10008 classifies `QUERY` as safe and idempotent. Thus, the default method set
includes QUERY. If FogHTTP cannot send the body again, it does not retry the
request. For a matching status or network error, it records `block_non_replayable`
with reason `non_replayable_body`. The caller gets the response or the initial
error.

The public API has no `body_replayable=True` parameter. If you can safely make a
new stream for each attempt, use a zero-argument factory.

<a id="ordering-and-resources"></a>

## Sequence and resources

FogHTTP makes the redirect decision before the retry decision. For each retry,
FogHTTP selects the route again and calls the applicable `before_send` and
`on_response_headers` hooks.

Before a status retry, FogHTTP reads and discards the body. FogHTTP uses the read
and total deadlines. If a read error occurs, FogHTTP stops. It can use a clean
connection again. If a connection error occurs before FogHTTP gets the response
headers, FogHTTP discards the connection.

FogHTTP releases the request slot before the delay. Cancellation stops an
asynchronous retry during this delay and releases the request resources.

## Observability

With `RetryPolicy`, FogHTTP makes one immutable `RetryTrace` for each logical
request. For buffered and streaming responses, use `response.retry_trace`. For a
terminal `FogHTTPError` from the native transport, use `error.retry_trace`. An
error before transport execution can have no trace. Without a retry policy,
FogHTTP does not collect attempt history. The property returns `None`.

For status 503, the example gives two `retry` decisions and then `stop` with
`retries_exhausted`.

```python
import foghttp

retry = foghttp.RetryPolicy(retries=2, backoff=0, jitter=0)
with foghttp.Client(retry=retry) as client:
    try:
        response = client.get("https://httpbin.org/status/503")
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
| `attempts` | Immutable tuple in attempt sequence, with a maximum of `retries + 1` entries. |
| `outcome` | `response` if the transport returned a response object or `error` if it raised an exception. |
| `status_code` | Last response status or `None` if there is no response. |
| `error_type` | Diagnostic name of the last public exception class or `None` if there is no exception. |
| `elapsed` | Time in seconds from the start of the logical request to the response or error. |

Each `RetryAttempt` gives data for one policy cycle. Redirects stay in this cycle.
Policy or pool errors can stop the cycle before the socket sends data. The trace
includes the last attempt. If the policy made no decision, `decision` and `reason`
are `None`. The trace keeps the decision and reason for a method restriction,
replay block or retry exhaustion.

Attempt numbers start at 1 and `redirect_hop` starts at 0. `decision_elapsed` and
`completed_elapsed` are seconds from the start of the logical request. `backoff`
is the selected delay. Cancellation or timeout can decrease it. A buffered attempt
can contain a status and a subsequent body error. A timeout during backoff is part
of the logical trace and does not change the last attempt.

`RetryTraceOutcome.RESPONSE` means that the caller got a response. This includes
4xx and 5xx responses. `HTTPStatusError` keeps the response trace. For streams,
FogHTTP stops the trace at the response headers. Cancellation can stop the native
task before it sends a trace or events to Python. If FogHTTP cannot attach a
trace, it reports the failure with `sys.unraisablehook` and keeps the terminal
request error.

Traces show the normalized origin, method, times and decision fields. They do not
include paths, query strings, credentials, headers or bodies.

When the transport returns, telemetry sends `RETRY_DECISION` records. Each record
includes the trigger, decision, reason, attempt, backoff and elapsed nanoseconds
at the time of the decision. A subsequent body error can occur in the trace
without a change to the event. Refer to [Telemetry](./telemetry.md).
