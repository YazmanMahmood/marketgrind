"""The three email providers.

Resend and Brevo are both plain HTTPS APIs, so they are called with httpx --
which the project already has -- rather than each one's SDK. Two more
dependencies for two POST requests is not a trade worth making, and an SDK
would also have to be kept current for an endpoint that has not changed in
years.

Neither provider costs anything until an API key is set and EMAIL_PROVIDER is
changed. Both are implemented so that choosing between them is a line in
`.env` rather than a day's work.
"""

from __future__ import annotations

import sys

import httpx

from app.config import get_settings
from app.email.base import EmailError, EmailMessage, EmailProvider, SendResult
from app.logging import get_logger

log = get_logger("email")

#: Long enough for a slow API, short enough that a hung provider cannot hold
#: up a digest run for every other user.
TIMEOUT_SECONDS = 20.0


class ConsoleProvider(EmailProvider):
    """Writes the message to the log instead of sending it.

    The default, so that a development machine cannot email a real person by
    accident. It is a real implementation rather than a stub: it validates the
    message the same way the others do, so a problem with the message itself
    shows up locally rather than in production.
    """

    name = "console"

    def send(self, message: EmailMessage) -> SendResult:
        problem = message.validate()
        if problem:
            # Suppressed, the same as the HTTP providers say it: a reserved
            # domain or a missing body is a decision about the message, not
            # a delivery that might work next time. Reported as a plain
            # failure, the sender handed the articles back and tried the same
            # address again every ten minutes, writing a fresh "failed" row
            # on the reader's alerts page each time.
            return SendResult(ok=False, provider=self.name, error=problem, suppressed=True)

        log.info(
            "email (not sent: console provider)",
            extra={
                "to": message.to,
                "subject": message.subject,
                "chars_html": len(message.html),
                "chars_text": len(message.text),
            },
        )
        # The text body in full, because reading it is the point of this
        # provider -- it is how a digest gets proof-read before any real
        # address is involved.
        _emit("-" * 72)
        _emit(f"To:      {message.to_name or ''} <{message.to}>")
        _emit(f"Subject: {message.subject}")
        if message.unsubscribe_url:
            _emit(f"List-Unsubscribe: {message.unsubscribe_url}")
        _emit("-" * 72)
        _emit(message.text)
        _emit("-" * 72)

        return SendResult(ok=True, provider=self.name, message_id="console")


def _emit(line: str) -> None:
    """Print a line the console can actually carry.

    A worker whose output is redirected to a file on Windows writes it in
    the system code page, and an article summary with a non-breaking hyphen
    in it (U+2011, which newspapers use freely) raised UnicodeEncodeError
    out of `print`. By then the articles had been claimed as sent, so the
    alert was recorded as queued and never went out, and nothing said why.
    The character is replaced rather than the message lost.
    """
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(line.encode(encoding, errors="replace").decode(encoding, errors="replace"))


