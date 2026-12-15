"""The email provider interface, and the message that goes through it.

One interface, three implementations, chosen by the EMAIL_PROVIDER setting.
Nothing above this layer knows or cares which one is in use, so moving from
Resend to Brevo -- or to SES later -- is a configuration change rather than a
rewrite.

`console` is the default on purpose. A development machine that is one typo
away from emailing a real customer is a development machine that will
eventually do it.

Every provider follows the same two rules:

- **It never raises for an ordinary failure.** A send returns a SendResult
  saying what happened, and the caller writes that to `notifications`. An
  exception escaping here would stop a digest run partway through and leave
  some users emailed and others not, with no record of which.
- **It never puts the API key anywhere but the request.** Not in a log line,
  not in an error message, not in a result.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

#: Addresses we will never send to, whatever the database says. Example.com
#: and friends are reserved by RFC 2606; `.invalid` is reserved too and is
#: what the demo seed uses. A test fixture that leaks into production must
#: not become an email to a stranger.
UNSENDABLE_DOMAINS = frozenset(
    {"example.com", "example.net", "example.org", "test", "invalid", "localhost"}
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailError(RuntimeError):
    """Configuration is wrong -- no API key, no sender address.

    Raised rather than returned, because it is a deployment problem that will
    not fix itself on the next attempt and must not be recorded as a delivery
    failure. Recording it as one would corrupt the bounce rate.
    """


@dataclass
class EmailMessage:
    """One message, ready to send.

    Both bodies are required. A plain-text alternative is not optional
    politeness: it is what a text-only client shows, what a screen reader
    prefers, and a large part of what keeps a message out of the spam folder.
    """

    to: str
    subject: str
    html: str
    text: str
    to_name: str | None = None
    reply_to: str | None = None
    #: Added as List-Unsubscribe headers. Mail providers increasingly require
    #: these for bulk mail, and a reader who cannot find the unsubscribe link
    #: marks the message as spam instead, which is far worse for us.
    unsubscribe_url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)

    def validate(self) -> str | None:
        """Why this message cannot be sent, or None if it can."""
        if not _EMAIL.match(self.to or ""):
            return f"not a valid address: {self.to!r}"

        domain = self.to.rsplit("@", 1)[-1].lower()
        if domain in UNSENDABLE_DOMAINS or domain.endswith((".invalid", ".test", ".example")):
            return f"reserved domain, refusing to send: {domain}"
        if not self.subject.strip():
            return "no subject"
        if not self.html.strip() or not self.text.strip():
            return "a message needs both an HTML and a plain-text body"
        return None

    def all_headers(self) -> dict[str, str]:
        headers = dict(self.headers)
        if self.unsubscribe_url:
            headers["List-Unsubscribe"] = f"<{self.unsubscribe_url}>"
            # Tells the provider the link is safe to call without a
            # confirmation page, which is what one-click unsubscribe means.
            headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        return headers


@dataclass
class SendResult:
    """What happened. One of these becomes one `notifications` row."""

    ok: bool
    provider: str
    message_id: str | None = None
    error: str | None = None
    status_code: int | None = None
    #: True when we declined to send rather than tried and failed -- an
    #: unsubscribed user, a reserved domain. Counted separately, because a
    #: suppression is correct behaviour and a failure is not.
    suppressed: bool = False
    #: Whether sending the same message again is the right response to this
    #: failure. False for a timeout, where the provider may well have
    #: accepted the message and a retry would send it twice; and for a 4xx
    #: other than 429, where the provider has said no and will say no again.
    retry: bool = True

    @property
    def status_word(self) -> str:
        if self.suppressed:
            return "suppressed"
        return "sent" if self.ok else "failed"


class EmailProvider(ABC):
    """What every provider implements."""

    name: str = "abstract"

    @abstractmethod
    def send(self, message: EmailMessage) -> SendResult:
        """Deliver one message. Must not raise for an ordinary failure."""

    def send_many(self, messages: list[EmailMessage]) -> list[SendResult]:
        """One at a time by default.

        Deliberately not a batch API call. Batch endpoints fail as a unit, and
        a digest run that loses forty messages because one address was
        malformed is worse than forty requests that take a few seconds longer.
        A provider with a batch endpoint worth using can override this.
        """
        return [self.send(message) for message in messages]

    def verify(self) -> SendResult:
        """Check the configuration without sending anything.

        What the admin portal's "test email settings" button calls.
        """
        return SendResult(ok=True, provider=self.name)
