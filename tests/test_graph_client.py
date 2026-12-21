from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from odc_core import graph_client

CONFIG = {
    "graph": {
        "tenant_id": "tenant",
        "client_id": "client",
        "client_secret": "secret",
        "sender_address": "bot@example.com",
    }
}


def _mock_msal_app(token_result):
    app = MagicMock()
    app.acquire_token_for_client.return_value = token_result
    return app


def test_acquire_token_missing_config_raises():
    with pytest.raises(ValueError):
        graph_client._acquire_token({"graph": {}})


@patch("odc_core.graph_client.msal.ConfidentialClientApplication")
def test_acquire_token_success(mock_app_cls):
    mock_app_cls.return_value = _mock_msal_app({"access_token": "tok123"})

    token = graph_client._acquire_token(CONFIG)

    assert token == "tok123"


@patch("odc_core.graph_client.msal.ConfidentialClientApplication")
def test_acquire_token_failure_raises_runtime_error(mock_app_cls):
    mock_app_cls.return_value = _mock_msal_app(
        {"error": "invalid_client", "error_description": "bad secret"}
    )

    with pytest.raises(RuntimeError):
        graph_client._acquire_token(CONFIG)


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok123")
def test_send_mail_success(mock_token, mock_post):
    mock_post.return_value = MagicMock(status_code=202)

    graph_client.send_mail(CONFIG, "user@example.com", "Subject", "Body")

    mock_post.assert_called_once()
    assert "sendMail" in mock_post.call_args.args[0]


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok123")
def test_send_mail_failure_raises(mock_token, mock_post):
    mock_post.return_value = MagicMock(status_code=400, text="bad request")

    with pytest.raises(RuntimeError):
        graph_client.send_mail(CONFIG, "user@example.com", "Subject", "Body")


def test_send_mail_missing_sender_raises():
    with pytest.raises(ValueError):
        graph_client.send_mail({"graph": {}}, "user@example.com", "s", "b")


def test_parse_otp_from_body_extracts_digits():
    body = "Hello,START123456END goodbye"
    code = graph_client._parse_otp_from_body(body, body_start="START", body_end="END")
    assert code == "123456"


def test_parse_otp_from_body_missing_start_returns_empty():
    code = graph_client._parse_otp_from_body("no marker here", body_start="START", body_end="END")
    assert code == ""


def test_parse_otp_from_body_no_digits_returns_empty():
    # Marker present but no 4-8 digit group: must return "" so read_otp_code
    # keeps polling rather than treating the body text as a code.
    body = "Hello,STARTno code in hereEND goodbye"
    code = graph_client._parse_otp_from_body(body, body_start="START", body_end="END")
    assert code == ""


def test_parse_otp_from_body_ignores_digits_in_html_styles():
    # Regression: the real Wave OTP mail renders the code inside a styled div, and
    # the hex colour sat between the marker and the code - so the digit search
    # returned 202020 instead of 965206 on every single run.
    body = (
        '<div style="font-size:16px">Your one-time code is:</div>'
        '<div style="letter-spacing:2px; color:#202020">965206</div>'
        "<div>This code expires in 10 minutes.</div>"
    )
    code = graph_client._parse_otp_from_body(
        body,
        body_start="Your one-time code is:",
        body_end="This code expires in 10 minutes.",
    )
    assert code == "965206"


def test_parse_otp_from_body_handles_marker_split_across_tags():
    body = "<p>Your one-time <b>code</b> is:</p><h1>745227</h1><p>expires</p>"
    code = graph_client._parse_otp_from_body(
        body, body_start="Your one-time code is:", body_end="expires",
    )
    assert code == "745227"


def test_parse_otp_from_body_unescapes_entities():
    body = "<p>Code&nbsp;is:</p><span>4321</span>"
    code = graph_client._parse_otp_from_body(body, body_start="is:", body_end="ZZZ")
    assert code == "4321"


@patch("odc_core.graph_client.requests.get")
@patch("odc_core.graph_client._acquire_token", return_value="tok123")
def test_list_recent_messages_requests_text_body(mock_token, mock_get):
    # The Prefer header is what stops Graph returning the HTML alternative.
    mock_get.return_value = MagicMock(status_code=200, json=lambda: {"value": []})

    graph_client._list_recent_messages(
        "tok123", "mailbox@example.com", datetime.now(timezone.utc), "code",
    )

    headers = mock_get.call_args.kwargs["headers"]
    assert headers["Prefer"] == 'outlook.body-content-type="text"'


@patch("odc_core.graph_client.time.sleep", return_value=None)
@patch("odc_core.graph_client._list_recent_messages")
@patch("odc_core.graph_client._acquire_token", return_value="tok123")
def test_read_otp_code_found(mock_token, mock_list, mock_sleep):
    mock_list.return_value = [
        {"subject": "Your code", "body": {"content": "STARTCODE654321ENDrest"}}
    ]

    code = graph_client.read_otp_code(
        CONFIG,
        "mailbox@example.com",
        datetime.now(timezone.utc),
        subject_contains="code",
        body_start="STARTCODE",
        body_end="END",
        timeout_s=5,
        poll_interval_s=0,
    )

    assert code == "654321"


