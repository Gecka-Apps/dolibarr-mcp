"""Agenda event tools."""

from __future__ import annotations

from mcp.types import Tool

from ..dolibarr_client import EVENT_OBJECT_FILTERS
from .base import LIST_PARAMS, ToolContext, extract_list_kwargs

TOOLS = [
    Tool(
        name="get_events",
        description=(
            "List agenda events, most recent first. Pass object_type and object_id to get the "
            "history of one record (e.g. an invoice: validation, emails sent, payments), as shown "
            "in its Events tab in Dolibarr. Automatic events exist only for the actions the Agenda "
            "module is set up to log. Emails sent from Dolibarr are events too: email_to and "
            "email_subject are returned, and fields can add email_from, email_tocc, email_tobcc and "
            "note_private (the body). Dates are Unix timestamps."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "object_type": {
                    "type": "string",
                    "enum": sorted(EVENT_OBJECT_FILTERS),
                    "description": "Kind of record the events are attached to; thirdparty covers customers and suppliers. Requires object_id.",
                },
                "object_id": {
                    "type": "integer",
                    "description": "Numeric Dolibarr ID of that record. Requires object_type.",
                },
                "code": {
                    "type": "string",
                    "description": (
                        "Exact event code to keep, e.g. AC_BILL_SENTBYMAIL or AC_PROPAL_SENTBYMAIL "
                        "for emails sent, AC_BILL_VALIDATE, AC_BILL_PAYED."
                    ),
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of events to return (default: 20)",
                    "default": 20,
                },
                "page": {
                    "type": "integer",
                    "description": "Page number for pagination (default: 1)",
                    "default": 1,
                },
                **LIST_PARAMS,
            },
            "additionalProperties": False,
        },
    ),
]


async def get_events(ctx: ToolContext):
    lk = extract_list_kwargs(ctx.arguments, ctx.config)
    return await ctx.client.get_events(
        **lk,
        object_type=ctx.arguments.get("object_type"),
        object_id=ctx.arguments.get("object_id"),
        code=ctx.arguments.get("code"),
        properties=ctx.properties,
    )


HANDLERS = {
    "get_events": get_events,
}
