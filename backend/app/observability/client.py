"""
VELTRIX P1.8 — Phase 5 Langfuse HTTP Client & Failure Isolation
Performs resilient, non-blocking HTTP ingestion calls against Langfuse API.
Guarantees complete failure isolation: network or server errors never propagate
to caller and never impact runtime response latency.
"""

import base64
from dataclasses import dataclass
import logging
import time
from typing import Any, Callable, Dict, List, Optional
import httpx

from backend.app.observability.config import LangfuseConfig

logger = logging.getLogger("backend.app.observability.client")


@dataclass
class ExportResult:
    success: bool
    status_code: Optional[int] = None
    items_count: int = 0
    error: Optional[str] = None
    duration_ms: float = 0.0


class LangfuseClient:
    """
    Low-level HTTP transport client for Langfuse ingestion API.
    Enforces authentication, bounded timeouts, and strict failure isolation.
    """

    def __init__(
        self,
        config: Optional[LangfuseConfig] = None,
        mock_sink: Optional[Callable[[List[Dict[str, Any]]], Any]] = None,
    ):
        self.config = config or LangfuseConfig.load()
        self.mock_sink = mock_sink
        self._http_client: Optional[httpx.Client] = None

    def _get_http_client(self) -> httpx.Client:
        if self._http_client is None or self._http_client.is_closed:
            auth_header = None
            if self.config.public_key and self.config.secret_key:
                cred_pair = f"{self.config.public_key}:{self.config.secret_key}"
                encoded = base64.b64encode(cred_pair.encode("utf-8")).decode("utf-8")
                auth_header = f"Basic {encoded}"

            headers = {
                "Content-Type": "application/json",
                "User-Agent": f"VELTRIX-Langfuse-Bridge/{self.config.release}",
                "x-langfuse-ingestion-version": "4",
            }
            if auth_header:
                headers["Authorization"] = auth_header

            self._http_client = httpx.Client(
                base_url=self.config.host,
                headers=headers,
                timeout=httpx.Timeout(self.config.timeout_seconds),
            )
        return self._http_client

    def send_batch(self, batch_items: List[Dict[str, Any]]) -> ExportResult:
        """
        Sends a batch of trace/span/score objects to Langfuse /api/public/ingestion.
        Catches all errors; never raises.
        """
        if not batch_items:
            return ExportResult(success=True, items_count=0)

        # In-memory test sink takes precedence if injected
        if self.mock_sink is not None:
            t0 = time.perf_counter()
            try:
                self.mock_sink(batch_items)
                dur = (time.perf_counter() - t0) * 1000.0
                return ExportResult(success=True, status_code=200, items_count=len(batch_items), duration_ms=dur)
            except Exception as e:
                dur = (time.perf_counter() - t0) * 1000.0
                return ExportResult(success=False, error=str(e), items_count=len(batch_items), duration_ms=dur)

        t0 = time.perf_counter()
        try:
            client = self._get_http_client()
            payload = {"batch": batch_items}
            resp = client.post("/api/public/ingestion", json=payload)
            dur = (time.perf_counter() - t0) * 1000.0

            if 200 <= resp.status_code < 300:
                body = None
                try:
                    body = resp.json()
                except Exception:
                    pass

                # If Langfuse returned a multi-status (207) with individual item errors
                if isinstance(body, dict) and body.get("errors"):
                    first_err = body["errors"][0]
                    err_msg = first_err.get("message") or first_err.get("error") or str(first_err)
                    logger.warning(
                        f"Langfuse ingestion returned item error: {err_msg}",
                        extra={"status_code": resp.status_code, "errors_count": len(body["errors"])},
                    )
                    return ExportResult(
                        success=False,
                        status_code=resp.status_code,
                        items_count=len(batch_items),
                        error=f"Item error: {err_msg}",
                        duration_ms=dur,
                    )

                logger.debug(
                    f"Successfully exported {len(batch_items)} items to Langfuse in {dur:.2f}ms."
                )
                return ExportResult(
                    success=True,
                    status_code=resp.status_code,
                    items_count=len(batch_items),
                    duration_ms=dur,
                )
            else:
                err_text = resp.text[:200]
                logger.warning(
                    f"Langfuse ingestion returned status {resp.status_code}: {err_text}",
                    extra={
                        "status_code": resp.status_code,
                        "duration_ms": round(dur, 2),
                        "items_count": len(batch_items),
                    },
                )
                return ExportResult(
                    success=False,
                    status_code=resp.status_code,
                    items_count=len(batch_items),
                    error=f"HTTP {resp.status_code}: {err_text}",
                    duration_ms=dur,
                )

        except (httpx.ConnectError, httpx.ConnectTimeout) as net_err:
            dur = (time.perf_counter() - t0) * 1000.0
            logger.warning(
                f"Langfuse host unreachable at '{self.config.host}': {net_err}. Failing gracefully.",
                extra={"error_type": "ConnectError", "duration_ms": round(dur, 2)},
            )
            return ExportResult(
                success=False,
                items_count=len(batch_items),
                error=f"ConnectError: {net_err}",
                duration_ms=dur,
            )

        except httpx.TimeoutException as timeout_err:
            dur = (time.perf_counter() - t0) * 1000.0
            logger.warning(
                f"Langfuse export timed out after {self.config.timeout_seconds}s: {timeout_err}",
                extra={"error_type": "TimeoutException", "duration_ms": round(dur, 2)},
            )
            return ExportResult(
                success=False,
                items_count=len(batch_items),
                error=f"Timeout: {timeout_err}",
                duration_ms=dur,
            )

        except Exception as general_err:
            dur = (time.perf_counter() - t0) * 1000.0
            logger.error(
                f"Unexpected exception exporting to Langfuse: {general_err}",
                extra={"error": str(general_err), "duration_ms": round(dur, 2)},
                exc_info=False,
            )
            return ExportResult(
                success=False,
                items_count=len(batch_items),
                error=str(general_err),
                duration_ms=dur,
            )

    def close(self):
        """Closes underlying HTTP connection pool."""
        if self._http_client and not self._http_client.is_closed:
            try:
                self._http_client.close()
            except Exception:
                pass
            self._http_client = None
