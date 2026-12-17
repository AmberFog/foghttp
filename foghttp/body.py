__all__ = ("BodyParameter", "encode_body")

from collections.abc import Mapping, MutableMapping, Sequence
from enum import StrEnum
from inspect import iscoroutine
from typing import Any, TypeAlias, cast
from urllib.parse import urlencode

from . import _json
from ._multipart import normalize_multipart_body
from ._request_body import RequestBody
from ._upload_body import SyncRequestContent, normalize_content_body
from .messages import BODY_DATA_UNSUPPORTED, BODY_PARAMETER_CONFLICT
from .types import JSONCodec, RequestData


CONTENT_TYPE = "content-type"
FORM_URLENCODED_CONTENT_TYPE = "application/x-www-form-urlencoded"
JSON_CONTENT_TYPE = "application/json"
_UrlEncodeData: TypeAlias = Mapping[str, object] | Sequence[tuple[str, object]]


class BodyParameter(StrEnum):
    CONTENT = "content"
    DATA = "data"
    FILES = "files"
    JSON = "json"


def encode_body(  # noqa: WPS211 - preserve explicit keyword-only body options
    *,
    content: SyncRequestContent | object | None,
    data: RequestData,
    files: object | None,
    json: Any,
    headers: MutableMapping[str, str],
    json_codec: JSONCodec = _json,
) -> RequestBody:
    source = _body_parameter(content=content, data=data, files=files, json=json)
    match source:
        case None:
            return RequestBody.replayable_body(None)
        case BodyParameter.CONTENT:
            return normalize_content_body(content)
        case BodyParameter.DATA:
            return RequestBody.replayable_body(_encode_data_body(data, headers))
        case BodyParameter.FILES:
            return normalize_multipart_body(data=data, files=files, headers=headers)
        case BodyParameter.JSON:
            return RequestBody.replayable_body(_encode_json_body(json, headers, json_codec))


def _body_parameter(
    *,
    content: object,
    data: object,
    files: object,
    json: object,
) -> BodyParameter | None:
    sources = []
    if content is not None:
        sources.append(BodyParameter.CONTENT)
    if data is not None and files is None:
        sources.append(BodyParameter.DATA)
    if files is not None:
        sources.append(BodyParameter.FILES)
    if json is not None:
        sources.append(BodyParameter.JSON)
    if len(sources) > 1:
        raise ValueError(BODY_PARAMETER_CONFLICT)
    if sources:
        return sources[0]
    return None


def _encode_data_body(data: RequestData, headers: MutableMapping[str, str]) -> bytes:
    if isinstance(data, bytes):
        return data
    if isinstance(data, str):
        return data.encode("utf-8")

    headers.setdefault(CONTENT_TYPE, FORM_URLENCODED_CONTENT_TYPE)
    try:
        return urlencode(cast("_UrlEncodeData", data), doseq=True).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise TypeError(BODY_DATA_UNSUPPORTED) from exc


def _encode_json_body(json: object, headers: MutableMapping[str, str], codec: JSONCodec) -> bytes:
    body: object = codec.encode(json)
    # A proxy can spoof __class__ and pass isinstance without owning immutable bytes.
    if not issubclass(type(body), bytes):
        if iscoroutine(body):
            body.close()
        msg = "json_codec.encode() must return bytes"
        raise TypeError(msg)
    headers.setdefault(CONTENT_TYPE, JSON_CONTENT_TYPE)
    return cast("bytes", body)
