"""Shared first-incomplete-step selection for bounded feature recovery queries.

Queries join their selected job as ``j`` and bind ``:now`` in UTC microseconds.
Only fixed SQL fragments are composed here; user input remains in bound values.
"""

WORK_JOIN = (
    " LEFT JOIN telegram_delivery_steps work ON work.job_id=j.id AND work.phase<>'done' "
    "AND NOT EXISTS(SELECT 1 FROM telegram_delivery_steps earlier "
    "WHERE earlier.job_id=work.job_id AND earlier.ordinal<work.ordinal "
    "AND earlier.phase<>'done') "
)

RUNNABLE = (
    " (work.phase IS NULL OR work.phase IN ('failed','ambiguous') "
    "OR (work.phase='ready' AND work.not_before<=:now) "
    "OR (work.phase='inflight' AND work.lease_until<=:now)) "
)

PUBLICATION_JOB = (
    " LEFT JOIN telegram_delivery_jobs j ON j.id=CASE p.phase "
    "WHEN 'primary' THEN p.primary_job WHEN 'fallback' THEN p.fallback_job "
    "WHEN 'controls' THEN p.controls_job WHEN 'complete' THEN p.cleanup_job END "
)
