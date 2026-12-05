"""Email delivery, behind one swappable interface.

    from app.email import EmailMessage, get_provider
    result = get_provider().send(message)

Which provider that is comes from the EMAIL_PROVIDER setting. `console` is
the default, so a development machine cannot email a real person by mistake.
"""

from app.email.base import (  # noqa: F401
    EmailError,
    EmailMessage,
    EmailProvider,
    SendResult,
)
from app.email.providers import (  # noqa: F401
    PROVIDERS,
    BrevoProvider,
    ConsoleProvider,
    ResendProvider,
    get_provider,
)
