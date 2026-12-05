"""The design system's single source of truth.

Colours live here, in Python, rather than only in the stylesheet, because two
things need them and only one of them can read CSS:

- the web pages, through custom properties in `app/static/css/marketgrind.css`
- the alert emails (Phase 6), which must have their colours written inline,
  because email clients strip stylesheets

A test asserts that every token here appears in the stylesheet with the same
value, so the two cannot drift apart silently.
"""

from app.design.tokens import (  # noqa: F401
    COLOURS,
    DARK_COLOURS,
    DIRECTION_TONE,
    SEMANTIC,
    URGENCY_TONE,
    css_variables,
    email_colour,
)
