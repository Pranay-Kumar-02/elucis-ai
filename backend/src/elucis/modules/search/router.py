"""Global search route (IMP-88, proposed for D09)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from elucis.api.auth import DbDep, ViewerDep
from elucis.core.errors import ValidationFailedError
from elucis.modules.search import service
from elucis.modules.search.schemas import SearchOut

router = APIRouter(prefix="/workspaces/{ws}", tags=["search"])


@router.get("/search", summary="Search records, themes, request groups and PRDs (IMP-88)")
def search(
    *,
    ctx: ViewerDep,
    db: DbDep,
    q: Annotated[str, Query(max_length=200, description="Words to find; near spellings count")],
    limit: Annotated[int, Query(ge=1, le=50, description="Records to return")] = 20,
) -> SearchOut:
    query = " ".join(q.split())
    if not service.words(query):
        raise ValidationFailedError(
            "Type at least one letter or number to search.",
            details=[{"field": "q", "issue": "no_words"}],
        )
    return service.search(db, ctx, query, limit)
