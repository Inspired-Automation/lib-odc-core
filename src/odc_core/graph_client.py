"""Microsoft Graph helpers: send mail and read an OTP code from a mailbox.

Both functions read Graph app credentials from ``config["graph"]``:
    client_id, client_secret, tenant_id, sender_address

Never hardcode these values in source. ``sender_address`` is only used by
``send_mail``; ``read_otp_code`` takes the mailbox to poll explicitly.
"""

from __future__ import annotations

import base64
import html
import logging
import mimetypes
import re
import time
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import msal
import requests

logger = logging.getLogger(__name__)

#: Graph's sendMail takes attachments inline only up to about 3 MB per
#: request (larger needs an upload session), so bigger files are skipped.
MAX_ATTACHMENT_BYTES = 3 * 1024 * 1024


def _file_attachments(paths: Iterable[str | Path] | None) -> list[dict]:
    """Graph fileAttachment dicts for the readable files in *paths*, within
    MAX_ATTACHMENT_BYTES in total. Files that cannot be attached are logged
    and skipped, so a bad attachment never stops the email itself."""
    attachments: list[dict] = []
    total = 0
    for raw in paths or ():
        if not raw:
            continue
        path = Path(raw)
        try:
            data = path.read_bytes()
        except OSError:
            logger.warning("GRAPH_CLIENT - attachment not readable, sending without it: %s", path)
            continue
        if total + len(data) > MAX_ATTACHMENT_BYTES:
            logger.warning(
                "GRAPH_CLIENT - attachment %s (%d bytes) would exceed %d bytes, sending without it",
                path, len(data), MAX_ATTACHMENT_BYTES,
            )
            continue
        total += len(data)
        attachments.append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": path.name,
            "contentType": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            "contentBytes": base64.b64encode(data).decode("ascii"),
        })
    return attachments


def _acquire_token(config: dict) -> str:
    graph_config = config.get("graph", {})
    tenant_id = graph_config.get("tenant_id")
    client_id = graph_config.get("client_id")
    client_secret = graph_config.get("client_secret")
    if not tenant_id or not client_id or not client_secret:
        raise ValueError(
            "GRAPH_CLIENT - config['graph'] must supply tenant_id, client_id "
            "and client_secret"
        )

    authority = f"https://login.microsoftonline.com/{tenant_id}"
    app = msal.ConfidentialClientApplication(
        client_id=client_id,
        authority=authority,
        client_credential=client_secret,
    )
    result = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in result:
        raise RuntimeError(
            f"Failed to acquire Graph token: {result.get('error_description', result)}"
        )
    return result["access_token"]


def send_mail(
    config: dict,
    recipient: str,
    subject: str,
    body: str,
    *,
    reply_to: str | None = None,
    sender_address: str | None = None,
    attachments: Iterable[str | Path] | None = None,
) -> None:
    """Send a plain-text email via Microsoft Graph.

    Sends as *sender_address* when given (the Graph app needs Mail.Send on
    that mailbox), else as config['graph']['sender_address']. *reply_to*
    sets the message's Reply-To. *attachments* (0.13.12) are local files
    sent as file attachments; one that is missing, unreadable or bigger
    than ``MAX_ATTACHMENT_BYTES`` is skipped with a warning rather than
    failing the send.
    """
    graph_config = config.get("graph", {})
    sender_address = sender_address or graph_config.get("sender_address")
    if not sender_address:
        raise ValueError("GRAPH_CLIENT - config['graph']['sender_address'] is required")

    files = _file_attachments(attachments)
    token = _acquire_token(config)
    url = f"https://graph.microsoft.com/v1.0/users/{sender_address}/sendMail"
    payload = {
        "message": {
            "subject": subject,
            "body": {"contentType": "Text", "content": body},
            "toRecipients": [{"emailAddress": {"address": recipient}}],
        }
    }
    if reply_to:
        payload["message"]["replyTo"] = [{"emailAddress": {"address": reply_to}}]
    if files:
        payload["message"]["attachments"] = files
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    response = requests.post(url, headers=headers, json=payload, timeout=30)
    if response.status_code >= 300:
        raise RuntimeError(
            f"GRAPH_CLIENT - sendMail failed: {response.status_code} {response.text[:200]}"
        )
    logger.debug("GRAPH_CLIENT - mail sent to %s (subject=%s)", recipient, subject)


