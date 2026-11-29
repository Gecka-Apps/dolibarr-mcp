"""TLS configuration for the analytics database connection."""

import asyncio
import ssl
import struct
from pathlib import Path

import aiomysql
import pytest
from pymysql.constants import CLIENT

from dolibarr_mcp.analytics import _build_ssl_context, _get_connection
from dolibarr_mcp.config import Config

# Self-signed certificate that exists only to give the verify_* modes something
# loadable; it is never presented to a server.
CA_BUNDLE = str(Path(__file__).parent / "fixtures_ca.pem")


def _config(**overrides) -> Config:
    """Config carrying the database settings analytics needs, plus overrides."""
    base = dict(
        dolibarr_url="https://test.dolibarr.com/api/index.php",
        dolibarr_api_key="test_key_123",
        db_host="db.example.com",
        db_name="dolibarr",
        db_user="mcp",
    )
    base.update(overrides)
    return Config(**base)


def test_disabled_is_the_default():
    assert _config().db_ssl_mode == "disabled"
    assert _build_ssl_context(_config()) is None


def test_required_encrypts_without_checking_the_certificate():
    context = _build_ssl_context(_config(db_ssl_mode="required"))
    assert context.check_hostname is False
    assert context.verify_mode == ssl.CERT_NONE


def test_verify_ca_checks_the_chain_but_not_the_hostname():
    context = _build_ssl_context(
        _config(db_ssl_mode="verify_ca", db_ssl_ca=CA_BUNDLE)
    )
    assert context.check_hostname is False
    assert context.verify_mode == ssl.CERT_REQUIRED


def test_verify_identity_also_matches_the_hostname():
    context = _build_ssl_context(
        _config(db_ssl_mode="verify_identity", db_ssl_ca=CA_BUNDLE)
    )
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED


def test_mode_is_normalised():
    assert _config(db_ssl_mode="  REQUIRED ").db_ssl_mode == "required"


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError, match="Invalid DB_SSL_MODE"):
        _config(db_ssl_mode="prefered")


@pytest.mark.parametrize("mode", ["verify_ca", "verify_identity"])
def test_verify_modes_demand_a_ca_bundle(mode):
    with pytest.raises(ValueError, match="requires DB_SSL_CA"):
        _config(db_ssl_mode=mode)


def test_ca_bundle_must_exist():
    with pytest.raises(ValueError, match="does not point to a file"):
        _config(db_ssl_mode="verify_ca", db_ssl_ca="/nonexistent/ca.pem")


def test_tls_settings_are_ignored_without_a_database():
    config = Config(
        dolibarr_url="https://test.dolibarr.com/api/index.php",
        dolibarr_api_key="test_key_123",
        db_ssl_mode="verify_ca",
    )
    assert config.db_available is False


def _greeting_without_tls() -> bytes:
    """Handshake v10 packet of a server that does not advertise CLIENT.SSL."""
    capabilities = CLIENT.PROTOCOL_41 | CLIENT.SECURE_CONNECTION | CLIENT.PLUGIN_AUTH
    payload = (
        b"\x0a"
        + b"10.11.0-MariaDB\0"
        + struct.pack("<I", 1)
        + b"12345678\0"
        + struct.pack("<H", capabilities & 0xFFFF)
        + struct.pack("<BHHB", 45, 2, capabilities >> 16, 21)
        + b"\0" * 10
        + b"123456789012\0"
        + b"mysql_native_password\0"
    )
    return struct.pack("<I", len(payload))[:3] + b"\0" + payload


async def _connect_to_server_without_tls(**overrides) -> tuple:
    """Attempt a connection to a TLS-less server, return what the client sent it and the error raised."""
    received = asyncio.get_running_loop().create_future()

    async def handle(reader, writer):
        writer.write(_greeting_without_tls())
        await writer.drain()
        received.set_result(await reader.read(4096))
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        with pytest.raises(aiomysql.OperationalError) as error:
            await _get_connection(
                _config(db_host="127.0.0.1", db_port=port, db_password="secret", **overrides)
            )
        return await asyncio.wait_for(received, timeout=5), error.value
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["required", "verify_ca", "verify_identity"])
async def test_no_fallback_to_clear_text_when_the_server_lacks_tls(mode):
    overrides = {"db_ssl_mode": mode}
    if mode != "required":
        overrides["db_ssl_ca"] = CA_BUNDLE
    sent, error = await _connect_to_server_without_tls(**overrides)
    assert sent == b""
    assert "does not offer it" in str(error)


@pytest.mark.asyncio
async def test_disabled_mode_authenticates_in_clear():
    sent, _ = await _connect_to_server_without_tls()
    assert b"mcp" in sent
