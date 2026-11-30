"""General ledger tools: query building, the enable switch and availability."""

from unittest.mock import AsyncMock

import pytest

import dolibarr_mcp.accounting as accounting
import dolibarr_mcp.dolibarr_mcp_server as server
from dolibarr_mcp.accounting import ACCOUNTING_TOOLS, get_ledger_entries, get_trial_balance
from dolibarr_mcp.analytics import AnalyticsUnavailableError
from dolibarr_mcp.capabilities import Capabilities
from dolibarr_mcp.config import Config
from dolibarr_mcp.dolibarr_client import DolibarrValidationError


def _config(**overrides) -> Config:
    base = dict(
        dolibarr_url="https://test.dolibarr.com/api/index.php",
        dolibarr_api_key="test_key_123",
        db_host="db.example.com",
        db_name="dolibarr",
        db_user="mcp",
        accounting_tools_enabled=True,
    )
    base.update(overrides)
    return Config(**base)


@pytest.fixture
def fetch(monkeypatch):
    """Replace the database round trip, recording every (query, args)."""
    mock = AsyncMock(side_effect=lambda config, query, args=(): (
        [{"total_count": 0, "total_debit": 0.0, "total_credit": 0.0}] if "total_debit" in query else []
    ))
    monkeypatch.setattr(accounting, "_fetch_all", mock)
    return mock


def test_disabled_by_default():
    config = Config(dolibarr_url="https://test.dolibarr.com/api/index.php", dolibarr_api_key="k")
    assert config.accounting_tools_enabled is False


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", [get_ledger_entries, get_trial_balance])
async def test_refused_when_disabled(tool, fetch):
    with pytest.raises(AnalyticsUnavailableError, match="ACCOUNTING_TOOLS_ENABLED"):
        await tool(_config(accounting_tools_enabled=False))
    fetch.assert_not_called()


@pytest.mark.asyncio
async def test_ledger_entries_filters_are_bound_parameters(fetch):
    await get_ledger_entries(
        _config(db_entity=3),
        date_from="2026-01-01",
        date_to="2026-12-31",
        account="411",
        subledger_account="C00",
        journal="VT",
        piece_num=42,
        limit=20,
        page=3,
    )

    query, args = fetch.call_args_list[1].args[1:]
    assert args == (3, "2026-01-01", "2026-12-31", "411%", "C00%", "VT", 42, 20, 40)
    assert "411" not in query
    assert "LIMIT %s OFFSET %s" in query


@pytest.mark.asyncio
async def test_wildcards_in_user_input_are_escaped(fetch):
    await get_ledger_entries(_config(), account="4_1%", search="50%")

    args = fetch.call_args_list[0].args[2]
    assert args == (1, "4\\_1\\%%", "%50\\%%", "%50\\%%")


@pytest.mark.asyncio
async def test_invalid_date_is_rejected(fetch):
    with pytest.raises(DolibarrValidationError, match="date_from"):
        await get_ledger_entries(_config(), date_from="01/01/2026")
    fetch.assert_not_called()


@pytest.mark.asyncio
async def test_ledger_limit_is_capped(fetch):
    await get_ledger_entries(_config(), limit=100000)

    assert fetch.call_args_list[1].args[2][-2:] == (accounting.MAX_LEDGER_LIMIT, 0)


@pytest.mark.asyncio
async def test_ledger_reports_totals_of_the_whole_selection(monkeypatch):
    async def fake(config, query, args=()):
        if "total_debit" in query:
            return [{"total_count": 120, "total_debit": 1500.5, "total_credit": 500.25}]
        return [{"id": 1}, {"id": 2}]

    monkeypatch.setattr(accounting, "_fetch_all", fake)
    result = await get_ledger_entries(_config(), limit=2)

    assert result["total_count"] == 120
    assert result["balance"] == 1000.25
    assert result["count"] == 2


@pytest.mark.asyncio
async def test_trial_balance_flags_a_cut_list(monkeypatch):
    async def fake(config, query, args=()):
        if "GROUP BY" in query:
            return [{"account": str(n)} for n in range(args[-1])]
        return [{"total_debit": 10.0, "total_credit": 10.0}]

    monkeypatch.setattr(accounting, "_fetch_all", fake)
    result = await get_trial_balance(_config(), limit=5)

    assert result["truncated"] is True
    assert result["count"] == 5


@pytest.mark.asyncio
async def test_trial_balance_by_subledger_groups_on_it(fetch):
    await get_trial_balance(_config(), by_subledger=True)

    query = fetch.call_args_list[0].args[1]
    assert "GROUP BY t.numero_compte, t.subledger_account" in query
    assert "t.subledger_account <> ''" in query


async def _descriptions():
    return {t.name: t.description for t in await server.handle_list_tools()}


@pytest.fixture
def admin_caps(monkeypatch):
    monkeypatch.setattr(server, "CAPABILITIES", Capabilities(admin=True, rights={}))


@pytest.mark.asyncio
async def test_flagged_unavailable_when_disabled(admin_caps, monkeypatch):
    monkeypatch.setattr(server, "ANALYTICS_AVAILABLE", True)
    monkeypatch.setattr(server, "ACCOUNTING_ENABLED", False)
    descriptions = await _descriptions()
    for name in ACCOUNTING_TOOLS:
        assert "[UNAVAILABLE: accounting tools are disabled" in descriptions[name]


@pytest.mark.asyncio
async def test_flagged_unavailable_without_database(admin_caps, monkeypatch):
    monkeypatch.setattr(server, "ANALYTICS_AVAILABLE", False)
    monkeypatch.setattr(server, "ACCOUNTING_ENABLED", True)
    descriptions = await _descriptions()
    for name in ACCOUNTING_TOOLS:
        assert "require a database connection" in descriptions[name]


@pytest.mark.asyncio
async def test_available_when_enabled_with_database(admin_caps, monkeypatch):
    monkeypatch.setattr(server, "ANALYTICS_AVAILABLE", True)
    monkeypatch.setattr(server, "ACCOUNTING_ENABLED", True)
    descriptions = await _descriptions()
    for name in ACCOUNTING_TOOLS:
        assert "[UNAVAILABLE" not in descriptions[name]


@pytest.mark.asyncio
async def test_refused_to_a_user_without_the_ledger_right(monkeypatch):
    monkeypatch.setattr(server, "CAPABILITIES", Capabilities(admin=False, rights={"facture": {"lire": 1}}))
    monkeypatch.setattr(server, "ANALYTICS_AVAILABLE", True)
    monkeypatch.setattr(server, "ACCOUNTING_ENABLED", True)
    for name in ACCOUNTING_TOOLS:
        assert not server.CAPABILITIES.is_allowed(name)
