"""Smoke test for the Docker Compose stack, through the web container as a browser would.

Waits for the API, checks the web app, the database and the worker, then signs up a throwaway
account, signs in and creates a workspace (so writes, sessions, CSRF and row-level security
work end to end). The model check is reported but optional: CI has no Ollama.
Standard library only.   python scripts/docker/smoke.py [http://127.0.0.1:8080]
"""

from __future__ import annotations

import http.cookiejar
import json
import secrets
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080").rstrip("/")
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def call(method: str, path: str, body: object = None, csrf: str | None = None) -> tuple[int, object]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if csrf:
        request.add_header("X-CSRF-Token", csrf)
    try:
        with opener.open(request, timeout=10) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(), error.code
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, raw.decode(errors="replace")


def check(ok: bool, what: str) -> None:
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        sys.exit(1)


deadline = time.monotonic() + 180
while True:
    try:
        if call("GET", "/api/v1/health/live")[0] == 200:
            break
    except OSError:
        pass
    if time.monotonic() > deadline:
        check(False, "API answered through the web container within 180 s")
    time.sleep(3)
check(True, "API answers through the web container")

status, page = call("GET", "/")
check(status == 200 and '<div id="root">' in str(page), "web app served")
status, page = call("GET", "/insights")
check(status == 200 and '<div id="root">' in str(page), "client-side routes fall back to the app")

# The worker reports a heartbeat shortly after it starts.
deadline = time.monotonic() + 90
while True:
    status, health = call("GET", "/api/v1/health")
    checks = health.get("checks", {}) if isinstance(health, dict) else {}
    if checks.get("database", {}).get("status") == "ok" and checks.get("worker", {}).get("status") == "ok":
        break
    if time.monotonic() > deadline:
        check(False, f"database and worker ready: {json.dumps(checks)}")
    time.sleep(3)
check(True, "database (migrated, pgvector) and worker ready")
model = checks.get("model_runtime", {}).get("status")
print(f"info  model runtime (Ollama on the host): {model}")

email = f"smoke-{secrets.token_hex(6)}@example.test"
password = secrets.token_urlsafe(18)
status, _ = call("POST", "/api/v1/auth/register", {"email": email, "password": password})
check(status == 201, "account created")
status, login = call("POST", "/api/v1/auth/login", {"email": email, "password": password})
check(status == 200 and isinstance(login, dict) and "csrf_token" in login, "signed in")
csrf = login["csrf_token"]  # type: ignore[index]
status, _ = call("POST", "/api/v1/workspaces", {"name": "Smoke test"})
check(status == 400, "a write without the CSRF token is refused")
status, made = call("POST", "/api/v1/workspaces", {"name": "Smoke test"}, csrf)
check(status == 201 and isinstance(made, dict), "workspace created")
status, listed = call("GET", "/api/v1/workspaces")
items = listed.get("items", listed) if isinstance(listed, dict) else listed
check(status == 200 and [w["name"] for w in items] == ["Smoke test"], "workspace listed for its owner only")
print("Smoke test passed.")
