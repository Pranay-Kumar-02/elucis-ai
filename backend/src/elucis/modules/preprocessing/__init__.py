"""Preprocessing (SVC-05 to SVC-07) in the canonical order of D06 §1:

clean -> noise -> standardise (time, rating, version, customer key) -> PII masking ->
exact-duplicate detection -> spam rules (IMP-67). Language detection is deferred.

Every stage is a plain function on plain values, so each can be tested without a database.
``prepare.prepare_batch`` runs them for one batch inside the ingest job.
"""
