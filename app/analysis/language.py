"""Working out what language an article is in, without adding a dependency.

Urdu is written in a Perso-Arabic script, so the test is not a language model
but a character count: what share of the letters here are in the Arabic
Unicode blocks? A Pakistani English report quoting one Urdu phrase is still
English; an Urdu report carrying an English brand name is still Urdu. A ratio
handles both cases and costs nothing.

The language declared for a source in sources.yaml is a starting assumption,
not the answer. Several Pakistani outlets publish both languages under one
feed, and Express News in particular returns Urdu headlines from a feed we
would otherwise treat as English.
"""

from __future__ import annotations

from app.models.enums import Language

#: The Unicode blocks Urdu uses. Arabic (0600-06FF) covers nearly all of it;
#: Arabic Supplement, Extended-A and the Presentation Forms cover the rest,
#: including the characters specific to Urdu such as ARABIC LETTER TEH MARBUTA
#: GOAL and the retroflex letters.
_ARABIC_RANGES: tuple[tuple[int, int], ...] = (
    (0x0600, 0x06FF),  # Arabic
    (0x0750, 0x077F),  # Arabic Supplement
    (0x08A0, 0x08FF),  # Arabic Extended-A
    (0xFB50, 0xFDFF),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF),  # Arabic Presentation Forms-B
)

#: Above this share of letters in Arabic script, call it Urdu. Set well below
#: half deliberately: an Urdu article about the economy is dense with Latin
#: numerals, English company names and acronyms (SBP, FBR, OGRA), so a genuine
#: Urdu piece often scores lower than instinct suggests.
URDU_THRESHOLD = 0.20

#: Below this many letters we are guessing, and a wrong guess sends an article
#: for a pointless translation. An empty or near-empty string is UNKNOWN.
MIN_LETTERS_FOR_CONFIDENCE = 12


def _is_arabic_script(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in _ARABIC_RANGES)


def arabic_ratio(text: str) -> float:
    """The share of alphabetic characters that are in Arabic script.

    Digits, punctuation and whitespace are excluded: they are the same in both
    languages and counting them would dilute the signal in exactly the
    articles we most care about, which are full of numbers.
    """
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for char in letters if _is_arabic_script(char)) / len(letters)


def count_letters(text: str) -> int:
    return sum(1 for char in text if char.isalpha())


def detect_language(text: str, declared: Language | None = None) -> Language:
    """Decide the language of a piece of text.

    `declared` is the source's configured language, used only when the text
    itself is too short to judge. Looking at the characters is always better
    evidence than what the configuration file says.
    """
    if count_letters(text) < MIN_LETTERS_FOR_CONFIDENCE:
        return declared or Language.UNKNOWN

    return Language.URDU if arabic_ratio(text) >= URDU_THRESHOLD else Language.ENGLISH


def needs_translation(language: Language) -> bool:
    """Whether this language has to go through translation before analysis.

    UNKNOWN does not: we would be translating from a language we failed to
    identify, which is not a request a translator can honour. It goes to
    analysis as-is and the model copes or marks it irrelevant.
    """
    return language == Language.URDU
