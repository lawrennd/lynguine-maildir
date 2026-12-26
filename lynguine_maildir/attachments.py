"""Extract named MIME parts from a Maildir message for listing and forward."""

from __future__ import annotations

import re
from email import policy
from email.parser import BytesParser
from pathlib import Path

_UNSAFE = re.compile(r"[^\w.\-+]+", re.UNICODE)
_SKIP_TYPES = frozenset(
    {
        "text/plain",
        "text/html",
        "multipart/alternative",
        "multipart/related",
        "multipart/mixed",
        "multipart/signed",
        "message/rfc822",
    }
)


def list_attachments(path: str | Path) -> list[dict[str, str | int]]:
    """Return attachment metadata without writing files."""
    message = _parse(path)
    if message is None:
        return []
    out: list[dict[str, str | int]] = []
    for index, part in enumerate(_iter_parts(message)):
        meta = _part_meta(part, index=index)
        if meta is not None:
            out.append(meta)
    return out


def extract_attachments(
    path: str | Path,
    dest_dir: str | Path,
    *,
    href_prefix: str = "",
) -> list[dict[str, str]]:
    """Write attachment bytes under *dest_dir*; return listing dicts."""
    message = _parse(path)
    if message is None:
        return []
    root = Path(dest_dir)
    root.mkdir(parents=True, exist_ok=True)
    used_names: set[str] = set()
    out: list[dict[str, str]] = []
    for index, part in enumerate(_iter_parts(message)):
        meta = _part_meta(part, index=index)
        if meta is None:
            continue
        try:
            payload = part.get_payload(decode=True)
        except (TypeError, ValueError, KeyError, LookupError):
            continue
        if not isinstance(payload, bytes) or not payload:
            continue
        safe = _unique_name(str(meta["name"]), used_names)
        used_names.add(safe.lower())
        target = root / safe
        if not (target.is_file() and target.stat().st_size == len(payload)):
            target.write_bytes(payload)
        href = f"{href_prefix.rstrip('/')}/{safe}" if href_prefix else ""
        out.append(
            {
                "name": safe,
                "path": str(target.resolve()),
                "href": href,
                "content_type": str(meta["content_type"]),
                "size": str(meta["size"]),
            }
        )
    return out


def attachments_markdown(items: list[dict[str, str]]) -> str:
    """Markdown links (or plain names) for a referia listing."""
    if not items:
        return ""
    bits: list[str] = []
    for item in items:
        name = item.get("name") or "attachment"
        href = item.get("href") or ""
        if href:
            bits.append(f"[{name}]({href})")
        else:
            bits.append(name)
    return "Attachments: " + ", ".join(bits)


def attachment_paths_field(items: list[dict[str, str]]) -> str:
    """Newline-separated absolute paths for referia ``attach:`` liquid."""
    return "\n".join(item["path"] for item in items if item.get("path"))


def _parse(path: str | Path):
    file = Path(path)
    if not file.is_file():
        return None
    try:
        with file.open("rb") as handle:
            return BytesParser(policy=policy.default).parse(handle)
    except (OSError, ValueError):
        return None


def _iter_parts(message):
    if message.is_multipart():
        yield from message.walk()
        return
    yield message


def _part_meta(part, *, index: int) -> dict[str, str | int] | None:
    disposition = (part.get_content_disposition() or "").lower()
    filename = part.get_filename()
    content_type = part.get_content_type() or "application/octet-stream"
    if content_type in _SKIP_TYPES and disposition != "attachment":
        return None
    if disposition == "attachment" or filename:
        pass
    else:
        return None
    name = _safe_name(filename or f"part-{index}")
    try:
        payload = part.get_payload(decode=True)
        size = len(payload) if isinstance(payload, bytes) else 0
    except (TypeError, ValueError, KeyError, LookupError):
        size = 0
    if size <= 0:
        return None
    return {
        "name": name,
        "content_type": content_type,
        "size": size,
        "disposition": disposition or "attachment",
    }


def _safe_name(name: str) -> str:
    base = Path(str(name)).name.strip() or "attachment"
    cleaned = _UNSAFE.sub("_", base).strip("._") or "attachment"
    return cleaned[:180]


def _unique_name(name: str, used: set[str]) -> str:
    if name.lower() not in used:
        return name
    stem = Path(name).stem
    suffix = Path(name).suffix
    n = 2
    while True:
        candidate = f"{stem}-{n}{suffix}"
        if candidate.lower() not in used:
            return candidate
        n += 1
