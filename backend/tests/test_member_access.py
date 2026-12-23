"""Members and access control (IMP-84): every route's role, deactivation, invitations and
the permission matrix, on the real schema (marker ``db`` for the API tests)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.main import create_app
from elucis.modules.identity import permissions
from tests.conftest import ApiClient
from tests.schema_seed import bind
from tests.test_workspaces_api import team  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
RANK = {"viewer": 1, "editor": 2, "owner": 3}


def _routes(settings: Settings) -> list[permissions.RouteRole]:
    return permissions.workspace_routes(create_app(settings))


def test_every_workspace_route_has_one_role_and_a_name_in_the_matrix(
    api_settings: Settings,
) -> None:
    routes = _routes(api_settings)
    assert len(routes) > 60
    unchecked = [f"{r.method} {r.path}" for r in routes if r.role == "?"]
    assert unchecked == []  # FR-AUTH-09: no workspace route without a role check
    pairs = {(r.area, r.role) for r in routes}
    assert pairs - permissions.LABELS.keys() == set()  # every area and role is named
    assert permissions.LABELS.keys() - pairs == set()  # and every name has a route
    assert {a for a, _ in pairs} <= set(permissions.AREA_ORDER)


def _fill(path: str) -> str:
    """A concrete path: random IDs and valid enum values, so the role check is what answers."""
    path = path.replace("/api/v1", "")
    path = path.replace("{kind}", "theme")
    return re.sub(r"\{[a-z_]+\}", lambda m: str(uuid.uuid4()), path)


@pytest.mark.db
def test_every_route_refuses_each_role_below_its_minimum_and_every_outsider(
    team: dict[str, Any],  # noqa: F811
    api_settings: Settings,
    owner_engine: Engine,
) -> None:
    ws = team["ws"]["id"]
    checked = 0
    for route in _routes(api_settings):
        path = _fill(route.path.replace("{ws}", ws))
        for role in ("viewer", "editor"):
            if RANK[role] >= RANK[route.role]:
                continue
            r = team[role].call(route.method, path)
            assert r.status_code == 403, (role, route.method, route.path, r.status_code)
            assert r.json()["error"]["code"] == "forbidden_role"
            checked += 1
        r = team["outsider"].call(route.method, path)
        assert r.status_code == 404, ("outsider", route.method, route.path, r.status_code)
        assert team["ws"]["name"] not in r.text
    assert checked > 30
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        refused = conn.execute(
            text(
                "SELECT count(*) FROM audit_logs"
                " WHERE workspace_id = :w AND action = 'authz.refused'"
            ),
            {"w": ws},
        ).scalar_one()
    assert refused == checked  # AC-AUTH-04: every refusal is logged


def _id(b: ApiClient) -> str:
    return str(b.call("GET", "/auth/me").json()["user"]["id"])


@pytest.mark.db
def test_a_deactivated_member_loses_access_at_once_and_gets_it_back(
    team: dict[str, Any],  # noqa: F811
    owner_engine: Engine,
) -> None:
    ws, owner, editor = team["ws"]["id"], team["owner"], team["editor"]
    editor_id = _id(editor)
    assert editor.call("GET", f"/workspaces/{ws}/insights").status_code == 200

    off = owner.call("POST", f"/workspaces/{ws}/members/{editor_id}/deactivate")
    assert off.status_code == 200 and off.json()["active"] is False
    assert off.json()["deactivated_at"]
    # The same session, the next request: no access, and the workspace is gone from /me.
    assert editor.call("GET", f"/workspaces/{ws}/insights").status_code == 404
    assert editor.call("POST", f"/workspaces/{ws}/analysis-runs", json={}).status_code == 404
    assert all(
        m["workspace_id"] != ws for m in editor.call("GET", "/auth/me").json()["memberships"]
    )
    assert editor.call("GET", "/workspaces").json()["items"] == []
    # The Owner still lists them, with their role, as deactivated.
    listed = {
        m["user_id"]: m for m in owner.call("GET", f"/workspaces/{ws}/members").json()["items"]
    }
    assert (listed[editor_id]["role"], listed[editor_id]["active"]) == ("editor", False)
    # Deactivating again changes nothing and is not audited twice.
    assert owner.call("POST", f"/workspaces/{ws}/members/{editor_id}/deactivate").status_code == 200

    on = owner.call("POST", f"/workspaces/{ws}/members/{editor_id}/reactivate")
    assert on.json()["active"] is True and on.json()["role"] == "editor"
    assert editor.call("GET", f"/workspaces/{ws}/insights").status_code == 200

    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        actions = [
            a
            for (a,) in conn.execute(
                text(
                    "SELECT action FROM audit_logs WHERE workspace_id = :w"
                    " AND action LIKE 'member.%activated' ORDER BY id"
                ),
                {"w": ws},
            )
        ]
    assert actions == ["member.deactivated", "member.reactivated"]


@pytest.mark.db
def test_the_last_active_owner_and_oneself_cannot_be_deactivated(
    team: dict[str, Any],  # noqa: F811
) -> None:
    ws, owner, viewer = team["ws"]["id"], team["owner"], team["viewer"]
    me, viewer_id = _id(owner), _id(viewer)
    assert owner.call("POST", f"/workspaces/{ws}/members/{me}/deactivate").status_code == 409
    # A second Owner who is deactivated does not count as another Owner.
    owner.call("PATCH", f"/workspaces/{ws}/members/{viewer_id}", json={"role": "owner"})
    owner.call("POST", f"/workspaces/{ws}/members/{viewer_id}/deactivate")
    demote = owner.call("PATCH", f"/workspaces/{ws}/members/{me}", json={"role": "editor"})
    assert demote.status_code == 409
    # Reactivated, they do: now the first Owner may step down.
    owner.call("POST", f"/workspaces/{ws}/members/{viewer_id}/reactivate")
    assert (
        owner.call("PATCH", f"/workspaces/{ws}/members/{me}", json={"role": "editor"}).status_code
        == 200
    )
    unknown = owner.call("POST", f"/workspaces/{ws}/members/{uuid.uuid4()}/deactivate")
    assert unknown.status_code == 403  # no longer an Owner


@pytest.mark.db
def test_an_invitation_link_adds_the_invited_account_once(
    team: dict[str, Any],  # noqa: F811
    browser: Browser,
    owner_engine: Engine,
) -> None:
    ws, owner = team["ws"]["id"], team["owner"]
    email = f"New.Person.{uuid.uuid4().hex[:6]}@Example.test"
    created = owner.call(
        "POST", f"/workspaces/{ws}/invitations", json={"email": email, "role": "editor"}
    )
    assert created.status_code == 201, created.text
    token = created.json()["token"]
    invitation = created.json()["invitation"]
    assert invitation["email"] == email.lower() and invitation["role"] == "editor"
    assert [i["id"] for i in owner.call("GET", f"/workspaces/{ws}/invitations").json()] == [
        invitation["id"]
    ]

    # Only a hash is stored, and the audit entry has no email.
    with owner_engine.begin() as conn:
        stored = conn.execute(
            text("SELECT token_hash FROM workspace_invitations WHERE id = :i"),
            {"i": invitation["id"]},
        ).scalar_one()
        bind(conn, uuid.UUID(ws))
        details = conn.execute(
            text(
                "SELECT details FROM audit_logs"
                " WHERE action = 'invitation.created' AND workspace_id = :w"
            ),
            {"w": ws},
        ).scalar_one()
    assert token.encode() not in bytes(stored) and len(bytes(stored)) == 32
    assert "@" not in str(details)

    # Someone else signed in with the link: shown, but cannot accept.
    other = browser()
    other.sign_up()
    seen = other.call("POST", "/invitations/preview", json={"token": token}).json()
    assert (seen["workspace_name"], seen["role"], seen["email_matches"]) == (
        team["ws"]["name"],
        "editor",
        False,
    )
    wrong = other.call("POST", "/invitations/accept", json={"token": token})
    assert wrong.status_code == 403 and wrong.json()["error"]["code"] == "invitation_email_mismatch"

    # The invited person registers with that email (any case) and accepts.
    invited = browser()
    invited.sign_up(email.upper())
    assert invited.call("POST", "/invitations/preview", json={"token": token}).json()[
        "email_matches"
    ]
    accepted = invited.call("POST", "/invitations/accept", json={"token": token})
    assert accepted.status_code == 200, accepted.text
    assert (accepted.json()["workspace_id"], accepted.json()["role"]) == (ws, "editor")
    assert invited.call("GET", f"/workspaces/{ws}").json()["role"] == "editor"
    # Single use: the link is spent, and the invitation is no longer open.
    again = invited.call("POST", "/invitations/accept", json={"token": token})
    assert again.status_code == 404
    assert owner.call("GET", f"/workspaces/{ws}/invitations").json() == []
    # Signed out, the link shows nothing.
    assert browser().call("POST", "/invitations/preview", json={"token": token}).status_code == 401


@pytest.mark.db
def test_invitations_can_be_revoked_replaced_and_expire(
    team: dict[str, Any],  # noqa: F811
    browser: Browser,
    owner_engine: Engine,
) -> None:
    ws, owner = team["ws"]["id"], team["owner"]
    email = f"later.{uuid.uuid4().hex[:6]}@example.test"
    first = owner.call("POST", f"/workspaces/{ws}/invitations", json={"email": email}).json()
    second = owner.call("POST", f"/workspaces/{ws}/invitations", json={"email": email}).json()
    assert second["invitation"]["role"] == "viewer"  # SEC-21
    pending = owner.call("GET", f"/workspaces/{ws}/invitations").json()
    assert [i["id"] for i in pending] == [second["invitation"]["id"]]  # the newer one replaced it
    invited = browser()
    invited.sign_up(email)
    assert (
        invited.call("POST", "/invitations/accept", json={"token": first["token"]}).status_code
        == 404
    )

    revoke = owner.call("DELETE", f"/workspaces/{ws}/invitations/{second['invitation']['id']}")
    assert revoke.status_code == 204
    assert (
        invited.call("POST", "/invitations/accept", json={"token": second["token"]}).status_code
        == 404
    )
    assert (
        owner.call(
            "DELETE", f"/workspaces/{ws}/invitations/{second['invitation']['id']}"
        ).status_code
        == 404
    )

    third = owner.call("POST", f"/workspaces/{ws}/invitations", json={"email": email}).json()
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE workspace_invitations"
                " SET expires_at = now() - interval '1 minute' WHERE id = :i"
            ),
            {"i": third["invitation"]["id"]},
        )
    assert owner.call("GET", f"/workspaces/{ws}/invitations").json()[0]["expired"] is True
    assert (
        invited.call("POST", "/invitations/accept", json={"token": third["token"]}).status_code
        == 404
    )

    # A member cannot be invited; an Editor cannot invite.
    viewer_email = team["viewer"].call("GET", "/auth/me").json()["user"]["email"]
    assert (
        owner.call(
            "POST", f"/workspaces/{ws}/invitations", json={"email": viewer_email}
        ).status_code
        == 409
    )
    assert (
        team["editor"]
        .call("POST", f"/workspaces/{ws}/invitations", json={"email": email})
        .status_code
        == 403
    )


@pytest.mark.db
def test_the_matrix_is_the_same_for_every_member_and_marks_their_role(
    team: dict[str, Any],  # noqa: F811
) -> None:
    ws = team["ws"]["id"]
    bodies = {
        r: team[r].call("GET", f"/workspaces/{ws}/permissions").json()
        for r in ("owner", "editor", "viewer")
    }
    assert {r: b["your_role"] for r, b in bodies.items()} == {r: r for r in bodies}
    rows = bodies["viewer"]["rows"]
    assert rows == bodies["owner"]["rows"]
    labels = {row["label"]: row["min_role"] for row in rows}
    assert labels["Run the analysis"] == "editor"
    assert labels["Ask the Assistant"] == "viewer"
    assert labels["Choose the scoring framework"] == "owner"
    assert team["outsider"].call("GET", f"/workspaces/{ws}/permissions").status_code == 404