@patch("odc_core.graph_client.time.sleep", return_value=None)
@patch("odc_core.graph_client.time.time")
@patch("odc_core.graph_client._list_recent_messages", return_value=[])
@patch("odc_core.graph_client._acquire_token", return_value="tok123")
def test_read_otp_code_times_out(mock_token, mock_list, mock_time, mock_sleep):
    # Monotonic clock rather than a fixed list, so the test still asserts the
    # TimeoutError if the implementation changes how often it calls time().
    clock = iter(range(0, 1000))
    mock_time.side_effect = lambda: next(clock)

    with pytest.raises(TimeoutError):
        graph_client.read_otp_code(
            CONFIG,
            "mailbox@example.com",
            datetime.now(timezone.utc),
            subject_contains="code",
            body_start="STARTCODE",
            body_end="END",
            timeout_s=5,
            poll_interval_s=0,
        )


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok")
def test_send_mail_reply_to_and_sender_override(mock_token, mock_post):
    mock_post.return_value = MagicMock(status_code=202)

    graph_client.send_mail(
        CONFIG, "to@example.com", "Subj", "Body",
        reply_to="support@example.com", sender_address="noreply@example.com",
    )

    url = mock_post.call_args.args[0]
    payload = mock_post.call_args.kwargs["json"]
    assert "/users/noreply@example.com/sendMail" in url
    assert payload["message"]["replyTo"] == [{"emailAddress": {"address": "support@example.com"}}]


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok")
def test_send_mail_defaults_unchanged(mock_token, mock_post):
    mock_post.return_value = MagicMock(status_code=202)

    graph_client.send_mail(CONFIG, "to@example.com", "Subj", "Body")

    assert "/users/bot@example.com/sendMail" in mock_post.call_args.args[0]
    assert "replyTo" not in mock_post.call_args.kwargs["json"]["message"]


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok")
def test_send_mail_attaches_files(mock_token, mock_post, tmp_path):
    import base64
    mock_post.return_value = MagicMock(status_code=202)
    shot = tmp_path / "123_TGP_password_change_required.png"
    shot.write_bytes(b"\x89PNG fake")

    graph_client.send_mail(CONFIG, "to@example.com", "Subj", "Body", attachments=[shot])

    attachments = mock_post.call_args.kwargs["json"]["message"]["attachments"]
    assert attachments == [{
        "@odata.type": "#microsoft.graph.fileAttachment",
        "name": shot.name,
        "contentType": "image/png",
        "contentBytes": base64.b64encode(b"\x89PNG fake").decode("ascii"),
    }]


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok")
def test_send_mail_skips_missing_or_oversized_attachments(mock_token, mock_post, tmp_path, monkeypatch):
    mock_post.return_value = MagicMock(status_code=202)
    monkeypatch.setattr(graph_client, "MAX_ATTACHMENT_BYTES", 10)
    big = tmp_path / "big.png"
    big.write_bytes(b"x" * 11)

    graph_client.send_mail(
        CONFIG, "to@example.com", "Subj", "Body", attachments=[tmp_path / "missing.png", big, None],
    )

    mock_post.assert_called_once()
    assert "attachments" not in mock_post.call_args.kwargs["json"]["message"]


@patch("odc_core.graph_client.requests.post")
@patch("odc_core.graph_client._acquire_token", return_value="tok")
def test_send_mail_no_attachments_key_by_default(mock_token, mock_post):
    mock_post.return_value = MagicMock(status_code=202)
    graph_client.send_mail(CONFIG, "to@example.com", "Subj", "Body")
    assert "attachments" not in mock_post.call_args.kwargs["json"]["message"]


def _otp_msg(code, *, sender="", to=(), body_extra="", msg_id=None):
    return {
        "id": msg_id or f"m{code}",
        "subject": "FW: Your verification code",
        "receivedDateTime": "2026-01-01T10:30:00Z",
        "from": {"emailAddress": {"address": sender}},
        "toRecipients": [{"emailAddress": {"address": a}} for a in to],
        "body": {"content": f"{body_extra} Here's your verification code: {code} This code"},
    }


def _read_for(address, messages):
    with patch("odc_core.graph_client._acquire_token", return_value="tok"), \
            patch("odc_core.graph_client._list_recent_messages", return_value=messages), \
            patch("odc_core.graph_client.time.sleep", return_value=None):
        return graph_client.read_otp_code(
            CONFIG, "mailbox@example.com", datetime.now(timezone.utc),
            subject_contains="Your verification code",
            body_start="Here's your verification code:", body_end="This code",
            timeout_s=5, poll_interval_s=0, for_address=address,
        )


def test_read_otp_code_for_address_skips_other_logins_codes():
    # Regression (2026-12): a login whose codes never arrived took the code
    # another login's run had just requested, newest first.
    messages = [
        _otp_msg("111111", sender="client-b@example.com"),
        _otp_msg("222222", sender="client-a@example.com",
                 body_extra="To: Client A <client-a@example.com>"),
        _otp_msg("333333", sender="no-reply@portal.example.com", to=["Client-C@Example.org"]),
    ]
    assert _read_for("client-c@example.org", messages) == "333333"
    assert _read_for("client-a@example.com", messages) == "222222"
    assert _read_for(" Client-B@example.com ", messages) == "111111"


@patch("odc_core.graph_client.time.time")
def test_read_otp_code_for_address_times_out_on_only_other_logins(mock_time):
    clock = iter(range(0, 1000))
    mock_time.side_effect = lambda: next(clock)
    with pytest.raises(TimeoutError):
        _read_for("client-c@example.org", [_otp_msg("111111", sender="client-b@example.com")])


def test_read_otp_code_without_for_address_takes_first_code():
    messages = [_otp_msg("111111", sender="client-b@example.com")]
    assert _read_for(None, messages) == "111111"


@patch("odc_core.graph_client.requests.get")
def test_list_recent_messages_selects_addresses(mock_get):
    mock_get.return_value = MagicMock(status_code=200, json=lambda: {"value": []})
    graph_client._list_recent_messages("tok", "mailbox@example.com", datetime.now(timezone.utc), "code")
    url = mock_get.call_args.args[0]
    for field in ("from", "sender", "toRecipients", "ccRecipients"):
        assert field in url
