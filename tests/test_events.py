"""Tests for get_events."""

from unittest.mock import AsyncMock

import pytest

from dolibarr_mcp.config import Config
from dolibarr_mcp.dolibarr_client import (
    EVENT_OBJECT_FILTERS,
    DolibarrClient,
    DolibarrValidationError,
)
from dolibarr_mcp.tools import events


def _client():
    client = DolibarrClient(Config(
        dolibarr_url="https://test.dolibarr.com/api/index.php",
        api_key="test_key",
    ))
    client.request = AsyncMock(return_value=[])
    return client


@pytest.mark.asyncio
async def test_events_are_listed_newest_first():
    client = _client()

    await client.get_events(limit=5)

    assert client.request.call_args.args == ("GET", "agendaevents")
    assert client.request.call_args.kwargs["params"] == {
        "limit": 5,
        "sortfield": "t.datep",
        "sortorder": "DESC",
    }


@pytest.mark.asyncio
async def test_invoice_events_filter_on_the_linked_element():
    client = _client()

    await client.get_events(object_type="invoice", object_id=42)

    assert client.request.call_args.kwargs["params"]["sqlfilters"] == (
        "(t.elementtype:=:'invoice') and (t.fk_element:=:42)"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("object_type, expected", [
    ("thirdparty", "(t.fk_soc:=:7)"),
    ("project", "(t.fk_project:=:7)"),
    ("proposal", "(t.elementtype:=:'propal') and (t.fk_element:=:7)"),
    ("supplier_invoice", "(t.elementtype:=:'invoice_supplier') and (t.fk_element:=:7)"),
])
async def test_object_types_map_to_their_dolibarr_link(object_type, expected):
    client = _client()

    await client.get_events(object_type=object_type, object_id=7)

    assert client.request.call_args.kwargs["params"]["sqlfilters"] == expected


@pytest.mark.asyncio
async def test_code_filter_combines_with_the_object_filter():
    client = _client()

    await client.get_events(object_type="invoice", object_id=42, code="AC_BILL_SENTBYMAIL")

    assert client.request.call_args.kwargs["params"]["sqlfilters"] == (
        "(t.elementtype:=:'invoice') and (t.fk_element:=:42) and (t.code:=:'AC_BILL_SENTBYMAIL')"
    )


@pytest.mark.asyncio
async def test_code_filter_alone():
    client = _client()

    await client.get_events(code="AC_BILL_SENTBYMAIL")

    assert client.request.call_args.kwargs["params"]["sqlfilters"] == "(t.code:=:'AC_BILL_SENTBYMAIL')"


@pytest.mark.asyncio
async def test_explicit_sort_replaces_the_default():
    client = _client()

    await client.get_events(sortfield="t.id", sortorder="ASC", page=3)

    params = client.request.call_args.kwargs["params"]
    assert (params["sortfield"], params["sortorder"], params["page"]) == ("t.id", "ASC", 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"object_type": "invoice"},
    {"object_id": 3},
    {"object_type": "nope", "object_id": 3},
    {"code": "X') or (t.id:>:'0"},
])
async def test_incomplete_or_unknown_object_filter_is_rejected(kwargs):
    client = _client()

    with pytest.raises(DolibarrValidationError):
        await client.get_events(**kwargs)

    client.request.assert_not_called()


def test_tool_offers_every_supported_object_type():
    schema = events.TOOLS[0].inputSchema
    assert schema["properties"]["object_type"]["enum"] == sorted(EVENT_OBJECT_FILTERS)
