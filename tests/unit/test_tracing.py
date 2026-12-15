import re
from typing import Any

import pytest
from unit_support import new_id, record

from report.tracing import current_trace, from_record, outgoing_traceparent, trace_scope

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
PARENT_ID = "00f067aa0ba902b7"
HEX_32 = re.compile(r"[0-9a-f]{32}")
HEX_16 = re.compile(r"[0-9a-f]{16}")


@pytest.mark.parametrize("flags", ["01", "00"])
def test_from_record_should_continue_trace_when_traceparent_valid(flags: str) -> None:
    context = from_record(record("{}", f"00-{TRACE_ID}-{PARENT_ID}-{flags}"))

    assert context.trace_id == TRACE_ID
    assert context.flags == flags
    assert HEX_16.fullmatch(context.span_id)
    assert context.span_id != PARENT_ID


def test_from_record_should_generate_trace_when_attribute_missing() -> None:
    context = from_record(record("{}"))

    assert HEX_32.fullmatch(context.trace_id)
    assert context.trace_id != "0" * 32
    assert context.flags == "01"


@pytest.mark.parametrize(
    "traceparent",
    [
        pytest.param(f"01-{TRACE_ID}-{PARENT_ID}-01", id="bad version"),
        pytest.param(f"ff-{TRACE_ID}-{PARENT_ID}-01", id="forbidden version"),
        pytest.param(f"00-{TRACE_ID[:-1]}-{PARENT_ID}-01", id="short trace id"),
        pytest.param(f"00-{TRACE_ID}a-{PARENT_ID}-01", id="long trace id"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID[:-1]}-01", id="short parent id"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID}a-01", id="long parent id"),
        pytest.param(f"00-{TRACE_ID.upper()}-{PARENT_ID}-01", id="uppercase trace id"),
        pytest.param(f"00-{PARENT_ID.upper()}{PARENT_ID.upper()}-{PARENT_ID}-01", id="uppercase hex letters"),
        pytest.param(f"00-{'g' * 32}-{PARENT_ID}-01", id="non-hex trace id"),
        pytest.param(f"00-{TRACE_ID}-{'z' * 16}-01", id="non-hex parent id"),
        pytest.param(f"00-{'0' * 32}-{PARENT_ID}-01", id="all-zero trace id"),
        pytest.param(f"00-{TRACE_ID}-{'0' * 16}-01", id="all-zero parent id"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID}-zz", id="non-hex flags"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID}-1", id="short flags"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID}-011", id="long flags"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID}-01\n", id="trailing newline"),
        pytest.param(f"00-{TRACE_ID}-{PARENT_ID}", id="missing flags"),
        pytest.param("", id="empty"),
        pytest.param("garbage", id="not a traceparent"),
    ],
)
def test_from_record_should_generate_trace_when_traceparent_malformed(traceparent: str) -> None:
    context = from_record(record("{}", traceparent))

    assert HEX_32.fullmatch(context.trace_id)
    assert context.trace_id != TRACE_ID
    assert context.flags == "01"


@pytest.mark.parametrize(
    "message_attributes",
    [
        pytest.param(None, id="attributes null"),
        pytest.param({}, id="attributes empty"),
        pytest.param({"traceparent": "not-a-mapping"}, id="attribute not an object"),
        pytest.param({"traceparent": {}}, id="string value absent"),
        pytest.param({"traceparent": {"stringValue": 42}}, id="string value not text"),
        pytest.param({"traceparent": {"stringValue": None}}, id="string value null"),
    ],
)
def test_from_record_should_generate_trace_when_attribute_has_unexpected_shape(
    message_attributes: Any,
) -> None:
    context = from_record({"messageId": new_id(), "messageAttributes": message_attributes})

    assert HEX_32.fullmatch(context.trace_id)
    assert context.flags == "01"


def test_from_record_should_generate_different_trace_ids_when_called_twice_without_traceparent() -> None:
    assert from_record(record("{}")).trace_id != from_record(record("{}")).trace_id


def test_outgoing_traceparent_should_keep_trace_id_and_flags_and_use_new_span_id_when_context_given() -> None:
    context = from_record(record("{}", f"00-{TRACE_ID}-{PARENT_ID}-00"))

    value = outgoing_traceparent(context)

    match = re.fullmatch(rf"00-{TRACE_ID}-([0-9a-f]{{16}})-00", value)
    assert match
    assert match.group(1) not in {PARENT_ID, context.span_id}


def test_trace_scope_should_expose_context_inside_and_clear_it_after_when_block_completes() -> None:
    with trace_scope(record("{}", f"00-{TRACE_ID}-{PARENT_ID}-01")) as context:
        assert current_trace.get() is context

    assert current_trace.get() is None


def test_trace_scope_should_clear_context_when_block_raises() -> None:
    with pytest.raises(RuntimeError), trace_scope(record("{}")):
        raise RuntimeError("boom")

    assert current_trace.get() is None
