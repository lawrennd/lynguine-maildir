"""Fake offlineimap and mu binaries for unit tests. No network."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path


def write_executable(path: Path, source: str) -> Path:
    path.write_text(source, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def write_fake_offlineimap(path: Path) -> Path:
    return write_executable(
        path,
        """#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
config = None
account = None
i = 0
while i < len(args):
    if args[i] == "-c":
        config = args[i + 1]
        i += 2
        continue
    if args[i] == "-a":
        account = args[i + 1]
        i += 2
        continue
    i += 1
if not config or not account:
    sys.stderr.write("fake-offlineimap: need -c and -a\\n")
    sys.exit(1)
text = Path(config).read_text(encoding="utf-8")
section = f"[Repository {account}-local]"
local = None
current = None
for line in text.splitlines():
    stripped = line.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        current = stripped[1:-1]
        continue
    if current == f"Repository {account}-local" and stripped.lower().startswith("localfolders"):
        local = stripped.split("=", 1)[1].strip()
if not local:
    sys.stderr.write(f"fake-offlineimap: no localfolders for {account}\\n")
    sys.exit(1)
root = Path(os.path.expanduser(local))
inbox = root / "INBOX"
(inbox / "cur").mkdir(parents=True, exist_ok=True)
(inbox / "new").mkdir(parents=True, exist_ok=True)
(inbox / "tmp").mkdir(parents=True, exist_ok=True)
msg = inbox / "cur" / "1.fake:2,S"
msg.write_text("From: a@example.org\\nSubject: synced\\n\\nHello\\n", encoding="utf-8")
print(f"synced {account} -> {root}")
""",
    )


def write_fake_mu(path: Path, hit: dict | None = None) -> Path:
    payload = json.dumps(hit or {})
    return write_executable(
        path,
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
HIT = json.loads({payload!r})
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd in ("--version", "version"):
    print("version 1.14.4-fake")
    raise SystemExit(0)
if cmd == "find":
    print(json.dumps([HIT] if HIT else []))
    raise SystemExit(0)
if cmd == "view":
    target = Path(sys.argv[-1])
    body = "Decoded by mu"
    if target.is_file():
        raw = target.read_text(encoding="utf-8", errors="replace")
        if "\\n\\n" in raw:
            body = raw.split("\\n\\n", 1)[1].strip() or body
    sys.stdout.write("From: a@example.org\\nSubject: Hello\\n\\n" + body + "\\n")
    raise SystemExit(0)
if cmd == "extract":
    dest = "."
    for arg in sys.argv[2:]:
        if arg.startswith("--target-dir="):
            dest = arg.split("=", 1)[1]
    Path(dest).mkdir(parents=True, exist_ok=True)
    (Path(dest) / "report.pdf").write_bytes(b"%PDF-fake")
    raise SystemExit(0)
if cmd == "init":
    raise SystemExit(0)
if cmd == "index":
    raise SystemExit(0)
sys.stderr.write(f"fake-mu: unsupported {{cmd}}\\n")
raise SystemExit(1)
""",
    )
