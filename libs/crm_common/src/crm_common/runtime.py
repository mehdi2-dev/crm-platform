"""Uzun çalışan process'ler (relay, consumer, scheduler) için ortak yardımcılar."""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


def install_stop_signals() -> threading.Event:
    """SIGTERM/SIGINT gelince set edilen bir Event döner (docker stop ile düzgün kapanış)."""
    stop = threading.Event()

    def _handler(signum: int, _frame: object) -> None:
        logger.info("Kapanış sinyali alındı", extra={"signal": signal.Signals(signum).name})
        stop.set()

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)
    return stop


def start_heartbeat(path: str, stop: threading.Event, interval: float = 10.0) -> threading.Thread:
    """Process canlıyken dosyanın mtime'ını günceller; compose healthcheck bunu okur."""

    def _beat() -> None:
        file = Path(path)
        while not stop.is_set():
            try:
                file.touch()
            except OSError:
                logger.warning("Heartbeat dosyası yazılamadı", extra={"path": path})
            stop.wait(interval)

    thread = threading.Thread(target=_beat, name="heartbeat", daemon=True)
    thread.start()
    return thread


def check_heartbeat(path: str, max_age: float) -> bool:
    try:
        return time.time() - os.path.getmtime(path) <= max_age
    except OSError:
        return False


if __name__ == "__main__":  # python -m crm_common.runtime /tmp/heartbeat 30
    sys.exit(0 if check_heartbeat(sys.argv[1], float(sys.argv[2])) else 1)
