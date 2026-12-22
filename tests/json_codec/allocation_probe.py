"""Compare peak allocations for equivalent int, IntEnum and Enum requests."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, IntEnum
import json
import sys
import tracemalloc
from uuid import UUID

import foghttp


ITEM_COUNT = 32_768
_URL = "https://example.invalid"


class Code(IntEnum):
    # Outside the small-integer cache on all supported CPython versions.
    LARGE = 4096
    NEXT = 4097


class Status(Enum):
    FIRST = Code.LARGE.value
    SECOND = Code.NEXT.value


class Reading(float, Enum):
    NORMAL = 2.5


class Detailed(Enum):
    FIRST = 4096
    SECOND = 4097
    THIRD = 4098

    def __init__(self, number: int) -> None:
        self.__dict__.update({f"label_{index}": number for index in range(100)})


@dataclass
class Metadata:
    count: int | Status


@dataclass
class Event:
    status: Status | int


def _fallback_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    # Compare identical output from rows with and without a nested callback.
    encoder = json.encoder.c_make_encoder
    try:
        json.encoder.c_make_encoder = None
        records = [Event(Status.FIRST) for _ in range(4096)]
        plain = [Event(Status.FIRST.value) for _ in records]
        expected, plain_peak = _measure(client, plain)
        actual, record_peak = _measure(client, records)
    finally:
        json.encoder.c_make_encoder = encoder
    return {
        "same_fallback": expected is not None and actual == expected,
        "fallback_peak": plain_peak,
        "event_peak": record_peak,
    }


def _enum_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    states = Enum("States", {f"STATE_{index}": index + 4096 for index in range(150)})
    members = (list(states) * (ITEM_COUNT // len(states) + 1))[:ITEM_COUNT]
    codes = [member.value for member in members]
    rows = [{"id": number, "state": code} for number, code in enumerate(codes)]
    nested = [{"id": number, "state": state} for number, state in enumerate(members)]
    expected, flat_peak = _measure(client, rows)
    records, nested_peak = _measure(client, nested)
    # Cycle through the entire enumeration before a large, unrelated table.
    table = rows[:2048]
    reference, codes_peak = _measure(client, {"states": codes, "data": table})
    actual, members_peak = _measure(client, {"states": members, "data": table})
    return {
        "same_enums": reference == actual and expected == records,
        "codes_peak": codes_peak,
        "members_peak": members_peak,
        "flat_peak": flat_peak,
        "nested_records_peak": nested_peak,
    }


def _mixed_enum_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    states = Enum("States", {f"STATE_{index}": index for index in range(8000)})
    members = list(states)
    codes = list(range(len(members)))
    small = [{"id": 1}]
    expected, baseline = _measure(client, {"states": codes, "data": small})
    prefix = [0] * 129
    padded = prefix + members
    reference = json.dumps(prefix + codes, separators=(",", ":")).encode()
    tracemalloc.start()
    try:
        same = client.build_request("POST", _URL, json={"states": members, "data": small}).content == expected
        prefix_matches = client.build_request("POST", _URL, json=padded).content == reference
        retained, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # Each reference to the same group would need its own copy in a snapshot.
    groups = [[members[0]]] * ITEM_COUNT
    plain, groups_baseline = _measure(client, [codes, {}, *([[0]] * ITEM_COUNT)])
    grouped, groups_peak = _measure(client, [members, {}, *groups])
    return {
        "same_mixed": same,
        "same_prefix": prefix_matches,
        "same_groups": grouped == plain,
        "groups_baseline": groups_baseline,
        "groups_peak": groups_peak,
        "mixed_retained": retained,
        "mixed_peak": peak,
        "mixed_baseline": baseline,
    }


def _cold_enum_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    # Keep the enum alive after dropping the request. Reading every __dict__
    # can leave those dictionaries attached to the class for its entire life.
    states = Enum("States", {f"STATE_{index}": index for index in range(8000)})
    members = list(states)
    expected, baseline = _measure(client, list(range(len(members))))
    # A short outer list can still contain thousands of different members.
    wrapped = {"payload": {"states": members}}
    padded = [members[0]] * 23 + [members]
    mixed = [0, *members]
    with_prefix = b"[0," + expected[1:]
    batches = [members[start : start + 500] for start in range(0, len(members), 500)]
    grouped = json.dumps(
        [list(range(start, start + 500)) for start in range(0, len(members), 500)],
        separators=(",", ":"),
    ).encode()
    tracemalloc.start()
    try:
        same = client.build_request("POST", _URL, json=members).content == expected
        prefix_matches = client.build_request("POST", _URL, json=mixed).content == with_prefix
        batches_match = client.build_request("POST", _URL, json=batches).content == grouped
        short = client.build_request("POST", _URL, json=padded).content == b"[" + b"0," * 23 + expected + b"]"
        deep = client.build_request("POST", _URL, json=wrapped).content == b'{"payload":{"states":' + expected + b"}}"
        retained, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # A repeated prefix containing a nested list must still count its members.
    prefix = [members[0], members, *([members[1]] * 1024)]
    with_nested, nested_baseline = _measure(client, [0, list(range(len(members))), *([1] * 1024)])
    nested, nested_peak = _measure(client, prefix)
    table = [{"id": number} for number in range(2048)]
    reference, table_peak = _measure(client, {"states": list(range(1025)), "data": table})
    actual, mixed_peak = _measure(client, {"states": members[:1025], "data": table})
    return {
        "same_cold": all(
            (same, prefix_matches, batches_match, short, deep, nested == with_nested, reference == actual),
        ),
        "nested_baseline": nested_baseline,
        "cold_nested": nested_peak,
        "codes_baseline": baseline,
        "first_use_peak": peak,
        "retained": retained,
        "cold_table": table_peak,
        "cold_mixed": mixed_peak,
    }


def _interleaved_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    # Both orders contain the same members and yield identical JSON bytes.
    left = list(Enum("Left", {f"STATE_{index}": index for index in range(100)}))
    right = list(Enum("Right", {f"STATE_{index}": index for index in range(100)}))
    table = [{"id": number, "state": 1} for number in range(2048)]
    mixed = left + right
    mixed[1::2] = right[1::2] + left[1::2]
    grouped, grouped_peak = _measure(client, {"states": left + right, "data": table})
    alternate, mixed_peak = _measure(client, {"states": mixed, "data": table})
    return {
        "same_classes": grouped is not None and grouped == alternate,
        "two_classes_peak": grouped_peak,
        "interleaved_peak": mixed_peak,
    }


def _enum_order_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    states = Enum("States", {f"STATE_{index}": index for index in range(1024)})
    unique = list(states)
    codes, codes_peak = _measure(client, list(range(len(unique))))
    # CPython materializes member dictionaries on the first inspection.
    initial, cold_peak = _measure(client, unique)
    members, unique_peak = _measure(client, unique)
    subset = unique[:512]
    grouped = [state for state in subset for _ in range(8)]
    cycled = subset * 8
    table = [{"id": number, "state": 1} for number in range(2048)]
    plain, table_peak = _measure(client, {"states": list(range(len(subset))) * 8, "data": table})
    first, grouped_peak = _measure(client, {"states": grouped, "data": table})
    second, cycled_peak = _measure(client, {"states": cycled, "data": table})
    for member in subset:
        member.__dict__.update(code=member.value, label=member.name, active=True, group="public")
    detail, detail_peak = _measure(client, {"states": cycled, "data": table})
    return {
        "same_ordered_values": initial == members == codes
        and second == detail == plain
        and first is not None
        and json.loads(first) == {"states": [state.value for state in grouped], "data": table},
        "unique_codes_peak": codes_peak,
        "cold_peak": cold_peak,
        "unique_peak": unique_peak,
        "table_peak": table_peak,
        "grouped_peak": grouped_peak,
        "cycled_peak": cycled_peak,
        "detail_peak": detail_peak,
    }


def _record_metrics(client: foghttp.Client) -> dict[str, int | bool]:
    states = Enum("States", {f"STATE_{index}": index + 4096 for index in range(150)})
    rows = [{"id": number, "state": Code.LARGE.value} for number in range(2048)]
    wide = [{"id": number, "state": states.STATE_0} for number in range(2048)]
    meta = Metadata(Code.LARGE.value)
    expected, baseline = _measure(client, {"meta": {"count": meta.count}, "data": rows})
    reference, float_peak = _measure(client, {"reading": 2.5, "data": rows})
    with_reading, reading_peak = _measure(client, {"reading": Reading.NORMAL, "data": rows})
    first, first_peak = _measure(client, {"meta": meta, "data": rows})
    last, last_peak = _measure(client, {"data": rows, "meta": meta})
    meta.__dict__["_flags"] = []
    private, private_peak = _measure(client, {"meta": meta, "data": rows})
    nested, nested_peak = _measure(client, {"meta": Metadata(Status.FIRST), "data": rows})
    numeric, numeric_peak = _measure(client, {"meta": Metadata(Code.LARGE), "data": rows})
    records, wide_peak = _measure(client, {"meta": meta, "data": wide})
    metadata = [Metadata(index) for index in range(129)]
    many, many_peak = _measure(client, {"meta": metadata, "data": rows})
    plain = [{"count": index} for index in range(len(metadata))]
    simple, simple_peak = _measure(client, {"meta": plain, "data": rows})
    return {
        "same_reading": reference == with_reading,
        "float_peak": float_peak,
        "reading_peak": reading_peak,
        "same_records": many == simple
        and expected == first == records == private == nested == numeric
        and last == json.dumps({"data": rows, "meta": {"count": meta.count}}, separators=(",", ":")).encode(),
        "plain_peak": baseline,
        "first_peak": first_peak,
        "last_peak": last_peak,
        "private_peak": private_peak,
        "metadata_enum_peak": nested_peak,
        "metadata_code_peak": numeric_peak,
        "wide_peak": wide_peak,
        "many_peak": many_peak,
        "simple_peak": simple_peak,
    }


def _measure(client: foghttp.Client, payload: object) -> tuple[bytes | None, int]:
    tracemalloc.start()
    try:
        request = client.build_request("POST", _URL, json=payload)
        return request.content, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def allocation_metrics() -> dict[str, int | bool]:
    # This subprocess may inherit PYTHONTRACEMALLOC. Discard its startup traces.
    tracemalloc.stop()
    with foghttp.Client() as client:
        client.build_request("POST", _URL, json=[Code.LARGE, Code.LARGE.value, Status.FIRST])
        # Alternate members so reusing just the last conversion cannot hide a copy.
        plain, int_peak = _measure(client, [Code.LARGE.value, Code.NEXT.value] * (ITEM_COUNT // 2))
        numbers, int_enum_peak = _measure(client, [Code.LARGE, Code.NEXT] * (ITEM_COUNT // 2))
        statuses, enum_peak = _measure(client, [Status.FIRST, Status.SECOND] * (ITEM_COUNT // 2))
        detailed, detailed_peak = _measure(client, list(Detailed) * (ITEM_COUNT // 3))
        expected_details = json.dumps([4096, 4097, 4098] * (ITEM_COUNT // 3), separators=(",", ":")).encode()
        at = datetime.fromisoformat("2026-01-01T12:30:00")
        uid = UUID(int=42)
        rows = [{"id": number, "state": Code.LARGE.value} for number in range(2048)]
        records = [{"id": number, "state": Status.FIRST} for number in range(2048)]
        expected, rows_peak = _measure(client, {"at": at.isoformat(), "uid": str(uid), "data": rows})
        dated, dated_peak = _measure(client, {"at": at, "uid": uid, "data": rows})
        encoded, records_peak = _measure(client, {"at": at, "uid": uid, "data": records})
        nested, nested_peak = _measure(client, {"values": [Status.FIRST, Status.SECOND] * (ITEM_COUNT // 2)})
        record_metrics = _record_metrics(client)
        enum_metrics = _enum_metrics(client)
        mixed_metrics = _mixed_enum_metrics(client)
        cold_metrics = _cold_enum_metrics(client)
        interleaved_metrics = _interleaved_metrics(client)
        order_metrics = _enum_order_metrics(client)
        fallback_metrics = _fallback_metrics(client)
    return {
        **record_metrics,
        **enum_metrics,
        **cold_metrics,
        **mixed_metrics,
        **interleaved_metrics,
        **order_metrics,
        **fallback_metrics,
        "same_body": plain is not None
        and plain == numbers == statuses
        and detailed == expected_details
        and expected == dated == encoded
        and nested == b'{"values":' + plain + b"}",
        "int_peak": int_peak,
        "int_enum_peak": int_enum_peak,
        "enum_peak": enum_peak,
        "detailed_peak": detailed_peak,
        "rows_peak": rows_peak,
        "dated_peak": dated_peak,
        "records_peak": records_peak,
        "nested_peak": nested_peak,
    }


if __name__ == "__main__":
    sys.stdout.write(json.dumps(allocation_metrics()))
