import os
import signal
import time

from storage.database import connection

from guidelines.publication import prepare_automatic_rules
from guidelines.review import publish_rules
from guidelines.sync import synchronize

LOCK = 78162027


def run_one():
    from psycopg.types.json import Jsonb

    # Session lock covers the full network job and releases automatically on disconnect.
    with connection() as lock:
        if not lock.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]:
            return False
        lock.commit()
        if run_publication():
            return True
        with connection() as conn:
            conn.execute(
                "UPDATE knowledge_sync_runs SET status='failed',finished_at=now(),failure_reason='Предыдущая синхронизация прервана' WHERE status='processing'"
            )
            row = conn.execute("""SELECT id,mode,diagnosis_code FROM knowledge_sync_runs
                WHERE status='pending' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
            if not row:
                return False
            identifier, mode, diagnosis_code = row
            conn.execute(
                "UPDATE knowledge_sync_runs SET status='processing',started_at=now() WHERE id=%s",
                (identifier,),
            )

        def progress(value):
            with connection() as conn:
                conn.execute(
                    "UPDATE knowledge_sync_runs SET result=%s WHERE id=%s", (Jsonb(value), identifier)
                )

        try:
            if mode == "official":
                result = synchronize(progress, diagnosis_code=diagnosis_code)
            elif mode == "rebuild":
                with connection() as conn:
                    if not conn.execute(
                        "SELECT EXISTS (SELECT 1 FROM clinical_guidelines WHERE document IS NOT NULL)"
                    ).fetchone()[0]:
                        raise ValueError("Сначала загрузите рекомендации Минздрава")
                result = {"failed": 0, "total": 0}
            else:
                raise ValueError("Неизвестный режим синхронизации КР")
            if result.get("skipped"):
                raise ValueError("Есть пропущенные редакции КР. Публикация отменена.")
            if not result["failed"]:
                result["automatic_rules"] = prepare_automatic_rules()
                progress(result)
            status = "completed"
            if result["failed"]:
                status = "partial" if result["failed"] < result["total"] else "failed"
            with connection() as conn:
                conn.execute(
                    "UPDATE knowledge_sync_runs SET status=%s,finished_at=now() WHERE id=%s",
                    (status, identifier),
                )
        except Exception as error:  # noqa: BLE001 - persist the terminal state for any failed job
            with connection() as conn:
                conn.execute(
                    "UPDATE knowledge_sync_runs SET status='failed',finished_at=now(),failure_reason=%s WHERE id=%s",
                    (f"{type(error).__name__}: {str(error)[:250]}", identifier),
                )
        return True


def run_publication():
    # The outer session lock prevents concurrent workers from claiming one publication.
    with connection() as conn:
        conn.execute(
            "UPDATE knowledge_publications SET status='failed',finished_at=now(),failure_reason='Предыдущая публикация прервана; проверьте версии перед повтором' WHERE status='processing'"
        )
        row = conn.execute(
            "SELECT id,source_id,reviewed_by,adult_scope_confirmed,rules FROM knowledge_publications WHERE status='pending' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if not row:
            return False
        identifier, source, reviewer, adult, rules = row
        conn.execute("UPDATE knowledge_publications SET status='processing' WHERE id=%s", (identifier,))
    try:
        version = publish_rules(rules, f"chief:{reviewer}", adult, replace_source=source)
        with connection() as conn:
            conn.execute(
                "UPDATE knowledge_publications SET status='completed',version=%s,finished_at=now() WHERE id=%s",
                (version, identifier),
            )
    except Exception as error:  # noqa: BLE001 - persist the terminal state for any failed job
        with connection() as conn:
            conn.execute(
                "UPDATE knowledge_publications SET status='failed',failure_reason=%s,finished_at=now() WHERE id=%s",
                (f"{type(error).__name__}: {str(error)[:250]}", identifier),
            )
    return True


def schedule_first_import():
    with connection() as conn:
        # Same lock as the administrator's manual sync request.
        conn.execute("SELECT pg_advisory_xact_lock(78162028)")
        conn.execute("""INSERT INTO knowledge_sync_runs (mode,status,schedule_key,created_at)
            SELECT 'official','pending','first-import',now()
            WHERE NOT EXISTS (SELECT 1 FROM clinical_guidelines)
              AND NOT EXISTS (SELECT 1 FROM knowledge_sync_runs)
              AND NOT EXISTS (SELECT 1 FROM clinical_rule_sets)
            ON CONFLICT (schedule_key) DO NOTHING""")


def serve():
    from psycopg import Error as DatabaseError

    def stop(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    first_import = os.getenv("AUTO_IMPORT_GUIDELINES", "true").lower() == "true"
    while True:
        try:
            if first_import:
                schedule_first_import()
                first_import = False
            run_one()
        except (DatabaseError, OSError) as error:
            print("Knowledge worker:", type(error).__name__, flush=True)
        time.sleep(5)


if __name__ == "__main__":
    serve()
