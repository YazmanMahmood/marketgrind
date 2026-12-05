"""Design tokens: the colours, and what each one means.

Two rules shape this palette.

**Brand colour carries no meaning.** The teal is for the masthead, links and
the primary button, and nowhere else. Every colour that tells a reader
something -- how urgent this is, whether a cost went up -- comes from the
semantic scale below. A brand colour that also means "fine" makes the whole
page harder to read at a glance, and glancing is what this product is for.

**Up is not good.** For a business watching its costs, a price going up is
bad news and a price coming down is good news, which is the opposite of how
these colours are used on a stock chart. DIRECTION_TONE encodes that once, so
no template has to decide it again.
"""

from __future__ import annotations

#: The light palette. Names describe the role, not the colour, so that
#: changing a hue does not mean renaming it everywhere.
COLOURS: dict[str, str] = {
    # -- surfaces ----------------------------------------------------------
    "canvas": "#f6f7f9",          # the page behind everything
    "surface": "#ffffff",         # cards, panels
    "surface-sunken": "#eef0f3",  # wells, table headers
    "border": "#dfe3e8",
    "border-strong": "#c3c9d1",
    # -- text --------------------------------------------------------------
    "text": "#161b22",
    "text-muted": "#5b6672",
    "text-subtle": "#8b95a1",
    "text-inverse": "#ffffff",
    # -- brand -------------------------------------------------------------
    # Deep teal: financial and sober rather than governmental. Deliberately
    # not the flag green, which would read as an official publication.
    "brand": "#0f5f58",
    "brand-hover": "#0b4a45",
    "brand-subtle": "#e3f1ef",
    "brand-text": "#0b4a45",
    # -- semantic ----------------------------------------------------------
    "danger": "#b4232a",
    "danger-subtle": "#fdeceb",
    "danger-text": "#8c1b21",
    "warning": "#a96100",
    "warning-subtle": "#fdf2e2",
    "warning-text": "#7d4800",
    "success": "#186e3d",
    "success-subtle": "#e7f4ec",
    "success-text": "#115230",
    "info": "#1f5fa9",
    "info-subtle": "#e9f1fb",
    "info-text": "#174a85",
    "focus": "#2563eb",
}

#: The dark palette. Not an inversion: inverted light colours look muddy and
#: lose their meaning. These are chosen for a dark surface, with the semantic
#: hues lifted so they stay legible against it.
DARK_COLOURS: dict[str, str] = {
    "canvas": "#0d1117",
    "surface": "#161b22",
    "surface-sunken": "#1f252e",
    "border": "#2b323c",
    "border-strong": "#3d4653",
    "text": "#e6edf3",
    "text-muted": "#9aa6b2",
    "text-subtle": "#6e7a87",
    "text-inverse": "#0d1117",
    "brand": "#3fbfaf",
    "brand-hover": "#5ed3c4",
    "brand-subtle": "#13302e",
    "brand-text": "#7fded1",
    "danger": "#f07a7a",
    "danger-subtle": "#2c1517",
    "danger-text": "#ffb4b4",
    "warning": "#e0a35c",
    "warning-subtle": "#2a1f10",
    "warning-text": "#f3c893",
    "success": "#5cc47f",
    "success-subtle": "#13271a",
    "success-text": "#95dcad",
    "info": "#6fa8e8",
    "info-subtle": "#141f2e",
    "info-text": "#a6cbf5",
    "focus": "#6ea8ff",
}

#: The four tones a component can take, beyond plain. Templates name a tone;
#: they never name a colour.
SEMANTIC: tuple[str, ...] = ("danger", "warning", "success", "info")

#: How urgent an article is, as a tone. HIGH gets danger because a
#: high-urgency alert is something that changes costs within days -- it is
#: not a celebration.
URGENCY_TONE: dict[str, str] = {
    "high": "danger",
    "medium": "warning",
    "low": "plain",
}

#: Which way a number moved, as a tone -- from the reader's point of view.
#: A business watching its costs does not want prices going up.
DIRECTION_TONE: dict[str, str] = {
    "up": "danger",
    "down": "success",
    "unchanged": "plain",
}

#: Sentiment as the model reports it, which is about the news rather than
#: about costs, so it reads the ordinary way round.
SENTIMENT_TONE: dict[str, str] = {
    "positive": "success",
    "negative": "danger",
    "neutral": "plain",
}

#: How much to trust a cost estimate, as a tone. Note that this is not a
#: good-news scale: a high-confidence estimate of a large extra cost is bad
#: news we are sure about. So HIGH is info rather than success, and LOW is
#: warning -- it is warning the reader about the figure, not about the news.
CONFIDENCE_TONE: dict[str, str] = {
    "high": "info",
    "medium": "plain",
    "low": "warning",
}


def css_variables(dark: bool = False) -> str:
    """The palette as CSS custom property declarations.

    Used by the test that keeps `marketgrind.css` honest, and available if a
    page ever needs to inline the tokens.
    """
    palette = DARK_COLOURS if dark else COLOURS
    return "\n".join(f"  --c-{name}: {value};" for name, value in sorted(palette.items()))


def email_colour(name: str) -> str:
    """A token as a literal hex value, for inlining in an email.

    Emails always use the light palette. A dark-mode email is possible in a
    handful of clients and broken in the rest, and an alert that is unreadable
    in Outlook is worse than one that is merely plain.
    """
    try:
        return COLOURS[name]
    except KeyError as exc:
        raise KeyError(
            f"unknown colour token {name!r}. Add it to COLOURS and to "
            "app/static/css/marketgrind.css, which the token test keeps in step."
        ) from exc


def tone_for_urgency(urgency: str | None) -> str:
    return URGENCY_TONE.get((urgency or "").lower(), "plain")


def tone_for_direction(direction: str | None) -> str:
    return DIRECTION_TONE.get((direction or "").lower(), "plain")


def tone_for_sentiment(sentiment: str | None) -> str:
    return SENTIMENT_TONE.get((sentiment or "").lower(), "plain")


def tone_for_confidence(confidence: str | None) -> str:
    return CONFIDENCE_TONE.get((confidence or "").lower(), "plain")
