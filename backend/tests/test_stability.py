import threading
import time

from app.database import _WRITE_LOCK
from app.integrations import base


def test_record_api_event_never_blocks_on_write_lock():
    base._PENDING_EVENTS.clear()
    held, release = threading.Event(), threading.Event()

    def holder():
        with _WRITE_LOCK:
            held.set()
            release.wait(5)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(2)
    t0 = time.monotonic()
    base.record_api_event("x", "/y", 200, 1, None)
    assert time.monotonic() - t0 < 0.5
    assert len(base._PENDING_EVENTS) == 1
    release.set()
    t.join()
    base.record_api_event("x", "/z", 200, 1, None)
    assert len(base._PENDING_EVENTS) == 0


def test_retention_runs_on_empty_db():
    from app.services.retention import prune_once
    assert set(prune_once()) == {"wallet_snapshots", "api_events", "token_snapshots"}