class _HttpProvider(EmailProvider):
    """Shared behaviour for the two HTTP APIs."""

    endpoint: str = ""

    def __init__(self, api_key: str | None = None, sender: str | None = None,
                 sender_name: str | None = None) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.email_api_key.get_secret_value()
        self.sender = sender or settings.email_from
        self.sender_name = sender_name or settings.email_from_name

    def _check_configured(self) -> None:
        if not self.api_key:
            raise EmailError(
                f"EMAIL_PROVIDER is {self.name} but EMAIL_API_KEY is empty. "
                "Set it in .env, or set EMAIL_PROVIDER=console."
            )
        if not self.sender:
            raise EmailError("EMAIL_FROM is empty, so there is no address to send from.")

    def _payload(self, message: EmailMessage) -> dict:
        raise NotImplementedError

    def _auth_headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _message_id(self, body: dict) -> str | None:
        raise NotImplementedError

    def send(self, message: EmailMessage) -> SendResult:
        self._check_configured()

        problem = message.validate()
        if problem:
            return SendResult(ok=False, provider=self.name, error=problem, suppressed=True)

        try:
            response = httpx.post(
                self.endpoint,
                json=self._payload(message),
                headers={"Content-Type": "application/json", **self._auth_headers()},
                timeout=TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException:
            # The provider may have taken the message and been slow to say
            # so. Not retried: a reader is better served by one missing
            # email than by two copies of every alert on a slow afternoon.
            return SendResult(
                ok=False, provider=self.name, retry=False,
                error=f"timed out after {TIMEOUT_SECONDS}s; not retried, it may have been sent",
            )
        except httpx.HTTPError as exc:
            # str(exc) on an httpx error is the request line, never a header,
            # so the API key cannot travel in it.
            return SendResult(
                ok=False, provider=self.name, error=f"{type(exc).__name__}: {exc}"[:300]
            )

        if response.status_code >= 400:
            return SendResult(
                ok=False,
                provider=self.name,
                status_code=response.status_code,
                error=f"HTTP {response.status_code}: {response.text[:300]}",
                # A refused message (400, 422: the address or the payload)
                # is refused again ten minutes later. Everything else -- a
                # bad key, an unverified sender, a rate limit, a fault --
                # is about us, clears when fixed, and the articles must
                # still go out then.
                retry=response.status_code not in (400, 422),
            )

        try:
            body = response.json()
        except ValueError:
            body = {}

        return SendResult(
            ok=True,
            provider=self.name,
            status_code=response.status_code,
            message_id=self._message_id(body if isinstance(body, dict) else {}),
        )

    def verify(self) -> SendResult:
        try:
            self._check_configured()
        except EmailError as exc:
            return SendResult(ok=False, provider=self.name, error=str(exc))
        return SendResult(ok=True, provider=self.name)


class ResendProvider(_HttpProvider):
    """https://resend.com -- a bearer token and one POST."""

    name = "resend"
    endpoint = "https://api.resend.com/emails"

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _payload(self, message: EmailMessage) -> dict:
        payload = {
            "from": f"{self.sender_name} <{self.sender}>",
            "to": [message.to],
            "subject": message.subject,
            "html": message.html,
            "text": message.text,
        }
        if message.reply_to:
            payload["reply_to"] = message.reply_to
        headers = message.all_headers()
        if headers:
            payload["headers"] = headers
        return payload

    def _message_id(self, body: dict) -> str | None:
        return body.get("id")


class BrevoProvider(_HttpProvider):
    """https://brevo.com -- an api-key header and a differently shaped body."""

    name = "brevo"
    endpoint = "https://api.brevo.com/v3/smtp/email"

    def _auth_headers(self) -> dict[str, str]:
        return {"api-key": self.api_key, "Accept": "application/json"}

    def _payload(self, message: EmailMessage) -> dict:
        recipient: dict[str, str] = {"email": message.to}
        if message.to_name:
            recipient["name"] = message.to_name

        payload: dict = {
            "sender": {"email": self.sender, "name": self.sender_name},
            "to": [recipient],
            "subject": message.subject,
            "htmlContent": message.html,
            "textContent": message.text,
        }
        if message.reply_to:
            payload["replyTo"] = {"email": message.reply_to}
        headers = message.all_headers()
        if headers:
            payload["headers"] = headers
        return payload

    def _message_id(self, body: dict) -> str | None:
        return body.get("messageId")


PROVIDERS: dict[str, type[EmailProvider]] = {
    "console": ConsoleProvider,
    "resend": ResendProvider,
    "brevo": BrevoProvider,
}


def get_provider(name: str | None = None) -> EmailProvider:
    """The configured provider.

    Built fresh each time rather than cached, so that changing EMAIL_PROVIDER
    and restarting is the whole of what switching providers involves.
    """
    chosen = (name or get_settings().email_provider).lower()
    try:
        return PROVIDERS[chosen]()
    except KeyError:
        raise EmailError(
            f"unknown EMAIL_PROVIDER {chosen!r}. One of: {', '.join(sorted(PROVIDERS))}"
        ) from None
