"""Materialise a Maildir by wrapping the operator offlineimap kit.

``remote.type: offlineimap`` fills a named Maildir, then optional
``mu_index`` refreshes the mu database. Readers stay ``type: maildir``
and ``type: mu``. Secrets stay in the kit Keychain helpers.
"""

from __future__ import annotations

import logging
import math
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from lynguine.access.paths import confine_configured_path
from lynguine.access.remote_types import register_remote_type

_log = logging.getLogger(__name__)

DEFAULT_REFRESH_INTERVAL = 300.0
FAILURE_RETRY_SECONDS = 30.0

# Times (from _now) until which work already done is not repeated.
_SYNCED: dict[tuple, float] = {}
_FAILED: dict[tuple, float] = {}
_INDEXED: dict[tuple, float] = {}
_now = time.monotonic

# offlineimap prints OAuth parameters, secrets included, when a token request
# fails. Its output is only matched against these patterns, never repeated.
_FAILURE_CAUSES = (
    (
        re.compile(r"HTTP Error 40[013]|invalid_grant|invalid_client|xoauth2handler got"),
        "the sign-in was refused; sign in to this account again",
    ),
    (
        re.compile(r"find-generic-password"),
        "a sign-in value could not be read from Keychain",
    ),
    (
        re.compile(
            r"gaierror|timed out|TimeoutError|Connection (?:refused|reset)"
            r"|Network is unreachable"
        ),
        "the mail server could not be reached",
    ),
)
_SECTION = re.compile(r"^\[(.+)\]\s*$")
_LOCALFOLDERS = re.compile(r"^(\s*localfolders\s*=\s*).*$", re.IGNORECASE)
_METADATA = re.compile(r"^(\s*metadata\s*=\s*).*$", re.IGNORECASE)


def reset_sync_memo() -> None:
    """Forget earlier syncs, so the next load syncs again."""
    _SYNCED.clear()
    _FAILED.clear()
    _INDEXED.clear()


def materialise_offlineimap(item, remote, interface=None, prompt=None):
    """Fill ``remote.maildir`` from the named offlineimap account(s).

    A completed sync is not repeated within ``remote.refresh_interval``
    seconds. If some accounts fail, the rest still sync and a warning names
    the failures. The load raises when no account is up to date.
    """
    del interface, prompt
    accounts = _accounts(remote)
    config = _required_path(remote, "config")
    maildir = _required_path(remote, "maildir")
    maildir = confine_configured_path(maildir, item)
    config = os.path.expanduser(os.path.expandvars(config))
    refresh = bool(remote.get("refresh", False))
    mu_index = bool(remote.get("mu_index", False))
    binary = _optional_str(remote, "binary", "offlineimap")
    mu_binary = _optional_str(remote, "mu_binary", "mu")
    interval = _refresh_interval(remote)
    muhome = remote.get("muhome")
    if muhome is not None:
        if not isinstance(muhome, str) or not muhome.strip():
            raise ValueError(
                'remote.type "offlineimap" muhome: must be a non-empty string'
            )
        muhome = confine_configured_path(
            os.path.expanduser(muhome.strip()), item
        )

    dest_root = Path(maildir)
    dest_root.mkdir(parents=True, exist_ok=True)

    synced = False
    if refresh:
        synced = _sync_accounts(
            accounts=accounts,
            binary=binary,
            config=config,
            maildir=maildir,
            interval=interval,
        )
    elif not dest_root.exists():
        raise ValueError(
            f'remote.type "offlineimap" refresh is false and Maildir '
            f'is missing at "{maildir}"'
        )

    index_key = (maildir, muhome)
    if mu_index and (synced or not _is_current(_INDEXED, index_key)):
        # Forget the last index first, so a failed one is tried again.
        _INDEXED.pop(index_key, None)
        _run_mu_index(
            binary=mu_binary,
            maildir=maildir,
            muhome=muhome,
        )
        _INDEXED[index_key] = _now() + interval

    return maildir


