"""Nonblocking cross-worker guard using existing storage, without a new schema."""

import os
import sys
from contextlib import contextmanager
from functools import wraps


class GenerationBusy(ValueError):
    pass


@contextmanager
def exclusive_generation(app):
    if app.DATABASE_URL:
        with app.get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_lock(%s)", (7272153005,))
                if not cur.fetchone()[0]:
                    raise GenerationBusy("generation_busy")
            try:
                yield
            finally:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(%s)", (7272153005,))
    else:
        with open(str(app.SQLITE_SETTINGS_FILE) + ".generation.lock", "a+b") as handle:
            if not handle.tell():
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise GenerationBusy("generation_busy") from exc
            try:
                yield
            finally:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def guarded_step(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        app = sys.modules[function.__module__]
        if not getattr(app, "N5_REVIEW_POLICY_ENABLED", False):
            return function(*args, **kwargs)
        try:
            with exclusive_generation(app):
                return function(*args, **kwargs)
        except GenerationBusy:
            if function.__name__ == "create_gemini_generation_job":
                raise
            return {"ok": True, "done": False, "warning": "generation_busy", "continue_same_step": True,
                    "job_id": args[0], "retryable": True}, 200
    return wrapped
