"""Accounting tools: ledger entries, trial balance, chart of accounts, journals (direct SQL layer)."""

from __future__ import annotations

from mcp.types import Tool

from .base import ToolContext
from ..accounting import (
    get_accounting_journals as _journals,
    get_chart_of_accounts as _chart_of_accounts,
    get_ledger_entries as _ledger_entries,
    get_trial_balance as _trial_balance,
)

_DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}

TOOLS: list[Tool] = [
    Tool(
        name="get_ledger_entries",
        description=(
            "List general ledger entries (accounting bookkeeping), filtered by period, account, "
            "subledger account, journal, transaction number or text. Returns one page of entries "
            "plus the entry count, total debit, total credit and balance of the whole selection. "
            "Give a period or an account: an unfiltered call covers the entire ledger. "
            "Requires database connection and ACCOUNTING_TOOLS_ENABLED."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "date_from": {**_DATE, "description": "First document date included (YYYY-MM-DD)"},
                "date_to": {**_DATE, "description": "Last document date included (YYYY-MM-DD)"},
                "account": {
                    "type": "string",
                    "description": "Account number or prefix: '411' covers every account starting with 411",
                },
                "subledger_account": {
                    "type": "string",
                    "description": "Subledger (customer or supplier) account number or prefix",
                },
                "journal": {"type": "string", "description": "Journal code (e.g. VT, AC, BQ, OD)"},
                "piece_num": {"type": "integer", "description": "Accounting transaction number"},
                "search": {
                    "type": "string",
                    "description": "Text to find in the operation label or the document reference",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of entries to return (default: 50, max: 500)",
                    "default": 50,
                },
                "page": {
                    "type": "integer",
                    "description": "Page number for pagination (default: 1)",
                    "default": 1,
                },
            },
            "additionalProperties": False,
        },
    ),
    Tool(
        name="get_trial_balance",
        description=(
            "Get the trial balance: total debit, total credit and balance (debit minus credit) "
            "per account over a period, optionally broken down by subledger account. "
            "Requires database connection and ACCOUNTING_TOOLS_ENABLED."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "date_from": {**_DATE, "description": "First document date included (YYYY-MM-DD)"},
                "date_to": {**_DATE, "description": "Last document date included (YYYY-MM-DD)"},
                "account": {
                    "type": "string",
                    "description": "Account number or prefix: '6' covers every account starting with 6",
                },
                "by_subledger": {
                    "type": "boolean",
                    "description": "One row per subledger (customer or supplier) account (default: false)",
                    "default": False,
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of accounts to return (default: 200, max: 1000)",
                    "default": 200,
                },
            },
            "additionalProperties": False,
        },
    ),
    Tool(
        name="get_chart_of_accounts",
        description=(
            "List the accounts of the chart of accounts in use (number, label, parent account, type), "
            "filtered by account number prefix or label. Use it to find the account number to pass to "
            "get_ledger_entries or get_trial_balance. "
            "Requires database connection and ACCOUNTING_TOOLS_ENABLED."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {
                    "type": "string",
                    "description": "Account number or prefix: '41' covers every account starting with 41",
                },
                "search": {"type": "string", "description": "Text to find in the account label"},
                "active_only": {
                    "type": "boolean",
                    "description": "Leave out closed accounts (default: true)",
                    "default": True,
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of accounts to return (default: 200, max: 1000)",
                    "default": 200,
                },
                "page": {
                    "type": "integer",
                    "description": "Page number for pagination (default: 1)",
                    "default": 1,
                },
            },
            "additionalProperties": False,
        },
    ),
    Tool(
        name="get_accounting_journals",
        description=(
            "List the accounting journals (code, label, nature: sales, purchases, bank, "
            "miscellaneous, expense_reports, inventory, retained_earnings). The code is what "
            "get_ledger_entries takes as journal. "
            "Requires database connection and ACCOUNTING_TOOLS_ENABLED."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "active_only": {
                    "type": "boolean",
                    "description": "Leave out disabled journals (default: true)",
                    "default": True,
                },
            },
            "additionalProperties": False,
        },
    ),
]


async def get_ledger_entries(ctx: ToolContext):
    a = ctx.arguments
    return await _ledger_entries(
        ctx.config,
        date_from=a.get("date_from"),
        date_to=a.get("date_to"),
        account=a.get("account"),
        subledger_account=a.get("subledger_account"),
        journal=a.get("journal"),
        piece_num=a.get("piece_num"),
        search=a.get("search"),
        limit=a.get("limit", 50),
        page=a.get("page", 1),
    )


async def get_trial_balance(ctx: ToolContext):
    a = ctx.arguments
    return await _trial_balance(
        ctx.config,
        date_from=a.get("date_from"),
        date_to=a.get("date_to"),
        account=a.get("account"),
        by_subledger=a.get("by_subledger", False),
        limit=a.get("limit", 200),
    )


async def get_chart_of_accounts(ctx: ToolContext):
    a = ctx.arguments
    return await _chart_of_accounts(
        ctx.config,
        account=a.get("account"),
        search=a.get("search"),
        active_only=a.get("active_only", True),
        limit=a.get("limit", 200),
        page=a.get("page", 1),
    )


async def get_accounting_journals(ctx: ToolContext):
    return await _journals(ctx.config, active_only=ctx.arguments.get("active_only", True))


HANDLERS = {
    "get_ledger_entries": get_ledger_entries,
    "get_trial_balance": get_trial_balance,
    "get_chart_of_accounts": get_chart_of_accounts,
    "get_accounting_journals": get_accounting_journals,
}