def _is_current(memo: dict[tuple, float], key: tuple) -> bool:
    return key in memo and _now() < memo[key]


def _refresh_interval(remote: dict) -> float:
    value = remote.get("refresh_interval", DEFAULT_REFRESH_INTERVAL)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(
            'remote.type "offlineimap" refresh_interval: must be a number of '
            "seconds, zero or more"
        )
    return float(value)


def _sync_accounts(
    *, accounts: list[str], binary: str, config: str, maildir: str, interval: float
) -> bool:
    """Sync the accounts that are due. Return True if any of them synced."""
    keys = {account: (account, maildir, config) for account in accounts}
    due = [a for a in accounts if not _is_current(_SYNCED, keys[a])]
    if len(due) < len(accounts):
        # Something is up to date, so recent failures can wait to be retried.
        due = [a for a in due if not _is_current(_FAILED, keys[a])]
    if not due:
        return False

    failures: dict[str, str] = {}
    rc_path = _config_for_destination(config, accounts, Path(maildir))
    try:
        for account in due:
            cause = _run_offlineimap(binary=binary, config=rc_path, account=account)
            if cause is None:
                _SYNCED[keys[account]] = _now() + interval
                _FAILED.pop(keys[account], None)
            else:
                failures[account] = cause
    finally:
        if os.path.realpath(rc_path) != os.path.realpath(config):
            try:
                os.unlink(rc_path)
            except OSError:
                pass

    if failures:
        detail = "; ".join(f"{name!r}: {cause}" for name, cause in failures.items())
        advice = (
            f'To see the full output, run: offlineimap -c "{config}" -o -a <account>. '
            "That output can include sign-in secrets."
        )
        synced_now = len(failures) < len(due)
        if not synced_now and not any(
            _is_current(_SYNCED, key) for key in keys.values()
        ):
            raise ValueError(
                f'Failed remote.type "offlineimap" sync to maildir "{maildir}" '
                f"for {detail}. {advice}"
            )
        retry_at = _now() + min(interval, FAILURE_RETRY_SECONDS)
        for account in failures:
            _FAILED[keys[account]] = retry_at
        _log.warning(
            "offlineimap could not sync some accounts, so their mail may be "
            "out of date. %s. %s",
            detail,
            advice,
        )
        return synced_now
    return True


def _accounts(remote: dict) -> list[str]:
    raw_list = remote.get("accounts")
    raw_one = remote.get("account")
    names: list[str] = []
    if raw_list is not None:
        if not isinstance(raw_list, (list, tuple)) or not raw_list:
            raise ValueError(
                'remote.type "offlineimap" accounts: must be a non-empty list'
            )
        names.extend(raw_list)
    if raw_one is not None:
        names.append(raw_one)
    out: list[str] = []
    for name in names:
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                'remote.type "offlineimap" account names must be non-empty strings'
            )
        cleaned = name.strip()
        if cleaned not in out:
            out.append(cleaned)
    if not out:
        raise ValueError(
            'remote.type "offlineimap" requires account: or accounts:'
        )
    return out


def _required_path(remote: dict, key: str) -> str:
    value = remote.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f'remote.type "offlineimap" requires string remote.{key}'
        )
    return os.path.expanduser(os.path.expandvars(value.strip()))


def _optional_str(remote: dict, key: str, default: str) -> str:
    value = remote.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f'remote.type "offlineimap" {key}: must be a non-empty string'
        )
    return str(Path(value.strip()).expanduser())


def _kit_localfolders(config_text: str, account: str) -> str | None:
    section = f"Repository {account}-local"
    current = None
    for line in config_text.splitlines():
        match = _SECTION.match(line)
        if match:
            current = match.group(1).strip()
            continue
        if current == section:
            folders = _LOCALFOLDERS.match(line)
            if folders:
                return line.split("=", 1)[1].strip()
    return None


