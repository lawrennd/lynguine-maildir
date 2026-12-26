"""Attachment extract / listing helpers."""

from email.message import EmailMessage
from pathlib import Path

from lynguine_maildir.attachments import (
    attachment_paths_field,
    attachments_markdown,
    extract_attachments,
    list_attachments,
)


def _msg_with_attachment(tmp_path: Path) -> Path:
    msg = EmailMessage()
    msg["From"] = "a@example.org"
    msg["Subject"] = "Files"
    msg.set_content("Hello")
    msg.add_attachment(
        b"%PDF-1.4 fake",
        maintype="application",
        subtype="pdf",
        filename="report.pdf",
    )
    path = tmp_path / "mail.eml"
    path.write_bytes(msg.as_bytes())
    return path


def test_list_and_extract(tmp_path: Path):
    path = _msg_with_attachment(tmp_path)
    listed = list_attachments(path)
    assert len(listed) == 1
    assert listed[0]["name"] == "report.pdf"

    dest = tmp_path / "out"
    items = extract_attachments(
        path, dest, href_prefix="/document/info/attachments/uid"
    )
    assert items[0]["name"] == "report.pdf"
    assert Path(items[0]["path"]).is_file()
    assert items[0]["href"].endswith("/report.pdf")
    assert "report.pdf" in attachments_markdown(items)
    assert "report.pdf" in attachment_paths_field(items)