def _parse_otp_from_body(body: str, *, body_start: str, body_end: str) -> str:
    # Strip markup first. Graph is asked for a text body, but if it returns HTML
    # anyway the digits inside inline styles sit between the marker and the code:
    # `Your one-time code is: ... <div style="color:#202020">965206</div>` made
    # the digit search below return the hex colour 202020 instead of the code.
    # Tags become a space, not "" - markers straddle tags and would otherwise fuse.
    # Whitespace is then collapsed so a marker interrupted by tags
    # ("Your one-time <b>code</b> is:") still matches the configured marker.
    if "<" in body and ">" in body:
        body = html.unescape(re.sub(r"<[^>]+>", " ", body))
        body = re.sub(r"\s+", " ", body)
    if body_start not in body:
        return ""
    after = body.split(body_start, 1)[1]
    if body_end in after:
        after = after.split(body_end, 1)[0]
    code = re.sub(r"\s+", "", after.strip())
    match = re.search(r"\b(\d{4,8})\b", code)
    # No digit group means this is not the OTP mail (or the format changed).
    # Return "" so read_otp_code keeps polling rather than accepting body text
    # as if it were a code.
    return match.group(1) if match else ""


def _address(field: dict | None) -> str:
    """The lower-case address of a Graph recipient object, or ""."""
    return ((field or {}).get("emailAddress") or {}).get("address", "").strip().lower()


def _message_is_for(msg: dict, body: str, address: str) -> bool:
    """True when *address* (lower case) is named on the message: its From,
    Sender, To or Cc, or its body. A mailbox-rule forward arrives from the
    login's own mailbox (or quotes it in the body); a redirect keeps the
    original To."""
    named = {_address(msg.get("from")), _address(msg.get("sender"))}
    for field in ("toRecipients", "ccRecipients"):
        named.update(_address(r) for r in msg.get(field) or [])
    return address in named or address in body.lower()


def _list_recent_messages(
    token: str,
    mailbox: str,
    since: datetime,
    subject_contains: str,
) -> list[dict]:
    since_utc = since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    safe_subject = subject_contains.replace("'", "''")
    filt = (
        f"receivedDateTime ge {since_utc} and "
        f"contains(subject,'{safe_subject}')"
    )
    url = (
        f"https://graph.microsoft.com/v1.0/users/{mailbox}/messages"
        f"?$filter={quote(filt)}&$orderby=receivedDateTime desc&$top=10"
        f"&$select=id,subject,body,receivedDateTime,from,sender,toRecipients,ccRecipients"
    )
    # Ask for the plain-text body: the HTML alternative carries inline styles whose
    # digits can shadow the OTP (see _parse_otp_from_body).
    headers = {
        "Authorization": f"Bearer {token}",
        "Prefer": 'outlook.body-content-type="text"',
    }
    response = requests.get(url, headers=headers, timeout=30)
    if response.status_code != 200:
        logger.debug(
            "GRAPH_CLIENT - list messages failed: %s %s",
            response.status_code, response.text[:200],
        )
        return []
    return response.json().get("value", [])


def read_otp_code(
    config: dict,
    mailbox: str,
    login_time: datetime,
    *,
    subject_contains: str,
    body_start: str,
    body_end: str,
    timeout_s: int = 3600,
    poll_interval_s: int = 10,
    for_address: str | None = None,
) -> str:
    """
    Poll mailbox for an OTP email received after login_time.

    Returns the OTP code string, or raises TimeoutError if not found in time.

    *for_address* (0.15.0) is the login the code was requested for. Several
    logins can forward their codes into one shared mailbox, so without it the
    first code to arrive is taken whoever it was for: a bot waiting for a code
    that never comes then submits another login's. When given, a message is
    only accepted if that address appears in its From, Sender, To or Cc, or in
    its body (an Outlook forward quotes the original "To:" line there); other
    messages are logged once each and skipped.
    """
    deadline = time.time() + timeout_s
    wanted = (for_address or "").strip().lower()
    skipped: set[str] = set()
    logger.debug(
        "GRAPH_CLIENT - polling %s for OTP (since %s, timeout %ds, for %s)",
        mailbox, login_time.isoformat(), timeout_s, wanted or "any login",
    )

    while time.time() < deadline:
        try:
            token = _acquire_token(config)
            messages = _list_recent_messages(token, mailbox, login_time, subject_contains)
            for msg in messages:
                body = msg.get("body", {}).get("content", "") or ""
                if wanted and not _message_is_for(msg, body, wanted):
                    key = msg.get("id") or msg.get("receivedDateTime") or msg.get("subject", "")
                    if key not in skipped:
                        skipped.add(key)
                        logger.info(
                            "GRAPH_CLIENT - skipping an OTP email that is not for %s "
                            "(from %s, received %s)",
                            wanted, _address(msg.get("from")) or "(unknown)",
                            msg.get("receivedDateTime", "?"),
                        )
                    continue
                code = _parse_otp_from_body(body, body_start=body_start, body_end=body_end)
                if code:
                    logger.debug(
                        "GRAPH_CLIENT - OTP found in message: %s", msg.get("subject", "")
                    )
                    return code
        except Exception:
            logger.exception("GRAPH_CLIENT - poll error")

        time.sleep(poll_interval_s)

    raise TimeoutError(
        f"OTP not received in {mailbox} within {timeout_s}s "
        f"(subject contains '{subject_contains}')"
    )
