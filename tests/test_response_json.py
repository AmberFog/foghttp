from json import JSONDecodeError
import subprocess
import sys
from types import new_class
from typing import Any
from unittest.mock import Mock

import pytest

import foghttp
from foghttp.methods import GET
from foghttp.status_codes.success import OK


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b'"\xc3\xa9 \\u20ac \\ud83d\\ude80"', "\u00e9 \u20ac \U0001f680"),
        (b'"\\"\\\\\\b\\f\\n\\r\\t\\u0000"', '"\\\b\f\n\r\t\x00'),
        (
            b"[-7,1.25,1e-7,9007199254740993,18446744073709551615]",
            [-7, 1.25, 1e-7, 9007199254740993, 18446744073709551615],
        ),
        (b'{"items":[null,true,false,{},[]]}', {"items": [None, True, False, {}, []]}),
        (b"null", None),
        (b"false", False),
        (b"0", 0),
    ],
    ids=["unicode", "escapes", "numbers", "containers", "null", "boolean", "integer"],
)
def test_response_json_preserves_values(content: bytes, expected: Any) -> None:
    result = _response(content).json()

    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b'{"x":}',
        b"{}{}",
        b'"\xff"',
        b'"\\ud800"',
        b'{"items":[{"\\udc00":0}]}',
        b'{"items":["\\ud800"]}',
        b'{"a":"\\ud800","a":1}',
        b"NaN",
        b"Infinity",
        b"-Infinity",
        b'{"values":[1e400]}',
        b"\xef\xbb\xbf{}",
        "{}".encode("utf-16"),
        "{}".encode("utf-32-be"),
    ],
)
def test_response_json_rejects_invalid_content_with_json_decode_error(content: bytes) -> None:
    with pytest.raises(JSONDecodeError):
        _response(content).json()


def test_response_json_without_native_scanner() -> None:
    # Import the Python scanner in a fresh interpreter, without patching
    # the process-wide JSON decoder used by other tests.
    subprocess.run(
        [
            sys.executable,
            "-c",
            r"""
import sys
sys.modules["_json"] = None
import json
import foghttp

assert json.scanner.make_scanner is json.scanner.py_make_scanner
assert json.decoder.scanstring is json.decoder.py_scanstring

def decode(text):
    return foghttp.Response(200, {}, text.encode(), "", None, "", 0).json()

for text in ['1٢', '1.٢', '1e1٢', r'[1٢,"\u0041"]', r'"\u+041"', r'"\u0_41"', r'{"\u٢٢٢٢":0}', r'"\\\u+041"']:
    try:
        decode(text)
    except json.JSONDecodeError:
        continue
    raise AssertionError(text)
assert decode(r'[12,1.2,1e1,"1٢","\u0041","\\u+041"]') == [12, 1.2, 10.0, "1٢", "A", r"\u+041"]
""",
        ],
        check=True,
        timeout=10,
    )


def test_response_json_decodes_stored_bytes_as_utf8() -> None:
    custom_bytes = new_class("CustomBytes", (bytes,))
    custom_bytes.decode = Mock(return_value="null")

    assert _response(custom_bytes(b'"\xc3\xa9"')).json() == "é"
    with pytest.raises(JSONDecodeError):
        _response(custom_bytes(b'"\xff"')).json()
    custom_bytes.decode.assert_not_called()


def test_response_json_preserves_escaped_keys_pairs_and_literal_backslashes() -> None:
    response = _response(b'{"\\ud83d\\ude80":["\\\\ud800",{"a":1,"a":2}]}')

    assert response.json() == {"\U0001f680": [r"\ud800", {"a": 2}]}


@pytest.mark.parametrize("leaf", [b'"x"', b'"\\u0078"'])
def test_response_json_accepts_equivalent_strings_in_deep_arrays(leaf: bytes) -> None:
    # CPython 3.11 also charges the native JSON scanner against the Python recursion limit.
    depth = 512 if sys.version_info < (3, 12) else 1000
    value = _response(b"[" * depth + leaf + b"]" * depth).json()
    for _ in range(depth):
        value = value[0]

    assert value == "x"


def test_response_json_respects_interpreter_integer_limit() -> None:
    assert _response(b"18446744073709551616").json() == 2**64
    limit = sys.get_int_max_str_digits()
    if not limit:
        pytest.skip("Python decimal conversion limit is disabled")

    with pytest.raises(JSONDecodeError):
        _response(b"1" * (limit + 1)).json()

    assert sys.get_int_max_str_digits() == limit


def _response(content: bytes) -> foghttp.Response:
    url = "https://example.com/json"
    return foghttp.Response(
        status_code=OK,
        headers=foghttp.Headers({"content-type": "application/json"}),
        content=content,
        url=url,
        request=foghttp.RequestInfo(method=GET, url=url, headers=foghttp.Headers()),
        http_version="HTTP/1.1",
        elapsed=0.0,
    )
