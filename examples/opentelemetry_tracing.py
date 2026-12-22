# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "foghttp[opentelemetry]",
#     "opentelemetry-sdk>=1.45.2,<2",
# ]
#
# [tool.uv.sources]
# foghttp = { path = "../", editable = true }
# ///

import argparse

import foghttp


def main() -> None:
    parser = argparse.ArgumentParser(description="Print FogHTTP request spans on the console.")
    parser.add_argument("endpoint", help="HTTP endpoint (for example, https://httpbin.org/get)")
    args = parser.parse_args()

    # When the program starts, import the optional SDK.
    from opentelemetry.sdk.trace import TracerProvider  # noqa: PLC0415
    from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor  # noqa: PLC0415

    from foghttp.opentelemetry import OpenTelemetryTracing  # noqa: PLC0415

    provider = TracerProvider(shutdown_on_exit=False)
    try:
        # Send spans to the console only.
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        tracing = OpenTelemetryTracing(tracer_provider=provider)
        with foghttp.Client(tracing=tracing) as client:
            response = client.get(args.endpoint)
            print("status:", response.status_code)
            response.raise_for_status()
    finally:
        # After the client closes, stop the SDK.
        provider.shutdown()


if __name__ == "__main__":
    main()
