"""type mu body and attachments come from mu view/extract."""

from pathlib import Path

from lynguine_maildir.mu import read_mu
from tests.fakes import write_fake_mu


def test_read_mu_body_from_view(tmp_path):
    msg = tmp_path / "msg"
    msg.write_text("From: a@example.org\nSubject: Hello\n\nPlain file body\n")
    hit = {
        "path": str(msg),
        "subject": "Hello",
        "message-id": "<id@ex>",
        "from": [{"email": "a@example.org", "name": "Ada"}],
        "date-unix": 1793531510,
        "maildir": "/cam/INBOX",
    }
    binary = write_fake_mu(tmp_path / "mu", hit=hit)
    df = read_mu({"query": "date:today", "binary": str(binary)})
    assert "Plain file body" in df["body"].tolist()[0]


def test_read_mu_extracts_attachments(tmp_path):
    msg = tmp_path / "msg"
    msg.write_text("From: a@example.org\nSubject: Hello\n\nBody\n")
    hit = {
        "path": str(msg),
        "subject": "Hello",
        "message-id": "<id@ex>",
        "from": [{"email": "a@example.org"}],
        "date-unix": 1793531510,
        "maildir": "/INBOX",
    }
    binary = write_fake_mu(tmp_path / "mu", hit=hit)
    dest = tmp_path / "atts"
    df = read_mu(
        {
            "query": "date:today",
            "binary": str(binary),
            "attachments_dir": str(dest),
        }
    )
    assert "report.pdf" in df["attachments"].tolist()[0]
    extracted = list(dest.rglob("report.pdf"))
    assert extracted and extracted[0].is_file()
