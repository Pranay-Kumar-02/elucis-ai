"""Client addresses behind the Docker Compose nginx (marker ``db``).

The per-address sign-in limit only works if every client keeps its own address. compose.yaml
runs uvicorn with ``--proxy-headers --forwarded-allow-ips <nginx>``; these tests wrap the app in
uvicorn's own ProxyHeadersMiddleware with the trusted address read from compose.yaml, so they
check the configuration that ships. That nginx overwrites the header is checked against the
real containers by scripts/docker/check_client_addresses.py in CI.
"""

from __future__ import annotations

import ipaddress
import secrets
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from elucis.core.config import Settings
from elucis.main import create_app
from elucis.modules.identity.service import MAX_FAILURES_PER_IP

pytestmark = pytest.mark.db

COMPOSE = yaml.safe_load((Path(__file__).parents[2] / "compose.yaml").read_text())
NGINX = COMPOSE["services"]["web"]["networks"]["edge"]["ipv4_address"]
_command: list[str] = COMPOSE["services"]["api"]["command"]
TRUSTED = _command[_command.index("--forwarded-allow-ips") + 1]


def _address() -> str:
    """A fresh address in the IPv6 documentation range, so no other test shares its limit."""
    return str(ipaddress.IPv6Address((0x20010DB8 << 96) | secrets.randbits(96)))


@pytest.fixture
def connect(api_settings: Settings) -> Iterator[Any]:
    """Opens a connection to the app as uvicorn runs it in compose, from a given peer address."""
    app = ProxyHeadersMiddleware(create_app(api_settings), trusted_hosts=TRUSTED)  # type: ignore[arg-type]
    opened: list[TestClient] = []

    def open_from(peer: str) -> TestClient:
        client = TestClient(app, raise_server_exceptions=False, client=(peer, 50000))  # type: ignore[arg-type]
        client.__enter__()
        opened.append(client)
        return client

    yield open_from
    for client in opened:
        client.__exit__(None, None, None)


def _fail_login(client: TestClient, forwarded_for: str | None = None) -> int:
    headers = {"X-Forwarded-For": forwarded_for} if forwarded_for else {}
    response = client.post(
        "/api/v1/auth/login",
        json={"email": f"{uuid.uuid4().hex[:12]}@example.test", "password": "x" * 12},
        headers=headers,
    )
    return response.status_code


def _attempts_from(owner_engine: Engine, ip: str) -> int:
    with owner_engine.connect() as conn:
        return int(
            conn.execute(
                text("SELECT count(*) FROM login_attempts WHERE ip = CAST(:ip AS inet)"),
                {"ip": ip},
            ).scalar_one()
        )


def test_only_nginx_is_trusted() -> None:
    assert TRUSTED == NGINX
    assert "*" not in TRUSTED and "," not in TRUSTED and "/" not in TRUSTED


def test_a_client_cannot_spoof_its_address(connect: Any, owner_engine: Engine) -> None:
    """A direct client's X-Forwarded-For is ignored: every attempt counts against its own
    address, so a new forged address on each try does not escape the limit."""
    peer = _address()
    client = connect(peer)
    forged = [_address() for _ in range(MAX_FAILURES_PER_IP + 1)]
    statuses = [_fail_login(client, forwarded_for=f) for f in forged]
    assert statuses[:MAX_FAILURES_PER_IP] == [401] * MAX_FAILURES_PER_IP
    assert statuses[-1] == 429
    assert _attempts_from(owner_engine, peer) == MAX_FAILURES_PER_IP
    assert all(_attempts_from(owner_engine, f) == 0 for f in forged)


def test_two_clients_behind_nginx_get_separate_limits(connect: Any, owner_engine: Engine) -> None:
    """Through nginx, each client is limited by its own address, not nginx's."""
    nginx = connect(NGINX)
    first, second = _address(), _address()
    for _ in range(MAX_FAILURES_PER_IP):
        assert _fail_login(nginx, forwarded_for=first) == 401
    assert _fail_login(nginx, forwarded_for=first) == 429
    assert _fail_login(nginx, forwarded_for=second) == 401
    assert _attempts_from(owner_engine, first) == MAX_FAILURES_PER_IP
    assert _attempts_from(owner_engine, second) == 1
    assert _attempts_from(owner_engine, NGINX) == 0
