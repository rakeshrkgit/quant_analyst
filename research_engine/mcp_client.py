"""Async, cached access to the official NSE MCP transport."""

import asyncio
import json
import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from os import environ
from pathlib import Path
from time import monotonic, time
from typing import Any

from research_engine.nse_data import Server, run_tool

_PROVIDER_ATTEMPTS = 3

LOG = logging.getLogger("uvicorn.error").getChild("nse_mcp")
ROOT = Path(__file__).resolve().parents[1]


class MCPFailure(ValueError):
    """An upstream tool failure suitable for a widget error."""

    def __init__(self, tool: str, reason: str) -> None:
        self.tool = tool
        super().__init__(reason)


@dataclass(frozen=True)
class Observation:
    """Decoded tool output and its original retrieval timestamp."""

    data: Any
    retrieved_at: str


def decode(reply: dict[str, Any]) -> Any:
    """Read the official server's structured payload or JSON text items."""
    if reply.get("structuredContent") is not None:
        return reply["structuredContent"]
    items = [
        json.loads(row["text"]) for row in reply["content"] if row.get("type") == "text"
    ]
    return items[0] if len(items) == 1 else items


def _log_result(
    tool: str, digest: str, started: float, hit: bool, error: str | None
) -> None:
    LOG.info(
        json.dumps(
            {
                "tool": tool,
                "args_hash": digest,
                "latency_ms": round((monotonic() - started) * 1000),
                "cache_hit": hit,
                "error": error,
            }
        )
    )


class NSEClient:
    """Bound concurrent calls and persist observations by canonical arguments."""

    def __init__(self, cache: Path) -> None:
        self.cache = cache
        config = Path(environ.get("NSE_DASHBOARD_CONFIG", ROOT / "config.yaml"))
        self.config: dict[str, int] = json.loads(config.read_text(encoding="utf-8"))
        self.limiter = asyncio.Semaphore(self.config["concurrency"])

    def _cache(
        self, key: str, item: Observation | None = None, ttl: int = 0
    ) -> Observation | None:
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.cache, timeout=10)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS nse_cache (key TEXT PRIMARY KEY, until REAL, payload TEXT, stamp TEXT)"
            )
            if item is not None:
                db.execute(
                    "INSERT OR REPLACE INTO nse_cache VALUES (?, ?, ?, ?)",
                    (
                        key,
                        time() + ttl if ttl else 1e20,
                        json.dumps(item.data),
                        item.retrieved_at,
                    ),
                )
                return item
            row = db.execute(
                "SELECT payload, stamp FROM nse_cache WHERE key = ? AND until > ?",
                (key, time()),
            ).fetchone()
        return Observation(json.loads(row[0]), row[1]) if row else None

    async def call(
        self, tool: str, *, ttl: str = "live", **arguments: Any
    ) -> Observation:
        """Return cached or newly fetched NSE data and log the request outcome."""
        server: Server = "cash-market" if tool.startswith("cm_") else "bhavcopy"
        digest = sha256(
            json.dumps([server, tool, arguments], sort_keys=True).encode()
        ).hexdigest()
        started = monotonic()
        error = None
        hit = False
        try:
            cached = await asyncio.to_thread(self._cache, digest)
            if cached is not None:
                hit = True
                return cached
            async with self.limiter:
                result = await asyncio.wait_for(
                    self._fetch(server, tool, arguments), self.config["timeout"]
                )
            item = Observation(result, datetime.now(timezone.utc).isoformat())
            await asyncio.to_thread(self._cache, digest, item, self.config.get(ttl, 0))
            return item
        except (TimeoutError, OSError, ValueError, KeyError, sqlite3.Error) as exc:
            error = type(exc).__name__
            raise MCPFailure(tool, str(exc) or "NSE request timed out") from exc
        finally:
            _log_result(tool, digest, started, hit, error)

    async def _fetch(self, server: Server, tool: str, arguments: dict[str, Any]) -> Any:
        for attempt in range(_PROVIDER_ATTEMPTS):
            try:
                payload = decode(
                    await asyncio.to_thread(run_tool, server, tool, arguments)
                )
                if isinstance(payload, dict) and payload.get("error"):
                    raise ValueError(str(payload["error"]))
                return payload
            except OSError:
                if attempt == _PROVIDER_ATTEMPTS - 1:
                    raise
                await asyncio.sleep(0.4 * 2**attempt)
        raise AssertionError("Unreachable retry state")