def _config_for_destination(config: str, accounts: list[str], dest_root: Path) -> str:
    path = Path(config)
    if not path.is_file():
        raise ValueError(
            f'remote.type "offlineimap" config not found at "{config}"'
        )
    text = path.read_text(encoding="utf-8")
    needs_overlay = False
    for account in accounts:
        kit = _kit_localfolders(text, account)
        expected = dest_root / account
        if kit is None:
            raise ValueError(
                f'remote.type "offlineimap" config "{config}" has no '
                f"[Repository {account}-local] localfolders"
            )
        kit_resolved = Path(os.path.expanduser(kit)).resolve()
        if kit_resolved != expected.resolve():
            needs_overlay = True
            break
    if not needs_overlay:
        return str(path)

    metadata = dest_root / ".offlineimap-metadata"
    metadata.mkdir(parents=True, exist_ok=True)
    rewritten = _rewrite_rc(text, accounts, dest_root, metadata)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".offlineimaprc",
        delete=False,
    )
    with handle:
        handle.write(rewritten)
    return handle.name


def _rewrite_rc(
    text: str, accounts: list[str], dest_root: Path, metadata: Path
) -> str:
    wanted = {f"Repository {account}-local": account for account in accounts}
    current = None
    in_general = False
    lines = []
    for line in text.splitlines(keepends=True):
        match = _SECTION.match(line.strip("\n"))
        if match:
            current = match.group(1).strip()
            in_general = current.lower() == "general"
            lines.append(line)
            continue
        if in_general and _METADATA.match(line):
            prefix = _METADATA.match(line).group(1)
            nl = "\n" if line.endswith("\n") else ""
            lines.append(f"{prefix}{metadata}{nl}")
            continue
        if current in wanted and _LOCALFOLDERS.match(line):
            prefix = _LOCALFOLDERS.match(line).group(1)
            nl = "\n" if line.endswith("\n") else ""
            account = wanted[current]
            lines.append(f"{prefix}{dest_root / account}{nl}")
            continue
        lines.append(line)
    return "".join(lines)


def _run_offlineimap(*, binary: str, config: str, account: str) -> str | None:
    """Sync one account. Return None, or the cause if the sync failed."""
    argv = [binary, "-c", config, "-o", "-a", account]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise ValueError(
            f'remote.type "offlineimap" requires the offlineimap binary; '
            f"looked for {binary!r}"
        ) from exc
    if completed.returncode == 0:
        return None
    output = f"{completed.stderr}\n{completed.stdout}"
    for pattern, cause in _FAILURE_CAUSES:
        if pattern.search(output):
            return cause
    return f"offlineimap failed (exit {completed.returncode})"


def _mu_home_missing(muhome: str | None) -> bool:
    """True when the named (or default) mu home is not on disk yet."""
    if muhome:
        return not Path(muhome).exists()
    xdg = os.environ.get("XDG_CACHE_HOME")
    root = Path(xdg) / "mu" if xdg else Path.home() / ".cache" / "mu"
    return not root.exists()


def _run_mu_index(*, binary: str, maildir: str, muhome: str | None) -> None:
    init_argv = [binary, "init", f"--maildir={maildir}"]
    index_argv = [binary, "index"]
    if muhome:
        init_argv.append(f"--muhome={muhome}")
        index_argv.append(f"--muhome={muhome}")
    if _mu_home_missing(muhome):
        _run_mu(init_argv, binary=binary, action="init", maildir=maildir)
    _run_mu(index_argv, binary=binary, action="index", maildir=maildir)


def _run_mu(argv: list[str], *, binary: str, action: str, maildir: str) -> None:
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ValueError(
            f'remote.type "offlineimap" mu_index requires the mu binary; '
            f"looked for {binary!r}"
        ) from exc
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "").strip()
        # mu init on an existing home is not always zero; still try index.
        if action == "init" and "already" in err.lower():
            return
        raise ValueError(
            f'Failed remote.type "offlineimap" mu {action} for maildir '
            f'"{maildir}"' + (f": {err}" if err else f" (exit {completed.returncode})")
        )


register_remote_type("offlineimap", materialise=materialise_offlineimap)
