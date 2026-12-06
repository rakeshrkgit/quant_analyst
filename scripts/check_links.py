"""Validate relative documentation links and optionally check hosted URLs."""

import re
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)]+)\)")


def check_local(source: Path, target: str) -> bool:
    """Resolve a file and a GitHub-style Markdown heading fragment."""
    link = urlsplit(target)
    path = source.parent / unquote(link.path) if link.path else source
    if not path.exists():
        return False
    if not link.fragment or path.suffix != ".md":
        return True
    if re.fullmatch(r"L\d+(?:-L\d+)?", link.fragment):
        return True
    headings = re.findall(r"^#{1,6} +(.+)$", path.read_text(encoding="utf-8"), re.M)
    anchors = {
        re.sub(r"[^\w -]", "", value.lower()).replace(" ", "-") for value in headings
    }
    return unquote(link.fragment) in anchors


def remote(target: str) -> tuple[str, str]:
    """Return the result of checking an HTTP link."""
    try:
        with urlopen(
            Request(target, headers={"User-Agent": "quant-analyst-link-check"}),
            timeout=8,
        ):
            return target, "ok"
    except HTTPError as error:
        return target, f"HTTP {error.code}"
    except (URLError, TimeoutError):
        return target, "unreachable"


def _scan_links(sources: list[Path]) -> tuple[list[str], set[str]]:
    broken, hosted = [], set()
    for source in sources:
        for target in LINK.findall(source.read_text(encoding="utf-8")):
            if urlsplit(target).scheme in {"http", "https"}:
                hosted.add(target)
            elif not check_local(source, target):
                broken.append(f"{source.relative_to(ROOT)} → {target}")

    return broken, hosted


def main() -> int:
    """Check submitted README and docs, marking unavailable networks explicitly."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    sources = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
    broken, hosted = _scan_links(sources)
    print(f"Local links: {len(broken)} broken across {len(sources)} files")
    for item in broken:
        print(item)
    if args.online:
        with ThreadPoolExecutor(max_workers=5) as pool:
            for target, result in pool.map(remote, sorted(hosted)):
                print(f"{result}: {target}")
                if result in {"HTTP 404", "HTTP 410"}:
                    broken.append(target)
    return int(bool(broken))


if __name__ == "__main__":
    raise SystemExit(main())
