from sqlalchemy import text

from crm.entrypoints.scheduler import (
    LOCK_CLEANUP_OUTBOX,
    cleanup_outbox,
    cleanup_processed_messages,
    run_locked,
)


def test_cleanup_removes_only_old_published_rows(engine):
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO outbox (id, event_type, routing_key, aggregate_type, aggregate_id,
                                    payload, occurred_at, published_at)
                VALUES
                  (gen_random_uuid(), 'X', 'x', 'a', '1', '{}', now(), now() - interval '8 days'),
                  (gen_random_uuid(), 'X', 'x', 'a', '2', '{}', now(), now() - interval '1 day'),
                  (gen_random_uuid(), 'X', 'x', 'a', '3', '{}', now(), NULL);
                INSERT INTO processed_messages VALUES
                       ('c', gen_random_uuid(), 'X', now() - interval '31 days'),
                       ('c', gen_random_uuid(), 'X', now());
                """
            )
        )
    assert run_locked(engine, LOCK_CLEANUP_OUTBOX, "cleanup_outbox", cleanup_outbox)
    assert run_locked(engine, 1002, "cleanup_processed", cleanup_processed_messages)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM outbox")).scalar_one() == 2
        assert conn.execute(text("SELECT count(*) FROM processed_messages")).scalar_one() == 1


def test_job_is_skipped_while_another_instance_holds_the_lock(engine):
    calls = []
    with engine.begin() as other:
        other.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_CLEANUP_OUTBOX})
        ran = run_locked(engine, LOCK_CLEANUP_OUTBOX, "x", lambda c: calls.append(1) or 0)
    assert ran is False and calls == []
