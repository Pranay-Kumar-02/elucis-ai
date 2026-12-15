"""Client addresses and API isolation in the Docker Compose stack (run by CI after smoke.py).

1. A client cannot spoof its address: 21 failed sign-ins through nginx, each with a different
   forged X-Forwarded-For and X-Real-IP, must hit the per-address limit (HTTP 429). If nginx
   passed the forged values on, each try would count against a different address.
2. Two clients get separate limits: a client with another address (inside the web container,
   so nginx sees 127.0.0.1) still gets the normal 401, not 429.
3. The API is reachable only through nginx: not from the worker (same backend network) and not
   from the host by its edge address.

Warning: this locks out the caller's address from signing in for 15 minutes. It is meant for
CI's throwaway stack. Standard library only; run from the repository root.
    python scripts/docker/check_client_addresses.py [http://127.0.0.1:8080]
"""

from __future__ import annotations

import json
import secrets
import socket
import subprocess
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080").rstrip("/")
API_EDGE = ("10.231.98.3", 8000)  # compose.yaml
LIMIT = 20  # MAX_FAILURES_PER_IP in backend/src/elucis/modules/identity/service.py


def check(ok: bool, what: str) -> None:
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        sys.exit(1)


def failed_login(forged: str) -> int:
    body = {"email": f"probe-{secrets.token_hex(6)}@example.test", "password": "x" * 12}
    request = urllib.request.Request(
        BASE + "/api/v1/auth/login", data=json.dumps(body).encode(), method="POST"
    )
    request.add_header("Content-Type", "application/json")
    request.add_header("X-Forwarded-For", forged)
    request.add_header("X-Real-IP", forged)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def compose(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *args], capture_output=True, text=True, timeout=60, check=False
    )


# 1. Forged addresses are replaced by nginx.
statuses = [failed_login(f"198.51.100.{i + 1}") for i in range(LIMIT + 1)]
check(statuses[:LIMIT] == [401] * LIMIT, f"{LIMIT} failed sign-ins answered 401")
check(statuses[-1] == 429, "forged X-Forwarded-For ignored: the next try is limited (429)")

# 2. Another client (nginx sees 127.0.0.1) is not affected. busybox wget reports the status
# on stderr when it is an error.
login = json.dumps({"email": f"other-{secrets.token_hex(6)}@example.test", "password": "x" * 12})
other = compose(
    "exec", "-T", "web", "wget", "-O", "-", "--header", "Content-Type: application/json",
    "--post-data", login, "http://127.0.0.1/api/v1/auth/login",
)
output = other.stdout + other.stderr
check(" 401" in output and " 429" not in output, f"another client still gets 401: {output.strip()}")

# 3. Nothing but nginx reaches the API.
probe = (
    "import socket,sys\n"
    "for host in ('api', '10.231.98.3'):\n"
    "    try:\n"
    "        socket.create_connection((host, 8000), timeout=3).close()\n"
    "        print('reached', host); sys.exit(1)\n"
    "    except OSError:\n"
    "        pass\n"
)
from_worker = compose("exec", "-T", "worker", "python", "-c", probe)
check(from_worker.returncode == 0, f"the worker cannot reach the API {from_worker.stdout.strip()}")
try:
    socket.create_connection(API_EDGE, timeout=3).close()
    reached = True
except OSError:
    reached = False
check(not reached, "the host cannot reach the API by its edge address")
print("Client address checks passed.")
