"""Materialise a Maildir by wrapping the operator offlineimap kit.

``remote.type: offlineimap`` fills a named Maildir, then optional
``mu_index`` refreshes the mu database. Readers stay ``type: maildir``
and ``type: mu``. Secrets stay in the kit Keychain helpers.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from lynguine.access.paths import confine_configured_path
from lynguine.access.remote_types import register_remote_type

_SYNCED: set[tuple] = set()
_SECTION = re.compile(r"^\[(.+)\]\s*$")
_LOCALFOLDERS = re.compile(r"^(\s*localfolders\s*=\s*).*$", re.IGNORECASE)
_METADATA = re.compile(r"^(\s*metadata\s*=\s*).*$", re.IGNORECASE)


def reset_sync_memo() -> None:
    """Clear the per-process sync memo (tests)."""
    _SYNCED.clear()


def materialise_offlineimap(item, remote, interface=None, prompt=None):
    """Fill ``remote.maildir`` from the named offlineimap account(s)."""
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
    muhome = remote.get("muhome")
    if muhome is not None:
        if not isinstance(muhome, str) or not muhome.strip():
            raise ValueError(
                'remote.type "offlineimap" muhome: must be a non-empty string'
            )
        muhome = confine_configured_path(
            os.path.expanduser(muhome.strip()), item
        )

    memo_key = (tuple(accounts), maildir, config, refresh, mu_index, muhome)
    if memo_key in _SYNCED:
        return maildir

    dest_root = Path(maildir)
    dest_root.mkdir(parents=True, exist_ok=True)

    if refresh:
        rc_path = _config_for_destination(config, accounts, dest_root)
        try:
            for account in accounts:
                _run_offlineimap(
                    binary=binary,
                    config=rc_path,
                    account=account,
                    maildir=maildir,
                )
        finally:
            if os.path.realpath(rc_path) != os.path.realpath(config):
                try:
                    os.unlink(rc_path)
                except OSError:
                    pass
    elif not dest_root.exists():
        raise ValueError(
            f'remote.type "offlineimap" refresh is false and Maildir '
            f'is missing at "{maildir}"'
        )

    if mu_index:
        _run_mu_index(
            binary=mu_binary,
            maildir=maildir,
            muhome=muhome,
        )

    _SYNCED.add(memo_key)
    return maildir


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


def _run_offlineimap(*, binary: str, config: str, account: str, maildir: str) -> None:
    argv = [binary, "-c", config, "-o", "-a", account]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ValueError(
            f'remote.type "offlineimap" requires the offlineimap binary; '
            f"looked for {binary!r}"
        ) from exc
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "").strip()
        raise ValueError(
            f'Failed remote.type "offlineimap" sync for account {account!r} '
            f'config "{config}" maildir "{maildir}"'
            + (f": {err}" if err else f" (exit {completed.returncode})")
        )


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
