"""Turning messy real-world URLs and titles into stable keys.

De-duplication happens at three levels, cheapest first:

1. **URL** -- the same article fetched twice. Caught by url_hash, which is a
   hash of the canonical URL, so tracking parameters cannot defeat it.
2. **Content** -- the same article at a different URL, which happens when a
   site reorganises or syndicates. Caught by content_hash.
3. **Title** -- different outlets reporting the same event in near-identical
   words. This is not a duplicate: both articles are kept, but they are
   grouped into one story so the user gets one alert, not nine.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Parameters that identify a campaign or a referrer rather than the article.
# Two URLs differing only in these are the same page.
TRACKING_PARAMS = frozenset(
    {
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        "utm_id", "utm_name", "utm_reader", "utm_social", "utm_brand",
        "fbclid", "gclid", "dclid", "msclkid", "igshid", "mc_cid", "mc_eid",
        "ref", "referrer", "source", "src", "amp", "feature", "spm",
        "__twitter_impression", "_ga", "yclid", "wt_mc", "CMP", "ito",
    }
)

#: Words to drop when building a title key. They carry no identifying weight,
#: and leaving them in makes two reports of the same event look different
#: purely because one outlet wrote "the" and the other did not.
_STOPWORDS = frozenset(
    {
        "a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "with",
        "from", "as", "is", "are", "was", "were", "be", "been", "and", "or",
        "says", "say", "said", "after", "over", "amid", "into", "its", "it",
    }
)

_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE = re.compile(r"\s+")


def _stem(word: str) -> str:
    """Crude suffix stripping, so verb tense cannot split one story in two.

    Headlines inflect constantly -- "SBP raises rate" and "Rate raised by SBP"
    are the same event, and without this they produce different keys and become
    two alerts. A real stemmer (Porter, or a library) would be more accurate,
    but it is another dependency and more behaviour to reason about when a
    grouping looks wrong. These five rules handle the newspaper-headline cases.

    The length guards stop short words being destroyed: "gas" must not become
    "ga", and a word ending in "ss" like "business" is never cut.
    """
    if word.endswith("ing") and len(word) >= 6:
        word = word[:-3]
    elif word.endswith("ed") and len(word) >= 5:
        word = word[:-2]
    elif word.endswith("es") and len(word) >= 6:
        word = word[:-2]
    elif word.endswith("s") and not word.endswith("ss") and len(word) >= 4:
        word = word[:-1]

    # "price"/"prices" and "closure"/"closures" only agree once the bare "e"
    # goes too.
    if word.endswith("e") and len(word) >= 5:
        word = word[:-1]
    return word

#: Suffixes Pakistani outlets attach to company names inconsistently. "Lucky
#: Cement", "Lucky Cement Ltd" and "Lucky Cement Limited" must all match a
#: watchlist entry for "Lucky Cement".
_COMPANY_SUFFIXES = (
    "limited", "ltd", "pvt", "private", "plc", "inc", "incorporated",
    "corporation", "corp", "company", "co", "holdings", "group",
    "industries", "pakistan",
)


def canonical_url(url: str) -> str:
    """The form of a URL used to decide whether we already have this article.

    Lowercases the host, drops the fragment and tracking parameters, removes a
    default port and a trailing slash, and sorts what remains so that parameter
    order cannot create a false duplicate.

    Query parameters that are *not* tracking are kept: on several Pakistani
    news sites the article id lives in the query string, and stripping it would
    collapse every article on the site into one.
    """
    if not url:
        return ""

    url = url.strip()
    parts = urlsplit(url)

    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower()
    if not host:
        return url

    # Strip a default port; keep an unusual one, it is part of the address.
    if parts.port and not ((scheme == "https" and parts.port == 443) or
                           (scheme == "http" and parts.port == 80)):
        host = f"{host}:{parts.port}"

    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    kept = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=False)
        if key.lower() not in TRACKING_PARAMS
    ]
    query = urlencode(sorted(kept))

    return urlunsplit((scheme, host, path, query, ""))


def url_hash(url: str) -> str:
    """A stable 64-character key for a URL. Hashed rather than stored raw
    because some Pakistani portals produce URLs long enough to exceed a
    sensible index width."""
    return hashlib.sha256(canonical_url(url).encode("utf-8")).hexdigest()


def content_hash(text: str) -> str | None:
    """A fingerprint of an article body, for catching reposts at new URLs.

    Whitespace is collapsed first so that a reformatted copy of the same text
    still matches. Very short texts return None: a 30-character extraction
    failure would otherwise make every failed article look like a duplicate of
    every other.
    """
    if not text:
        return None
    normalized = _WHITESPACE.sub(" ", text).strip().lower()
    if len(normalized) < 100:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def title_key(title: str) -> str:
    """A normalised form of a headline, for grouping coverage into one story.

    Lowercases, strips accents and punctuation, removes stopwords, and sorts
    the remaining words. Sorting means "SBP raises policy rate to 22%" and
    "Policy rate raised to 22% by SBP" produce the same key -- which is exactly
    the case we need to catch, because that is how nine outlets report one
    decision.
    """
    if not title:
        return ""

    text = unicodedata.normalize("NFKD", title)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _PUNCTUATION.sub(" ", text.lower())
    words = [
        _stem(w)
        for w in _WHITESPACE.sub(" ", text).strip().split()
        if w not in _STOPWORDS
    ]
    return " ".join(sorted(words))[:300]


def title_similarity(a: str, b: str) -> float:
    """How much two headlines overlap, from 0.0 to 1.0.

    A plain Jaccard overlap of the significant words. Deliberately simple: it
    needs no model, is instant, and is easy to reason about when a grouping
    looks wrong. Phase 2 uses it as a second check after title_key.
    """
    words_a = set(title_key(a).split())
    words_b = set(title_key(b).split())
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


def normalize_company(name: str) -> str:
    """The form of a company name used for matching watchlists.

    Lowercases, strips punctuation and drops the corporate suffixes Pakistani
    outlets use inconsistently. "Lucky Cement Ltd." and "LUCKY CEMENT LIMITED"
    both become "lucky cement".

    A name that is *only* suffixes is returned unchanged rather than emptied,
    so that a company genuinely called "Pakistan Industries" does not normalise
    down to nothing and match everything.
    """
    if not name:
        return ""

    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _PUNCTUATION.sub(" ", text.lower())
    words = _WHITESPACE.sub(" ", text).strip().split()

    trimmed = list(words)
    while trimmed and trimmed[-1] in _COMPANY_SUFFIXES:
        trimmed.pop()

    return " ".join(trimmed or words)[:200]


def looks_like_same_story(title_a: str, title_b: str, threshold: float = 0.6) -> bool:
    """Would these two headlines be one story?

    Exact key match, or enough word overlap. The threshold is deliberately not
    aggressive: wrongly merging two different events is worse than showing two
    alerts, because a merged story hides one of them completely.
    """
    key_a, key_b = title_key(title_a), title_key(title_b)
    if key_a and key_a == key_b:
        return True
    return title_similarity(title_a, title_b) >= threshold


def escape_like(term: str) -> str:
    """A search term made literal for LIKE and ILIKE.

    `%` and `_` are wildcards there. A reader searching for "100%" means the
    characters, and an unescaped underscore matches any character, which
    makes "a_b_c_d" a pattern that scans the whole table for very little.
    Pass `escape="\\"` to the comparison alongside.
    """
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
