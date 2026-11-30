"""Read-only access to the accounting data using direct database access.

The Dolibarr REST API only offers a bulk file export of the ledger, with no
filter by account or journal, and nothing for the chart of accounts or the
journals, so these queries read the accounting tables directly. They share
the analytics database connection and additionally need
``ACCOUNTING_TOOLS_ENABLED``.
"""

from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from .analytics import AnalyticsUnavailableError, _fetch_all
from .config import Config
from .dolibarr_client import DolibarrValidationError

# Tools backed by the queries below.
ACCOUNTING_TOOLS = frozenset({
    "get_ledger_entries",
    "get_trial_balance",
    "get_chart_of_accounts",
    "get_accounting_journals",
})

MAX_LEDGER_LIMIT = 500
MAX_BALANCE_LIMIT = 1000
MAX_CHART_LIMIT = 1000

# llx_accounting_journal.nature
JOURNAL_NATURES = {
    1: "miscellaneous",
    2: "sales",
    3: "purchases",
    4: "bank",
    5: "expense_reports",
    8: "inventory",
    9: "retained_earnings",
}


def _require_enabled(config: Config) -> None:
    if not config.accounting_tools_enabled:
        raise AnalyticsUnavailableError(
            "Accounting tools are disabled. Set ACCOUNTING_TOOLS_ENABLED=true to enable them."
        )


def _iso_date(value: Optional[str], name: str) -> Optional[str]:
    """Validate a YYYY-MM-DD date, None when not given."""
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise DolibarrValidationError(f"{name} must be a date in YYYY-MM-DD format, got '{value}'", status_code=400)


def _prefix_pattern(value: str) -> str:
    """LIKE pattern matching values starting with *value*, wildcards escaped."""
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return escaped + "%"


def _ledger_filters(
    config: Config,
    *,
    date_from: Optional[str],
    date_to: Optional[str],
    account: Optional[str],
    subledger_account: Optional[str] = None,
    journal: Optional[str] = None,
    piece_num: Optional[int] = None,
    search: Optional[str] = None,
) -> Tuple[str, tuple]:
    """Build the WHERE clause shared by the ledger queries."""
    # Dolibarr never mixes entities in accounting.
    clauses: List[str] = ["t.entity = %s"]
    args: List[Any] = [config.db_entity]

    date_from = _iso_date(date_from, "date_from")
    date_to = _iso_date(date_to, "date_to")
    if date_from:
        clauses.append("t.doc_date >= %s")
        args.append(date_from)
    if date_to:
        clauses.append("t.doc_date <= %s")
        args.append(date_to)
    if account:
        clauses.append("t.numero_compte LIKE %s")
        args.append(_prefix_pattern(account))
    if subledger_account:
        clauses.append("t.subledger_account LIKE %s")
        args.append(_prefix_pattern(subledger_account))
    if journal:
        clauses.append("t.code_journal = %s")
        args.append(journal)
    if piece_num is not None:
        clauses.append("t.piece_num = %s")
        args.append(piece_num)
    if search:
        pattern = "%" + _prefix_pattern(search)
        clauses.append("(t.label_operation LIKE %s OR t.doc_ref LIKE %s)")
        args.extend([pattern, pattern])

    return " AND ".join(clauses), tuple(args)


async def get_ledger_entries(
    config: Config,
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    account: Optional[str] = None,
    subledger_account: Optional[str] = None,
    journal: Optional[str] = None,
    piece_num: Optional[int] = None,
    search: Optional[str] = None,
    limit: int = 50,
    page: int = 1,
) -> Dict[str, Any]:
    """List general ledger entries with the totals of the whole selection.

    Args:
        date_from, date_to: Inclusive bounds on the document date (YYYY-MM-DD).
        account: Account number or prefix ('411' covers every 411* account).
        subledger_account: Subledger (third-party) account number or prefix.
        journal: Journal code.
        piece_num: Accounting transaction number.
        search: Text looked up in the operation label and document reference.
        limit, page: Pagination, page is 1-based.
    """
    _require_enabled(config)
    pfx = config.db_prefix
    limit = max(1, min(limit, MAX_LEDGER_LIMIT))
    page = max(1, page)

    where, args = _ledger_filters(
        config,
        date_from=date_from,
        date_to=date_to,
        account=account,
        subledger_account=subledger_account,
        journal=journal,
        piece_num=piece_num,
        search=search,
    )

    totals = await _fetch_all(
        config,
        f"""
        SELECT
            COUNT(*) AS total_count,
            ROUND(COALESCE(SUM(t.debit), 0), 2) AS total_debit,
            ROUND(COALESCE(SUM(t.credit), 0), 2) AS total_credit
        FROM {pfx}accounting_bookkeeping t
        WHERE {where}
        """,
        args,
    )

    rows = await _fetch_all(
        config,
        f"""
        SELECT
            t.rowid AS id,
            t.piece_num,
            CAST(t.doc_date AS CHAR) AS doc_date,
            t.code_journal AS journal,
            t.numero_compte AS account,
            t.label_compte AS account_label,
            t.subledger_account,
            t.subledger_label,
            t.doc_ref,
            t.label_operation AS label,
            ROUND(t.debit, 2) AS debit,
            ROUND(t.credit, 2) AS credit,
            t.lettering_code
        FROM {pfx}accounting_bookkeeping t
        WHERE {where}
        ORDER BY t.doc_date, t.piece_num, t.rowid
        LIMIT %s OFFSET %s
        """,
        args + (limit, (page - 1) * limit),
    )

    total = totals[0]
    return {
        "total_count": total["total_count"],
        "total_debit": total["total_debit"],
        "total_credit": total["total_credit"],
        "balance": round(total["total_debit"] - total["total_credit"], 2),
        "page": page,
        "count": len(rows),
        "items": rows,
    }


