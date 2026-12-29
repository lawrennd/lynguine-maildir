"""offlineimap remote materialise. Fake binaries, no network."""

import json
from pathlib import Path

import pytest

from lynguine.access.download import materialise
from lynguine.access.remote_types import get_remote_type

from tests.fakes import write_executable, write_fake_mu, write_fake_offlineimap
from lynguine_maildir import remote as remote_module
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


# --- sync failures, retries and secrets --------------------------------------

FAKE_REFRESH = "1//0fake-refresh-token"
FAKE_SECRET = "fake-client-secret"


def _scripted_offlineimap(tmp_path: Path, failures: dict[str, str]) -> Path:
    """Fake binary: logs each account, and fails those in ``failures.json``."""
    (tmp_path / "failures.json").write_text(json.dumps(failures), encoding="utf-8")
    return write_executable(
        tmp_path / "offlineimap-scripted",
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        f"root = Path({str(tmp_path)!r})\n"
        "account = sys.argv[sys.argv.index('-a') + 1]\n"
        "with open(root / 'calls.txt', 'a') as calls:\n"
        "    calls.write(account + '\\n')\n"
        "failures = json.loads((root / 'failures.json').read_text())\n"
        "if account in failures:\n"
        "    sys.stderr.write(failures[account])\n"
        "    sys.exit(1)\n",
    )


def _calls(tmp_path: Path) -> list[str]:
    path = tmp_path / "calls.txt"
    return path.read_text(encoding="utf-8").split() if path.exists() else []


def _accounts_item(tmp_path: Path, accounts: list[str], failures=None, **remote):
    maildir = tmp_path / "Maildir"
    rc = tmp_path / "offlineimaprc"
    rc.write_text(
        "[general]\nmetadata = ~/metadata\n"
        + "".join(
            f"[Repository {name}-local]\nlocalfolders = {maildir / name}\n"
            for name in accounts
        ),
        encoding="utf-8",
    )
    return {
        "type": "mu",
        "allowed_roots": [str(tmp_path)],
        "base_directory": str(tmp_path),
        "remote": {
            "type": "offlineimap",
            "accounts": accounts,
            "config": str(rc),
            "maildir": str(maildir),
            "refresh": True,
            "binary": str(_scripted_offlineimap(tmp_path, failures or {})),
            **remote,
        },
    }


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(remote_module, "_now", lambda: now[0])
    return now


REFUSED = (
    "ERROR: HTTP Error 400: Bad Request (configuration is: "
    f"{{'refresh_token': '{FAKE_REFRESH}', 'client_secret': '{FAKE_SECRET}'}})\n"
)


@pytest.mark.parametrize(
    "output, cause",
    [
        (REFUSED, "sign-in was refused"),
        ("CalledProcessError: ['security', 'find-generic-password', '-w']", "Keychain"),
        (f"xoauth2handler got: {{'error': 'x', 'token': '{FAKE_REFRESH}'}}", "sign-in"),
        ("socket.gaierror: nodename nor servname provided", "could not be reached"),
        (f"something new {FAKE_REFRESH} {FAKE_SECRET}", "exit 1"),
    ],
)
def test_sync_error_names_cause_without_output(tmp_path, output, cause):
    item = _accounts_item(tmp_path, ["one"], {"one": output})
    with pytest.raises(ValueError) as caught:
        materialise(item)
    message = str(caught.value)
    assert "one" in message
    assert cause in message
    assert FAKE_REFRESH not in message
    assert FAKE_SECRET not in message
    assert output.strip() not in message


def test_failed_account_does_not_block_the_others(tmp_path, caplog):
    item = _accounts_item(tmp_path, ["one", "two", "three"], {"two": REFUSED})
    with caplog.at_level("WARNING"):
        materialise(item)
    assert _calls(tmp_path) == ["one", "two", "three"]
    assert "two" in caplog.text
    assert "sign-in was refused" in caplog.text
    assert FAKE_REFRESH not in caplog.text
    assert FAKE_SECRET not in caplog.text


def test_all_accounts_failing_raises_and_is_retried(tmp_path):
    item = _accounts_item(tmp_path, ["one", "two"], {"one": REFUSED, "two": REFUSED})
    for _ in range(2):
        with pytest.raises(ValueError, match="one.*two"):
            materialise(item)
    assert _calls(tmp_path) == ["one", "two"] * 2


def test_failed_account_is_retried_before_the_others(tmp_path, clock):
    item = _accounts_item(tmp_path, ["one", "two"], {"two": REFUSED})
    materialise(item)
    materialise(item)
    assert _calls(tmp_path) == ["one", "two"]
    clock[0] += 31
    materialise(item)  # "two" fails again, but "one" is still up to date
    assert _calls(tmp_path) == ["one", "two", "two"]


def test_reload_syncs_again_after_the_interval(tmp_path, clock):
    item = _accounts_item(tmp_path, ["one"])
    materialise(item)
    clock[0] += 299
    materialise(item)
    assert _calls(tmp_path) == ["one"]
    clock[0] += 2
    materialise(item)
    assert _calls(tmp_path) == ["one", "one"]


def test_refresh_interval_zero_syncs_every_load(tmp_path):
    item = _accounts_item(tmp_path, ["one"], refresh_interval=0)
    materialise(item)
    materialise(item)
    assert _calls(tmp_path) == ["one", "one"]


@pytest.mark.parametrize("value", [-1, "60", True, None, float("nan")])
def test_refresh_interval_must_be_a_number(tmp_path, value):
    item = _accounts_item(tmp_path, ["one"], refresh_interval=value)
    with pytest.raises(ValueError, match="refresh_interval"):
        materialise(item)
    assert _calls(tmp_path) == []


def test_mu_index_follows_each_sync(tmp_path, clock):
    mu = write_executable(
        tmp_path / "mu",
        "#!/usr/bin/env python3\n"
        "import sys\n"
        f"with open({str(tmp_path / 'calls.txt')!r}, 'a') as calls:\n"
        "    calls.write('mu-' + sys.argv[1] + '\\n')\n",
    )
    muhome = tmp_path / "muhome"
    muhome.mkdir()
    item = _accounts_item(
        tmp_path, ["one"], mu_index=True, mu_binary=str(mu), muhome=str(muhome)
    )
    materialise(item)
    materialise(item)
    clock[0] += 301
    materialise(item)
    assert _calls(tmp_path) == ["one", "mu-index"] * 2


def test_missing_binary_raises_with_several_accounts(tmp_path):
    item = _accounts_item(tmp_path, ["one", "two"], binary=str(tmp_path / "absent"))
    with pytest.raises(ValueError, match="requires the offlineimap binary"):
        materialise(item)


def test_recent_failure_still_raises_for_a_page_with_only_that_account(tmp_path):
    materialise(_accounts_item(tmp_path, ["one", "two"], {"two": REFUSED}))
    item = _accounts_item(tmp_path, ["one", "two"], {"two": REFUSED})
    item["remote"]["accounts"] = ["two"]
    with pytest.raises(ValueError, match="two"):
        materialise(item)
