"""offlineimap remote materialise. Fake binaries, no network."""

from pathlib import Path

import pytest

from lynguine.access.download import materialise
from lynguine.access.remote_types import get_remote_type

from tests.fakes import write_fake_mu, write_fake_offlineimap
from lynguine_maildir.remote import reset_sync_memo


@pytest.fixture(autouse=True)
def _clear_memo():
    reset_sync_memo()
    yield
    reset_sync_memo()


def _rc(tmp_path: Path, account: str, localfolders: Path) -> Path:
    rc = tmp_path / "offlineimaprc"
    rc.write_text(
        "[general]\n"
        f"accounts = {account}\n"
        "metadata = ~/metadata\n"
        f"[Repository {account}-local]\n"
        "type = Maildir\n"
        f"localfolders = {localfolders}\n",
        encoding="utf-8",
    )
    return rc


def test_import_registers_offlineimap_remote():
    import lynguine_maildir  # noqa: F401

    spec = get_remote_type("offlineimap")
    assert spec.name == "offlineimap"


def test_refresh_false_skips_sync(tmp_path):
    maildir = tmp_path / "Maildir"
    maildir.mkdir()
    rc = _rc(tmp_path, "cam", maildir / "cam")
    item = {
        "type": "mu",
        "allowed_roots": [str(tmp_path)],
        "base_directory": str(tmp_path),
        "remote": {
            "type": "offlineimap",
            "account": "cam",
            "config": str(rc),
            "maildir": str(maildir),
            "refresh": False,
        },
    }
    path = materialise(item)
    assert path == str(maildir.resolve()) or Path(path) == maildir.resolve()


def test_refresh_true_runs_fake_offlineimap(tmp_path):
    kit_root = tmp_path / "kit-mail"
    dest = tmp_path / "cache-mail"
    rc = _rc(tmp_path, "cam", kit_root / "cam")
    binary = write_fake_offlineimap(tmp_path / "offlineimap")
    item = {
        "type": "mu",
        "allowed_roots": [str(tmp_path)],
        "base_directory": str(tmp_path),
        "remote": {
            "type": "offlineimap",
            "account": "cam",
            "config": str(rc),
            "maildir": str(dest),
            "refresh": True,
            "binary": str(binary),
        },
    }
    materialise(item)
    msg = dest / "cam" / "INBOX" / "cur" / "1.fake:2,S"
    assert msg.is_file()
    overlay_needed = kit_root.resolve() != dest.resolve()
    assert overlay_needed


def test_mu_index_runs_fake_mu(tmp_path):
    maildir = tmp_path / "Maildir"
    maildir.mkdir()
    rc = _rc(tmp_path, "cam", maildir / "cam")
    mu = write_fake_mu(tmp_path / "mu")
    item = {
        "type": "mu",
        "allowed_roots": [str(tmp_path)],
        "base_directory": str(tmp_path),
        "remote": {
            "type": "offlineimap",
            "account": "cam",
            "config": str(rc),
            "maildir": str(maildir),
            "refresh": False,
            "mu_index": True,
            "mu_binary": str(mu),
            "muhome": str(tmp_path / "muhome"),
        },
    }
    materialise(item)


def test_vstack_syncs_once(tmp_path):
    dest = tmp_path / "cache-mail"
    rc = _rc(tmp_path, "cam", tmp_path / "kit-mail" / "cam")
    binary = write_fake_offlineimap(tmp_path / "offlineimap")
    counter = tmp_path / "syncs.txt"
    wrapper = tmp_path / "offlineimap-count"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        f"counter = Path({str(counter)!r})\n"
        "n = int(counter.read_text()) if counter.exists() else 0\n"
        "counter.write_text(str(n + 1))\n"
        f"import os, subprocess\n"
        f"raise SystemExit(subprocess.call([{str(binary)!r}, *sys.argv[1:]]))\n",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    remote = {
        "type": "offlineimap",
        "account": "cam",
        "config": str(rc),
        "maildir": str(dest),
        "refresh": True,
        "binary": str(wrapper),
    }
    item = {
        "type": "vstack",
        "allowed_roots": [str(tmp_path)],
        "base_directory": str(tmp_path),
        "remote": remote,
        "specifications": [
            {"type": "mu", "query": "date:today"},
            {"type": "mu", "query": "date:2w"},
        ],
    }
    materialise(item)
    materialise(item)
    assert counter.read_text() == "1"


def test_missing_account_errors(tmp_path):
    rc = _rc(tmp_path, "cam", tmp_path / "Maildir" / "cam")
    item = {
        "type": "mu",
        "allowed_roots": [str(tmp_path)],
        "remote": {
            "type": "offlineimap",
            "config": str(rc),
            "maildir": str(tmp_path / "Maildir"),
        },
    }
    with pytest.raises(ValueError, match="account"):
        materialise(item)
