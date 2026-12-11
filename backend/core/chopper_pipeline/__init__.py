"""Chopper Task Pipeline — chains existing engine calls behind one approval.

Reuses backend.core.chopper_actions (registry, plan signing, permissions,
audit) for the propose/confirm round trip; this package only adds the
background job runner (jobs.py) and the three single-project report
generators (reports.py) that the existing single-action command layer
did not have.
"""
