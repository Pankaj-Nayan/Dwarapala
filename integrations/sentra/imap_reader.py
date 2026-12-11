"""Read-only IMAP inbox reader that scans latest emails with Sentra's detector.

Uses only the Python standard library (imaplib, email, html, re).
Credentials are used only for the single read-only IMAP session and never stored.
"""
from __future__ import annotations

import email
import imaplib
import re
from email.header import decode_header
from email.message import Message

from integrations.sentra.inbox_scanner import scan_message

_TAG_RE = re.compile(r"<[^>]+>")


class ImapAuthError(RuntimeError):
    """Raised when IMAP login fails."""


class ImapConnectionError(RuntimeError):
    """Raised when the IMAP server cannot be reached."""


def _decode_header_str(raw: str | None) -> str:
    if not raw:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(raw):
        if isinstance(chunk, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(chunk.decode(enc, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts).strip()


def _extract_body_and_attachments(msg: Message) -> tuple[str, list[str]]:
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            filename = part.get_filename()
            if filename:
                attachments.append(_decode_header_str(filename))
                continue
            ctype = part.get_content_type()
            if ctype not in ("text/plain", "text/html"):
                continue
            payload = part.get_payload(decode=True)
            if not isinstance(payload, bytes):
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except LookupError:
                text = payload.decode("utf-8", errors="replace")
            if ctype == "text/plain":
                plain_parts.append(text)
            else:
                html_parts.append(_TAG_RE.sub(" ", text))
    else:
        payload = msg.get_payload(decode=True)
        if isinstance(payload, bytes):
            charset = msg.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except LookupError:
                text = payload.decode("utf-8", errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(_TAG_RE.sub(" ", text))
            else:
                plain_parts.append(text)

    body = "\n".join(plain_parts).strip() or "\n".join(html_parts).strip()
    return body[:4000], attachments


def fetch_and_scan_inbox(
    *,
    email_address: str,
    app_password: str,
    imap_host: str = "imap.gmail.com",
    imap_port: int = 993,
    limit: int = 5,
) -> list[dict[str, object]]:
    """Connect read-only to INBOX, fetch the latest `limit` emails, and scan each."""
    conn: imaplib.IMAP4_SSL | None = None
    try:
        conn = imaplib.IMAP4_SSL(imap_host, imap_port, timeout=15)
        conn.login(email_address, app_password)
        status_sel, _ = conn.select("INBOX", readonly=True)
        if status_sel != "OK":
            raise ImapConnectionError("Could not open INBOX.")

        status_search, data = conn.search(None, "ALL")
        if status_search != "OK" or not data or not data[0]:
            return []

        msg_ids = data[0].split()[-limit:]
        results: list[dict[str, object]] = []

        for msg_id in reversed(msg_ids):
            status_fetch, fetched = conn.fetch(msg_id, "(RFC822)")
            if status_fetch != "OK" or not fetched:
                continue
            raw_bytes: bytes | None = None
            for item in fetched:
                if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                    raw_bytes = item[1]
                    break
            if raw_bytes is None:
                continue

            msg = email.message_from_bytes(raw_bytes)
            sender = _decode_header_str(msg.get("From"))
            subject = _decode_header_str(msg.get("Subject")) or "(no subject)"
            date_str = _decode_header_str(msg.get("Date"))
            body, attachments = _extract_body_and_attachments(msg)

            # Extract bare email address if From is "Name <user@domain>"
            addr_match = re.search(r"<([^>]+)>", sender)
            sender_addr = addr_match.group(1).strip() if addr_match else sender

            scan_res = scan_message(
                sender=sender_addr or "unknown@unknown",
                subject=subject,
                body=body or subject,
                attachments=attachments,
            )
            results.append(
                {
                    "uid": msg_id.decode("ascii", errors="replace"),
                    "sender": sender,
                    "subject": subject,
                    "date": date_str,
                    "snippet": " ".join(body.split())[:180],
                    "attachments": attachments,
                    "scan": scan_res,
                }
            )
        return results
    except imaplib.IMAP4.error as exc:
        raise ImapAuthError(
            "IMAP login failed. For Gmail, enable 2FA and use a 16-character App Password."
        ) from exc
    except OSError as exc:
        raise ImapConnectionError(f"Could not connect to IMAP server {imap_host}: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass
