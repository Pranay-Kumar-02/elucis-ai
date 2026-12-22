"""Deletion impact and results (IMP-89, proposed for D09)."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from elucis.modules.identity.schemas import StrictModel


class DeletionImpactOut(BaseModel):
    """What a deletion changes, counted before anything is deleted (FR-ING-12)."""

    records: int = Field(description="Feedback records that would be deleted")
    analysed: int = Field(description="Of them, records labelled in the current analysis")
    themes: int = Field(description="Themes of the current analysis that lose records")
    request_groups: int = Field(
        description="Request groups of the current analysis that lose records"
    )
    documents: int = Field(
        description="PRDs and reports that cite them; the citations stay as deleted"
    )
    milestones: int = Field(description="Roadmap milestones that cite them")
    answers: int = Field(description="Assistant answers that cite them")
    human_labels: int = Field(description="Records with review labels, which are deleted too")
    files: int = Field(
        description="Stored uploads deleted because they hold the records' original text; "
        "the imports and their other records stay"
    )


class ImportImpactOut(DeletionImpactOut):
    import_id: uuid.UUID
    name: str = Field(description="The import's name, which the Owner types to confirm")
    metric_observations: int = Field(description="Usage metric values from this import")


class RemoveImportIn(StrictModel):
    confirm_name: str = Field(max_length=500, description="The import's name, typed exactly")


class RecordDeletedOut(BaseModel):
    record_id: uuid.UUID
    deleted: int = Field(description="1, or 0 if it was already deleted")
