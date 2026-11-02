"""
VELTRIX P1.8 — Phase 5 Asynchronous Observability Exporter
Manages thread-safe bounded queuing, deterministic sampling, background batching,
bounded retry, and exporter health metrics.
"""

from datetime import datetime, timezone
import hashlib
import logging
import queue
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from backend.app.observability.client import ExportResult, LangfuseClient
from backend.app.observability.config import LangfuseConfig

logger = logging.getLogger("backend.app.observability.exporter")


def deterministic_sample_decision(trajectory_id: str, sample_rate: float) -> bool:
    """
    Deterministically decides if a trajectory is sampled based on a hash of trajectory_id.
    Ensures all spans for a given trajectory are consistently included or excluded together.
    """
    if sample_rate >= 1.0:
        return True
    if sample_rate <= 0.0:
        return False
    h = hashlib.md5(trajectory_id.encode("utf-8")).hexdigest()
    ratio = (int(h[:8], 16) % 10000) / 10000.0
    return ratio < sample_rate


class LangfuseAsyncExporter:
    """
    Asynchronous background exporter for Langfuse.
    Enqueues observability items non-blockingly and drains batches via background worker.
    """

    def __init__(
        self,
        config: Optional[LangfuseConfig] = None,
        client: Optional[LangfuseClient] = None,
        queue_maxsize: int = 5000,
        batch_size: int = 50,
    ):
        self.config = config or LangfuseConfig.load()
        self.client = client or LangfuseClient(config=self.config)
        self.batch_size = max(1, batch_size)
        self._queue: queue.Queue = queue.Queue(maxsize=queue_maxsize)
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Operational health metrics
        self._successful_exports: int = 0
        self._failed_exports: int = 0
        self._retry_count: int = 0
        self._last_successful_export_at: Optional[datetime] = None
        self._last_export_error: Optional[str] = None
        self._is_connected: bool = False

        if self.config.enabled:
            self._start_worker()

    def _start_worker(self):
        with self._lock:
            if self._worker_thread is None or not self._worker_thread.is_alive():
                self._stop_event.clear()
                self._worker_thread = threading.Thread(
                    target=self._worker_loop,
                    name="langfuse_export_worker",
                    daemon=True,
                )
                self._worker_thread.start()
                logger.info("Langfuse asynchronous exporter worker started.")

    def enqueue(self, item: Dict[str, Any], trajectory_id: Optional[str] = None) -> bool:
        """
        Enqueues an item for background export. Returns immediately.
        Applies deterministic sampling policy. Never blocks callers.
        """
        if not self.config.enabled:
            return False

        if trajectory_id and not deterministic_sample_decision(trajectory_id, self.config.sample_rate):
            logger.debug(f"Trajectory '{trajectory_id}' sampled out from Langfuse export.")
            return False

        # Ensure background thread is running
        self._start_worker()

        try:
            self._queue.put_nowait({"item": item, "retries_left": self.config.max_retries})
            return True
        except queue.Full:
            logger.warning("Langfuse export queue is full. Dropping oldest item to preserve runtime health.")
            try:
                _ = self._queue.get_nowait()
                self._queue.put_nowait({"item": item, "retries_left": self.config.max_retries})
                return True
            except Exception:
                return False

    def _worker_loop(self):
        """Worker thread loop draining batches from queue."""
        while not self._stop_event.is_set():
            batch = self._collect_batch()
            if batch:
                self._process_batch(batch)
            else:
                self._stop_event.wait(self.config.flush_interval_seconds)

        # Drain remaining on exit
        batch = self._collect_batch()
        if batch:
            self._process_batch(batch)

    def _collect_batch(self) -> List[Dict[str, Any]]:
        batch = []
        while len(batch) < self.batch_size:
            try:
                entry = self._queue.get_nowait()
                batch.append(entry)
            except queue.Empty:
                break
        return batch

    def _process_batch(self, batch: List[Dict[str, Any]]):
        if not batch:
            return

        payload_items = [b["item"] for b in batch]
        result: ExportResult = self.client.send_batch(payload_items)

        if result.success:
            self._successful_exports += len(batch)
            self._last_successful_export_at = datetime.now(timezone.utc)
            self._is_connected = True
            for _ in batch:
                self._queue.task_done()
        else:
            self._last_export_error = result.error
            self._is_connected = False
            # Handle bounded retries
            for b in batch:
                if b["retries_left"] > 0:
                    b["retries_left"] -= 1
                    self._retry_count += 1
                    try:
                        self._queue.put_nowait(b)
                    except queue.Full:
                        self._failed_exports += 1
                else:
                    self._failed_exports += 1
                self._queue.task_done()

    def flush(self, timeout: float = 2.0) -> bool:
        """Drains the export queue within timeout."""
        t0 = time.perf_counter()
        while not self._queue.empty() and (time.perf_counter() - t0) < timeout:
            batch = self._collect_batch()
            if batch:
                self._process_batch(batch)
            else:
                break
        return self._queue.empty()

    def stop(self, timeout: float = 2.0):
        """Signals worker to stop and flushes remaining queue."""
        self._stop_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self.flush(timeout=timeout)
            self._worker_thread.join(timeout=timeout)
        self.client.close()

    def get_health(self) -> Dict[str, Any]:
        """Exposes operational health of the Langfuse export bridge."""
        return {
            "enabled": self.config.enabled,
            "connected": self._is_connected,
            "host": self.config.host,
            "sample_rate": self.config.sample_rate,
            "queued_exports": self._queue.qsize(),
            "successful_exports": self._successful_exports,
            "failed_exports": self._failed_exports,
            "retry_count": self._retry_count,
            "last_successful_export_at": (
                self._last_successful_export_at.isoformat()
                if self._last_successful_export_at
                else None
            ),
            "last_export_error": self._last_export_error,
        }
