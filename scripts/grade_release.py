"""Run the offline release contract on an isolated loopback server."""

from collections.abc import Iterator
from contextlib import contextmanager
from json import dumps, loads
from pathlib import Path
from socket import AF_INET, SOCK_STREAM, socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.error import URLError

import uvicorn

from scripts.smoke_live import fetch
from ui.app import create_app

_STARTUP_SECONDS = 20
_REQUEST_SECONDS = 120
_POLL_SECONDS = 0.05
_REPORT_SIGNATURES = {
    "md": b"SYNTHETIC DATA",
    "html": b"<!doctype html>",
    "pdf": b"%PDF-",
    "csv": b"session",
}


@contextmanager
def _server(root: Path) -> Iterator[str]:
    app = create_app(
        root / "reports",
        root / "cache",
        storage=root / "runs.sqlite3",
        disable_providers=True,
    )
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    with socket(AF_INET, SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + _STARTUP_SECONDS
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(_POLL_SECONDS)
            if not server.started:
                raise RuntimeError("Loopback server did not start")
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=_STARTUP_SECONDS)


def _verify(base: str) -> dict[str, object]:
    for path in ("/", "/docs", "/market-context"):
        fetch(base, path, _REQUEST_SECONDS)
    health = loads(fetch(base, "/healthz", _REQUEST_SECONDS))
    if health != {"status": "ok", "data_mode": "synthetic"}:
        raise ValueError("Expected a healthy synthetic app")
    request = dumps({"idea": "EMA9 > EMA25", "asset": "NIFTY", "seed": 42}).encode()
    result = loads(fetch(base, "/api/research", _REQUEST_SECONDS, request))
    if result.get("synthetic") is not True or set(result.get("downloads", {})) != set(
        _REPORT_SIGNATURES
    ):
        raise ValueError("Expected one synthetic result and four report URLs")
    sizes = {}
    for format_, signature in _REPORT_SIGNATURES.items():
        report = fetch(base, result["downloads"][format_], _REQUEST_SECONDS)
        if signature not in report[:4096]:
            raise ValueError(f"Invalid or empty {format_} report")
        sizes[format_] = len(report)
    return {
        "status": "pass",
        "data_mode": "synthetic",
        "asset": result["asset"],
        "report_bytes": sizes,
    }


def main() -> int:
    """Print a JSON result and return nonzero when release verification fails."""
    try:
        with (
            TemporaryDirectory(prefix="quant-grade-") as directory,
            _server(Path(directory)) as base,
        ):
            result = _verify(base)
    except (OSError, RuntimeError, URLError, ValueError) as error:
        print(dumps({"status": "fail", "error": str(error)}))
        return 1
    print(dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
