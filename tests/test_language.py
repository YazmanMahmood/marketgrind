"""Tests for language detection.

The Urdu samples here are real headlines, taken from the feeds that source
verification actually fetched on 4 December 2026. Made-up Urdu would not test
the thing that matters -- a genuine Urdu business headline is full of Latin
numerals and English acronyms, and that is exactly what a naive detector gets
wrong.
"""

from __future__ import annotations

from app.analysis.language import (
    URDU_THRESHOLD,
    arabic_ratio,
    detect_language,
    needs_translation,
)
from app.models.enums import Language

# From the Express News feed: "Government announces new petroleum product
# prices for the next 3 days".
URDU_FUEL_HEADLINE = "حکومت کا اگلے 3 روز کیلئے پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان"

# From the Hum News feed.
URDU_POLITICS_HEADLINE = "پاکستان کی ایران اور امریکا کو اسلام آباد میں دوبارہ مذاکرات کی دعوت"

# From the Express Tribune feed.
ENGLISH_HEADLINE = "Govt raises petrol price by Rs2, reduces diesel rate by Re1 for Dec5"


def test_an_urdu_headline_is_urdu() -> None:
    assert detect_language(URDU_FUEL_HEADLINE) == Language.URDU
    assert detect_language(URDU_POLITICS_HEADLINE) == Language.URDU


def test_an_english_headline_is_english() -> None:
    assert detect_language(ENGLISH_HEADLINE) == Language.ENGLISH


def test_digits_do_not_dilute_the_signal() -> None:
    """The Urdu headline above contains a Latin '3'. Counting digits as
    letters would pull the ratio down on precisely the articles we care most
    about, which are the ones full of numbers."""
    assert arabic_ratio("ڈالر 310.50 روپے 1,234 2026") == 1.0


def test_an_english_article_quoting_urdu_is_still_english() -> None:
    text = (
        "The State Bank of Pakistan kept the policy rate unchanged at 11 percent. "
        "The governor described the decision as a cautious one, saying inflation "
        "remained within the forecast range for the quarter. Analysts at several "
        "brokerages had expected a cut of 50 basis points. The statement used the "
        "phrase محتاط رویہ to describe the committee's stance."
    )
    assert detect_language(text) == Language.ENGLISH


def test_an_urdu_article_naming_english_institutions_is_still_urdu() -> None:
    """Urdu business copy is dense with English acronyms -- SBP, FBR, OGRA --
    so the threshold has to sit well below half."""
    text = (
        "اسٹیٹ بینک آف پاکستان SBP نے شرح سود 11 فیصد پر برقرار رکھی ہے۔ "
        "ایف بی آر FBR کے مطابق محصولات میں اضافہ ہوا ہے۔ OGRA نے پیٹرول کی "
        "قیمت میں 2 روپے فی لیٹر اضافے کا اعلان کیا۔"
    )
    assert detect_language(text) == Language.URDU
    assert arabic_ratio(text) >= URDU_THRESHOLD


def test_text_too_short_to_judge_falls_back_to_the_source_setting() -> None:
    assert detect_language("PSX", declared=Language.ENGLISH) == Language.ENGLISH
    assert detect_language("", declared=Language.URDU) == Language.URDU


def test_text_too_short_and_no_setting_is_unknown() -> None:
    assert detect_language("Rs2") == Language.UNKNOWN


def test_the_text_beats_the_configured_language() -> None:
    """Several Pakistani outlets publish both languages under one feed, so
    what the characters say wins over what sources.yaml says."""
    assert detect_language(URDU_FUEL_HEADLINE, declared=Language.ENGLISH) == Language.URDU


def test_only_urdu_is_sent_for_translation() -> None:
    assert needs_translation(Language.URDU)
    assert not needs_translation(Language.ENGLISH)
    # A language we failed to identify cannot sensibly be translated *from*.
    assert not needs_translation(Language.UNKNOWN)