async def get_trial_balance(
    config: Config,
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    account: Optional[str] = None,
    by_subledger: bool = False,
    limit: int = 200,
) -> Dict[str, Any]:
    """Debit, credit and balance per account over a period.

    Args:
        date_from, date_to: Inclusive bounds on the document date (YYYY-MM-DD).
        account: Account number or prefix ('6' covers every expense account).
        by_subledger: Break the accounts down by subledger (third-party) account.
        limit: Maximum number of accounts returned.
    """
    _require_enabled(config)
    pfx = config.db_prefix
    limit = max(1, min(limit, MAX_BALANCE_LIMIT))

    where, args = _ledger_filters(config, date_from=date_from, date_to=date_to, account=account)

    if by_subledger:
        where += " AND t.subledger_account IS NOT NULL AND t.subledger_account <> ''"
        columns = "t.numero_compte AS account, t.subledger_account, MAX(t.subledger_label) AS label"
        group = "t.numero_compte, t.subledger_account"
    else:
        columns = "t.numero_compte AS account, MAX(t.label_compte) AS label"
        group = "t.numero_compte"

    # One row more than asked tells whether the list was cut.
    rows = await _fetch_all(
        config,
        f"""
        SELECT
            {columns},
            ROUND(SUM(t.debit), 2) AS debit,
            ROUND(SUM(t.credit), 2) AS credit,
            ROUND(SUM(t.debit) - SUM(t.credit), 2) AS balance
        FROM {pfx}accounting_bookkeeping t
        WHERE {where}
        GROUP BY {group}
        ORDER BY {group}
        LIMIT %s
        """,
        args + (limit + 1,),
    )
    truncated = len(rows) > limit
    rows = rows[:limit]

    totals = await _fetch_all(
        config,
        f"""
        SELECT
            ROUND(COALESCE(SUM(t.debit), 0), 2) AS total_debit,
            ROUND(COALESCE(SUM(t.credit), 0), 2) AS total_credit
        FROM {pfx}accounting_bookkeeping t
        WHERE {where}
        """,
        args,
    )

    return {
        "total_debit": totals[0]["total_debit"],
        "total_credit": totals[0]["total_credit"],
        "by_subledger": by_subledger,
        "truncated": truncated,
        "count": len(rows),
        "items": rows,
    }


async def get_chart_of_accounts(
    config: Config,
    *,
    account: Optional[str] = None,
    search: Optional[str] = None,
    active_only: bool = True,
    limit: int = 200,
    page: int = 1,
) -> Dict[str, Any]:
    """List the accounts of the chart of accounts in use.

    Args:
        account: Account number or prefix ('41' covers every 41* account).
        search: Text looked up in the account label.
        active_only: Leave out the accounts closed in Dolibarr.
        limit, page: Pagination, page is 1-based.
    """
    _require_enabled(config)
    pfx = config.db_prefix
    limit = max(1, min(limit, MAX_CHART_LIMIT))
    page = max(1, page)

    # The chart in use is the accounting_system row the CHARTOFACCOUNTS constant
    # points at; a value set for the entity wins over the one shared by all (0).
    clauses = [
        "aa.entity = %s",
        f"""asy.rowid = (
            SELECT c.value FROM {pfx}const c
            WHERE c.name = 'CHARTOFACCOUNTS' AND c.entity IN (0, %s)
            ORDER BY c.entity DESC LIMIT 1
        )""",
    ]
    args: List[Any] = [config.db_entity, config.db_entity]
    if account:
        clauses.append("aa.account_number LIKE %s")
        args.append(_prefix_pattern(account))
    if search:
        clauses.append("aa.label LIKE %s")
        args.append("%" + _prefix_pattern(search))
    if active_only:
        clauses.append("aa.active = 1")
    where = " AND ".join(clauses)
    source = f"""
        FROM {pfx}accounting_account aa
        JOIN {pfx}accounting_system asy ON asy.pcg_version = aa.fk_pcg_version
        LEFT JOIN {pfx}accounting_account parent
            ON parent.rowid = aa.account_parent AND parent.entity = aa.entity
        WHERE {where}
    """

    total = await _fetch_all(config, f"SELECT COUNT(*) AS total_count {source}", tuple(args))
    rows = await _fetch_all(
        config,
        f"""
        SELECT
            aa.account_number AS account,
            aa.label,
            aa.labelshort AS short_label,
            parent.account_number AS parent_account,
            aa.pcg_type AS type,
            aa.active,
            aa.reconcilable
        {source}
        ORDER BY aa.account_number
        LIMIT %s OFFSET %s
        """,
        tuple(args) + (limit, (page - 1) * limit),
    )
    for row in rows:
        row["active"] = bool(row["active"])
        row["reconcilable"] = bool(row["reconcilable"])

    return {
        "total_count": total[0]["total_count"],
        "page": page,
        "count": len(rows),
        "items": rows,
    }


async def get_accounting_journals(config: Config, *, active_only: bool = True) -> Dict[str, Any]:
    """List the accounting journals with their code, label and nature."""
    _require_enabled(config)
    pfx = config.db_prefix

    where = "j.entity = %s"
    if active_only:
        where += " AND j.active = 1"
    rows = await _fetch_all(
        config,
        f"""
        SELECT j.code, j.label, j.nature, j.active
        FROM {pfx}accounting_journal j
        WHERE {where}
        ORDER BY j.code
        """,
        (config.db_entity,),
    )
    for row in rows:
        row["nature"] = JOURNAL_NATURES.get(row["nature"], str(row["nature"]))
        row["active"] = bool(row["active"])

    return {"count": len(rows), "items": rows}
