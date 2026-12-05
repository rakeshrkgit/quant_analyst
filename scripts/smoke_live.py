"""Check a deployed synthetic research service with bounded cold-start retries."""

from argparse import ArgumentParser
from json import dumps, loads
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_URL = "https://quant-analyst-eeym.onrender.com"


def fetch(base: str, path: str, timeout: float, payload: bytes | None = None) -> bytes:
    """Read one deployment response."""
    request = Request(
        base.rstrip("/") + path,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=timeout) as response:
        return bytes(response.read())


def main() -> int:
    """Return 2 for unavailable network, 1 for a broken contract and 0 on success."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--attempts", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=35)
    args = parser.parse_args()
    for attempt in range(args.attempts):
        try:
            fetch(args.url, "/", args.timeout)
            fetch(args.url, "/docs", args.timeout)
            health = loads(fetch(args.url, "/healthz", args.timeout))
            if health != {"status": "ok", "data_mode": "synthetic"}:
                print("FAIL: expected a healthy synthetic deployment")
                return 1
            payload = dumps(
                {"idea": "EMA50 > EMA200", "asset": "NIFTY", "seed": 42}
            ).encode()
            result = loads(fetch(args.url, "/api/research", args.timeout, payload))
            if result.get("synthetic") is True and result.get("downloads"):
                print("PASS: home, docs, health and synthetic report request")
                return 0
            print("FAIL: synthetic research result or downloads missing")
            return 1
        except HTTPError as error:
            if error.code not in {502, 503, 504}:
                print(f"FAIL: deployment returned HTTP {error.code}")
                return 1
        except (URLError, TimeoutError):
            pass
        except ValueError:
            print("FAIL: deployment returned an invalid JSON response")
            return 1
        if attempt + 1 < args.attempts:
            sleep(5)
    print("UNAVAILABLE: deployment or network did not respond after retries")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
