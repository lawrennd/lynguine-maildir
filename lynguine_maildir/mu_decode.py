"""Decode Maildir messages through the mu client.

``type: mu`` uses these helpers. ``type: maildir`` keeps Python MIME
listing so folder scans still work without mu.
"""

from __future__ import annotations

import html as html_lib
import subprocess
from pathlib import Path

from .body import BODY_LIMIT, _finish, _html_to_markdown

_STDERR_LIMIT = 500


def mu_view_body(
    path: str | Path,
    *,
    binary: str = "mu",
    muhome: str | None = None,
    images: str = "omit",
    limit: int = BODY_LIMIT,
) -> str:
    """Return truncated listing text from ``mu view``."""
    if not path:
        return ""
    file = Path(path)
    if not file.is_file():
        return ""
    plain = _view(file, binary=binary, muhome=muhome, fmt="plain")
    text = _body_after_headers(plain)
    if not text.strip():
        html = _view(file, binary=binary, muhome=muhome, fmt="html")
        html_body = _body_after_headers(html) or html
        if html_body.strip():
            try:
                text = _html_to_markdown(html_body)
            except (RecursionError, TypeError, ValueError):
                text = html_lib.unescape(html_body)
    text = _finish(text, images=images)
    if limit and len(text) > limit:
        return text[:limit].rstrip() + "\n…"
    return text


def mu_extract_attachments(
    path: str | Path,
    dest_dir: str | Path,
    *,
    binary: str = "mu",
    muhome: str | None = None,
    href_prefix: str = "",
) -> list[dict[str, str]]:
    """Save attachments with ``mu extract`` and return listing dicts."""
    file = Path(path)
    if not file.is_file():
        return []
    root = Path(dest_dir)
    root.mkdir(parents=True, exist_ok=True)
    argv = [
        binary,
        "extract",
        "--save-attachments",
        "--overwrite",
        f"--target-dir={root}",
    ]
    if muhome:
        argv.append(f"--muhome={muhome}")
    argv.append(str(file))
    completed = _run(argv, binary=binary)
    if completed.returncode != 0:
        err = (completed.stderr or "").strip()
        raise ValueError(
            'Type "mu" mu extract failed'
            + (f": {_trim(err)}" if err else f" (exit {completed.returncode})")
        )
    items: list[dict[str, str]] = []
    if not root.is_dir():
        return items
    for child in sorted(root.iterdir()):
        if not child.is_file():
            continue
        href = (
            f"{href_prefix.rstrip('/')}/{child.name}" if href_prefix else ""
        )
        items.append(
            {
                "name": child.name,
                "path": str(child.resolve()),
                "href": href,
                "content_type": "application/octet-stream",
                "size": str(child.stat().st_size),
            }
        )
    return items


def _view(
    path: Path, *, binary: str, muhome: str | None, fmt: str
) -> str:
    argv = [binary, "view", f"--format={fmt}", "--nocolor"]
    if muhome:
        argv.append(f"--muhome={muhome}")
    argv.append(str(path))
    completed = _run(argv, binary=binary)
    if completed.returncode != 0:
        err = (completed.stderr or "").strip()
        raise ValueError(
            'Type "mu" mu view failed'
            + (f": {_trim(err)}" if err else f" (exit {completed.returncode})")
        )
    return completed.stdout or ""


def _body_after_headers(text: str) -> str:
    if not text:
        return ""
    normalised = text.replace("\r\n", "\n")
    parts = normalised.split("\n\n", 1)
    if len(parts) == 2:
        return parts[1]
    return normalised


def _run(argv: list[str], *, binary: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ValueError(
            f'Type "mu" requires the mu binary on PATH (or binary:); '
            f"looked for {binary!r}"
        ) from exc


def _trim(text: str) -> str:
    text = text.strip().replace("\n", " ")
    if len(text) <= _STDERR_LIMIT:
        return text
    return text[:_STDERR_LIMIT] + "…"
