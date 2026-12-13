"""Preload the catalogue companies' filings in the background after startup (Investment Board speed).

A cold Board run spent 64–97 s downloading and parsing annual reports (2026-11-12). The filings
cache is per company on local disk for 12 h, and a Render deploy starts with an empty disk, so this
warms it once per boot: one company at a time, a pause between companies, garbage collection after
each (PDF parsing is the memory peak on the 512 MB plan). Failures are skipped; nothing is invented.
Off with BOARD_PRELOAD_FILINGS=0; never runs in tests (FINDOC_CLOUD_IO_DISABLED).
"""
from __future__ import annotations

import gc
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)
START_DELAY_S = 90
GAP_S = 4


def enabled() -> bool:
    return (os.getenv("BOARD_PRELOAD_FILINGS", "1") != "0" and os.getenv("FINDOC_CLOUD_IO_DISABLED") != "1"
            and "pytest" not in os.getenv("_", "") and os.getenv("PYTEST_CURRENT_TEST") is None)


def order() -> list[str]:
    from .universe import CURATED_SYMBOLS, DEFAULT_SYMBOLS
    rest = sorted(s for s in CURATED_SYMBOLS if s not in DEFAULT_SYMBOLS and s != "JIOPLATFORMS")
    return list(DEFAULT_SYMBOLS) + rest


def run(stop: threading.Event | None = None, delay: float = START_DELAY_S, gap: float = GAP_S) -> dict:
    stop = stop or threading.Event()
    if stop.wait(delay):
        return {"stopped": True}
    from .report_sources import company_report
    done, failed, started = 0, 0, time.perf_counter()
    for symbol in order():
        if stop.is_set():
            break
        try:
            ok = bool(company_report(symbol).get("available"))
            done += ok
            failed += not ok
        except Exception:
            failed += 1
        gc.collect()
        if stop.wait(gap):
            break
    result = {"preloaded": done, "unavailable": failed, "seconds": round(time.perf_counter() - started)}
    logger.info("Board filings preload finished: %s", result)
    return result


def start_in_background() -> threading.Thread | None:
    if not enabled():
        return None
    thread = threading.Thread(target=run, name="board-filings-preload", daemon=True)
    thread.start()
    return thread
