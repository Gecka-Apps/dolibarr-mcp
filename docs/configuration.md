# Configuration

The Dolibarr MCP server reads configuration from environment variables. Use a
`.env` file during development or configure the variables directly in the MCP
host application that will launch the server.

| Variable | Description |
| --- | --- |
| `DOLIBARR_URL` / `DOLIBARR_SHOP_URL` | Base API URL, e.g. `https://your-dolibarr.example.com/api/index.php` (legacy configs that still export `DOLIBARR_BASE_URL` are also honoured). |
| `DOLIBARR_API_KEY` | Personal Dolibarr API token assigned to your user. |
| `LOG_LEVEL` | Optional logging level (`INFO`, `DEBUG`, `WARNING`, …). |
| `ALLOW_REF_AUTOGEN` | When `true`, the wrapper auto-generates missing `ref` values for create operations. |
| `REF_AUTOGEN_PREFIX` | Prefix used for generated references (default `AUTO`). |
| `DEBUG_MODE` | When `true`, request/response bodies are logged without secrets. |
| `MAX_RETRIES` | Retries for transient HTTP errors (default `2`). |
| `RETRY_BACKOFF_SECONDS` | Base backoff for retries (default `0.5`). |

## Analytics database

The three analytics tools read the Dolibarr database directly, bypassing the REST API and therefore its permission model. Leave these unset to run without them; the tools then advertise themselves as unavailable.

| Variable | Description |
| --- | --- |
| `DB_HOST` | MySQL/MariaDB host. Setting it, along with `DB_NAME` and `DB_USER`, is what enables the analytics tools. |
| `DB_PORT` | Database port (default `3306`). |
| `DB_NAME` | Dolibarr database name. |
| `DB_USER` / `DB_PASSWORD` | Credentials. A read-only account is enough, every analytics query is a `SELECT`. |
| `DB_PREFIX` | Table prefix (default `llx_`). |
| `DB_SSL_MODE` | `disabled` (default), `required`, `verify_ca` or `verify_identity`, named after the `mysql` client's `--ssl-mode`. |
| `DB_SSL_CA` | CA certificate bundle, required by `verify_ca` and `verify_identity`. |

`required` encrypts the connection without judging the certificate, which stops passive capture but not an active attacker. The `verify_*` modes are the ones to use whenever the traffic leaves the host: analytics results carry sales figures and customer names. The resolved mode is printed at startup next to the database connection check.

With any mode other than `disabled`, the connection is refused when the server does not offer TLS: it never falls back to clear text, and no credentials are sent.

`DB_SSL_CA` is read by the server process, so under Docker Compose the path is one inside the container. The image ships the system bundle at `/etc/ssl/certs/ca-certificates.crt`; a private CA has to be mounted, for instance with a `docker-compose.override.yml`:

```yaml
services:
  dolibarr-mcp:
    volumes:
      - ./db-ca.pem:/run/secrets/db-ca.pem:ro
```

and `DB_SSL_CA=/run/secrets/db-ca.pem`.

## Accounting tools

`get_ledger_entries`, `get_trial_balance`, `get_chart_of_accounts` and `get_accounting_journals` read the accounting tables from the database, because the Dolibarr REST API only offers a bulk file export of the ledger. They use the analytics database connection and three conditions must hold: the connection is configured, `ACCOUNTING_TOOLS_ENABLED` is `true`, and the API user has the Dolibarr right to read ledger operations (`accounting.mouvements.lire`).

| Variable | Description |
| --- | --- |
| `ACCOUNTING_TOOLS_ENABLED` | `true` to expose the accounting tools (default `false`). Configuring the database alone does not open the accounting data. |
| `DB_ENTITY` | Dolibarr entity (company) the ledger queries are restricted to (default `1`). |

The queries are read-only. The database account only needs `SELECT` on the `accounting_bookkeeping`, `accounting_account`, `accounting_system`, `accounting_journal` and `const` tables for them.

## Example `.env`

```env
DOLIBARR_URL=https://your-dolibarr.example.com/api/index.php
DOLIBARR_API_KEY=your_api_key
LOG_LEVEL=INFO
ALLOW_REF_AUTOGEN=true
REF_AUTOGEN_PREFIX=AUTO
DEBUG_MODE=false
```

The [`Config` class](../src/dolibarr_mcp/config.py) is built with
`pydantic-settings`. It validates the values on load, applies alias support for
legacy variable names and raises a descriptive error if placeholder credentials
are detected.

## Required Dolibarr permission (capability gating)

The server is capability-aware: at startup it reads the rights of the user behind
`DOLIBARR_API_KEY` (via `GET /users/info?includepermissions=1`) and only allows
each tool if that user actually holds the matching Dolibarr permission. Tools the
user cannot use stay listed but are flagged as unavailable, and calling them
returns an explicit "permission denied" message instead of an opaque error.

Reading those rights itself requires one permission, so it is **mandatory** for
every MCP user:

> **User / Users / "Create/modify its own user info"** (`user.self.creer`)

Without it, `/users/info` returns `403`, the server cannot determine the user's
capabilities, and it refuses to start. This permission is harmless on its own
(it only lets the user edit its own profile) and does not grant access to any
business data. Administrators bypass the check entirely and get every tool.

## Testing credentials

Use the standalone helper to verify that the credentials are accepted by
Dolibarr before wiring the server into your MCP host:

```bash
python -m dolibarr_mcp.test_connection --url https://your-dolibarr.example.com/api/index.php --api-key YOUR_KEY
```
