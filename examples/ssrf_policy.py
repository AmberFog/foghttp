# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "foghttp",
# ]
#
# [tool.uv.sources]
# foghttp = { path = "../", editable = true }
# ///

import foghttp


def main() -> None:
    policy = foghttp.SSRFPolicy(
        allowed_schemes=("https",),
        allowed_domains=("httpbin.org",),
    )
    with foghttp.Client(ssrf=policy) as client:
        response = client.get("https://httpbin.org/get")
        response.raise_for_status()
        print("allowed:", response.url, "status:", response.status_code)

        try:
            client.get("https://example.com/")
        except foghttp.SSRFError as error:
            print("blocked:", error.reason.value)
        else:
            msg = "The policy did not block the other domain."
            raise RuntimeError(msg)


if __name__ == "__main__":
    main()
