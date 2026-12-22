"""The permission matrix (IMP-84, proposed): what each role may do, read from the routes.

Every ``/workspaces/{ws}`` route declares its minimum role through ``WorkspaceAccess``. The
matrix groups the routes by area (the router's tag) and minimum role and names each group in
words, so the matrix the Members page shows is the one the API enforces. A test fails when a
route's area and role have no name here, or a name has no route.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute

from elucis.api.auth import WorkspaceAccess
from elucis.modules.identity.context import ROLE_RANK

# (area, minimum role) -> what members with that role or above may do.
LABELS: dict[tuple[str, str], str] = {
    ("insights", "viewer"): "See Insights, themes and feature requests",
    ("search", "viewer"): "Search records, themes, request groups and PRDs",
    ("feedback", "viewer"): "Read feedback records, with personal data masked",
    ("priorities", "viewer"): "See priorities and the scoring framework",
    ("priorities", "editor"): "Estimate effort",
    ("priorities", "owner"): "Choose the scoring framework",
    ("documents", "viewer"): "Read and export PRDs",
    ("documents", "editor"): "Generate and edit PRDs and user stories",
    ("reports", "viewer"): "Read and export reports",
    ("reports", "editor"): "Write reports",
    ("roadmaps", "viewer"): "See roadmaps and milestones",
    ("roadmaps", "editor"): "Create and change roadmaps and milestones",
    ("assistant", "viewer"): "Ask the Assistant",
    ("review", "viewer"): "See the review queue and flagged records",
    ("review", "editor"): "Review and correct labels",
    ("imports", "viewer"): "See imports and their reports",
    ("imports", "editor"): "Upload files and import data",
    ("analysis", "viewer"): "See analysis runs and their progress",
    ("analysis", "editor"): "Run the analysis",
    ("analytics", "viewer"): "See product metrics, releases and their links to feedback",
    ("analytics", "editor"): "Add releases and link metrics to feedback",
    (
        "deletion",
        "owner",
    ): "Permanently delete a record or remove an import, after seeing what it affects",
    ("observability", "owner"): "See health, runs, errors, model latency, logs and record lineage",
    ("workspaces", "viewer"): "See the workspace, its members and this matrix",
    (
        "workspaces",
        "owner",
    ): "Change workspace settings, manage members and invitations, delete the workspace",
}
AREA_ORDER = (
    "insights",
    "search",
    "feedback",
    "priorities",
    "documents",
    "reports",
    "roadmaps",
    "assistant",
    "review",
    "imports",
    "analysis",
    "analytics",
    "observability",
    "deletion",
    "workspaces",
)


@dataclass(frozen=True, slots=True)
class RouteRole:
    method: str
    path: str
    area: str
    role: str


def _walk(routes: list[Any], prefix: str = "") -> Iterator[tuple[str, APIRoute]]:
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix, r
        elif hasattr(r, "original_router"):  # FastAPI's lazily included routers
            yield from _walk(r.original_router.routes, prefix + r.include_context.prefix)
        elif hasattr(r, "routes"):
            yield from _walk(r.routes, prefix)


def _roles(dependant: Any) -> list[str]:
    found: list[str] = []
    for d in dependant.dependencies:
        if isinstance(d.call, WorkspaceAccess):
            found.append(d.call.min_role)
        found += _roles(d)
    return found


def workspace_routes(app: FastAPI) -> list[RouteRole]:
    """Every workspace route with its area and minimum role (more than one role is an error)."""
    out: list[RouteRole] = []
    for prefix, route in _walk(list(app.routes)):
        if "{ws}" not in route.path:
            continue
        roles = set(_roles(route.dependant))
        role = roles.pop() if len(roles) == 1 else "?"
        area = route.tags[0] if route.tags else "?"
        for method in sorted(route.methods or ()):
            out.append(RouteRole(method, prefix + route.path, str(area), role))
    return out


@cache
def _matrix(app_id: int, app: FastAPI) -> tuple[tuple[str, str, str], ...]:
    pairs = {(r.area, r.role) for r in workspace_routes(app)}
    rows = [(area, role, LABELS.get((area, role), f"{area} ({role})")) for area, role in pairs]
    rows.sort(key=lambda x: (AREA_ORDER.index(x[0]) if x[0] in AREA_ORDER else 99, ROLE_RANK[x[1]]))
    return tuple(rows)


def matrix(app: FastAPI) -> tuple[tuple[str, str, str], ...]:
    return _matrix(id(app), app)
