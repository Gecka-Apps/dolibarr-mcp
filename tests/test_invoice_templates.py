"""Tests for get_invoice_templates and get_invoice_template_by_id."""

from unittest.mock import AsyncMock

import pytest

from dolibarr_mcp.config import Config
from dolibarr_mcp.dolibarr_client import DolibarrClient, DolibarrAPIError


def _client():
    return DolibarrClient(Config(
        dolibarr_url="https://test.dolibarr.com/api/index.php",
        api_key="test_key",
    ))


@pytest.mark.asyncio
async def test_get_invoice_templates_maps_filters():
    client = _client()
    client.request = AsyncMock(return_value=[])

    await client.get_invoice_templates(limit=5, customer_id=8, status="active", properties="id,title")

    assert client.request.call_args.args == ("GET", "invoices/templates")
    assert client.request.call_args.kwargs["params"] == {
        "limit": 5,
        "thirdparty_ids": "8",
        "status": "active",
        "properties": "id,title",
    }


@pytest.mark.asyncio
async def test_get_invoice_templates_without_filters():
    client = _client()
    client.request = AsyncMock(return_value=[])

    await client.get_invoice_templates()

    assert client.request.call_args.kwargs["params"] == {"limit": 100}


@pytest.mark.asyncio
async def test_get_invoice_template_by_id_returns_the_template():
    client = _client()
    client.request = AsyncMock(return_value={"id": "6", "title": "Maintenance"})

    template = await client.get_invoice_template_by_id(6)

    assert client.request.call_args.args == ("GET", "invoices/templates/6")
    assert template["title"] == "Maintenance"


@pytest.mark.asyncio
async def test_unknown_template_is_reported_as_not_found():
    # Dolibarr answers 200 with every property null instead of a 404.
    client = _client()
    client.request = AsyncMock(return_value={"id": None, "title": None, "specimen": 0})

    with pytest.raises(DolibarrAPIError) as error:
        await client.get_invoice_template_by_id(999999)

    assert error.value.status_code == 404
