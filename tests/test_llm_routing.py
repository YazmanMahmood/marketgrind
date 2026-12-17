"""Two models, and the rules about which one answers what.

The product runs on Groq for everything per-article and Gemini for the two
judgement calls. Four properties matter and none of them are obvious from
reading either client:

**Nothing breaks without a Gemini key.** A deployment that has not set one
gets Groq for those tasks too. Slightly less capable, not broken.

**An empty reply is a failure, not an empty answer.** Gemini 3.x spends
tokens thinking before it answers and they come out of the same budget. The
same trap on Groq's reasoning model once produced an empty response and a
false report that the API key was broken. A result that says `ok` with no
text would be recorded as a successful call that said nothing.

**The cache is scoped to one tenant.** It holds analysis of a business's own
description of itself. A key collision across tenants would be the one place
in the application where that could reach another company's screen.

**No key ever reaches a log line, a result or an error.** Checked here rather
than trusted, because the one place it would surface is a crash report.
"""

from __future__ import annotations

import datetime as dt
import time

import pytest

from app.analysis import llm
from app.analysis.gemini_client import GeminiClient, GeminiNotConfigured, _fill_from
from app.analysis.groq_client import LlmResult
from app.models.enums import LlmPurpose


def _result() -> LlmResult:
    return LlmResult(
        purpose=LlmPurpose.ANALYSIS,
        model="gemini-test",
        started_at=dt.datetime.now(dt.UTC),
    )


# -- routing -----------------------------------------------------------------


def _tier(monkeypatch, tier: str) -> None:
    """Settings with GEMINI_TIER set, seen by the router alone."""
    from app.config import get_settings

    base = get_settings()
    monkeypatch.setattr(llm, "get_settings", lambda: base.model_copy(update={"gemini_tier": tier}))


def test_the_judgement_tasks_go_to_gemini_on_the_paid_tier(monkeypatch) -> None:
    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: True))
    _tier(monkeypatch, "paid")

    for task in sorted(llm.DEEP_TASKS):
        assert isinstance(llm.client_for(task), GeminiClient), task


def test_on_the_free_tier_a_readers_business_data_stays_on_groq(monkeypatch) -> None:
    """On the unpaid tier Google may use prompts and outputs to improve its
    products, and human reviewers may read them. A business's description
    of itself, its question, its watchlist and its cost bands are not ours
    to hand over on those terms -- so with a Gemini key set and the tier
    left at its default, every task carrying them is answered by Groq."""
    from app.analysis.groq_client import GroqClient

    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: True))
    _tier(monkeypatch, "free")

    for task in (
        "business_profile",
        "assistant_answer",
        "competitor_discovery",
        "competitor_classification",
        "competitive_analysis",
        "market_analysis",
    ):
        assert task in llm.BUSINESS_DATA_TASKS, task
        assert isinstance(llm.client_for(task), GroqClient), task
        assert llm.provider_for(task) == "groq"

    # The one deep task whose prompt holds nothing of the reader's.
    assert isinstance(llm.client_for("social_intelligence"), GeminiClient)
    assert llm.provider_for("social_intelligence") == "gemini"


def test_the_default_tier_is_free() -> None:
    """A deployment has to say it pays before a profile goes anywhere."""
    from app.config import Settings

    assert Settings.model_fields["gemini_tier"].default == "free"


def test_every_deep_task_is_classified_for_the_free_tier() -> None:
    """A new deep task that nobody put on either side of the line would
    quietly be allowed through. Each one must be named as business data or
    be one whose prompt provably carries none -- today, only the social
    analysis, which reads no profile field."""
    import pathlib

    public = llm.DEEP_TASKS - llm.BUSINESS_DATA_TASKS
    assert public == {"social_intelligence"}
    source = pathlib.Path("app/social/analyse.py").read_text(encoding="utf-8")
    assert "profile." not in source.replace("post.profile.", "")
    for task in llm.DEEP_TASKS:
        assert task in llm.ROUTING_REASONS, task


def test_the_rate_limit_rescue_has_one_caller_and_it_is_per_article() -> None:
    """The rescue sends a Groq-refused prompt to Gemini without the tier
    check. That is safe only while its one caller is article analysis,
    whose prompt is published text. A second caller must go through
    `gemini_allowed` instead."""
    import pathlib

    callers = [
        path for path in pathlib.Path("app").rglob("*.py")
        if path.name != "llm.py" and "rescue_rate_limited(" in path.read_text(encoding="utf-8")
    ]
    assert [c.as_posix() for c in callers] == ["app/analysis/pipeline.py"]


def test_the_admin_page_is_told_the_tier_and_the_routing(monkeypatch) -> None:
    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: True))
    _tier(monkeypatch, "free")

    described = llm.describe()
    assert described["gemini"]["tier"] == "free"
    by_task = {row["task"]: row for row in described["routing"]}
    assert by_task["business_profile"]["provider"] == "groq"
    assert by_task["business_profile"]["business_data"] is True
    assert by_task["social_intelligence"]["provider"] == "gemini"
    assert all(row["reason"] for row in described["routing"])


def test_everything_per_article_stays_on_groq(monkeypatch) -> None:
    """The collector processes a hundred articles in a run. Latency per
    article is the whole cost, and the faster model is the right one.

    `competitor_development` is the one worth naming. Reading what a company
    did out of a story is structured extraction from evidence already in
    front of the model, which §8 puts on Groq -- even though deciding
    whether that company is a competitor at all goes to Gemini.
    """
    from app.analysis.groq_client import GroqClient

    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: True))

    for task in ("analysis", "translation", "relevance", "competitor_development", ""):
        assert isinstance(llm.client_for(task), GroqClient), task


def test_every_deep_task_is_one_something_actually_calls() -> None:
    """A task name routed to Gemini with no caller is a claim the product
    does not support.

    §8 names seven kinds of work for Gemini. Two -- social media
    intelligence, market research -- have no code yet and are documented
    in a comment rather than listed, so that this stays true.
    """
    import pathlib

    source = " ".join(
        path.read_text(encoding="utf-8")
        for path in pathlib.Path("app").rglob("*.py")
        if path.name != "llm.py"
    )
    for task in llm.DEEP_TASKS:
        assert f'"{task}"' in source, (
            f"{task!r} is routed to Gemini but nothing calls it. Remove it "
            "from DEEP_TASKS until the feature exists."
        )


def test_without_a_gemini_key_everything_uses_groq(monkeypatch) -> None:
    """A deployment that has not set one is slightly less capable, not
    broken. This is the default state of a fresh checkout."""
    from app.analysis.groq_client import GroqClient

    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: False))
    _tier(monkeypatch, "paid")

    for task in ("business_profile", "competitor_classification", "analysis"):
        assert isinstance(llm.client_for(task), GroqClient), task


def test_a_gemini_failure_falls_back_to_groq(monkeypatch) -> None:
    """A judgement that cannot be made because one provider is down is worse
    than one made by the faster model. Both calls are logged, so the admin
    page shows the fallback rather than hiding it."""
    from app.analysis.groq_client import GroqClient

    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: True))
    _tier(monkeypatch, "paid")
    monkeypatch.setattr(GroqClient, "configured", property(lambda self: True))

    failed = _result()
    failed.error = "HTTP 503"
    monkeypatch.setattr(GeminiClient, "complete", lambda self, *a, **k: failed)

    rescued = _result()
    rescued.ok = True
    rescued.model = "groq-test"
    rescued.data = {"ok": True}
    monkeypatch.setattr(GroqClient, "complete", lambda self, *a, **k: rescued)

    out = llm.complete("business_profile", "sys", "user", LlmPurpose.ANALYSIS)
    assert out.ok
    assert out.model == "groq-test"

    # "Both calls are logged" was the promise above, and for a year the
    # callers added `to_log()` of the answer alone -- so the admin page
    # showed a Groq that answered and a Gemini that never failed. The
    # answer now carries the attempt it replaced, and `log_rows` is what
    # a caller adds.
    assert out.preceded_by is failed
    rows = out.log_rows()
    assert [row.model for row in rows] == [failed.model, "groq-test"]
    assert rows[0].ok is False and rows[1].ok is True


def test_a_groq_rate_limit_is_answered_by_gemini(monkeypatch) -> None:
    """Groq's free tier allows 8,000 tokens a minute; a pass of 170
    articles analysed at two a minute. The same question goes to Gemini
    when Groq answers 429, and the refused attempt rides along to the log."""
    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: True))
    rescued = _result()
    rescued.ok = True
    rescued.model = "gemini-test"
    rescued.data = {"relevant": True}
    monkeypatch.setattr(GeminiClient, "complete", lambda self, *a, **k: rescued)

    refused = _result()
    refused.rate_limited = True
    refused.error = "rate limited"
    out = llm.rescue_rate_limited(refused, "sys", "user", LlmPurpose.ANALYSIS)
    assert out is rescued
    assert out.preceded_by is refused
    assert [row.model for row in out.log_rows()] == [refused.model, "gemini-test"]

    # Any other failure is not Gemini's to fix.
    garbled = _result()
    garbled.invalid_json = True
    assert llm.rescue_rate_limited(garbled, "sys", "user", LlmPurpose.ANALYSIS) is garbled

    # And a good answer is left alone.
    fine = _result()
    fine.ok = True
    assert llm.rescue_rate_limited(fine, "sys", "user", LlmPurpose.ANALYSIS) is fine


def test_without_a_gemini_key_a_rate_limit_stays_a_rate_limit(monkeypatch) -> None:
    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: False))
    refused = _result()
    refused.rate_limited = True
    assert llm.rescue_rate_limited(refused, "sys", "user", LlmPurpose.ANALYSIS) is refused


def test_a_direct_answer_logs_one_row() -> None:
    result = _result()
    result.ok = True
    assert len(result.log_rows()) == 1


def test_a_groq_failure_is_not_retried_on_groq(monkeypatch) -> None:
    """There is nothing to fall back to. Retrying the same provider in the
    same breath doubles the latency of a failure for no benefit."""
    from app.analysis.groq_client import GroqClient

    monkeypatch.setattr(GeminiClient, "configured", property(lambda self: False))

    calls = {"n": 0}

    def once(self, *args, **kwargs):
        calls["n"] += 1
        out = _result()
        out.error = "HTTP 500"
        return out

    monkeypatch.setattr(GroqClient, "complete", once)
    monkeypatch.setattr(GroqClient, "configured", property(lambda self: True))

    llm.complete("business_profile", "sys", "user", LlmPurpose.ANALYSIS)
    assert calls["n"] == 1


# -- reading a reply ---------------------------------------------------------


def test_a_reply_spent_entirely_on_thinking_is_a_failure() -> None:
    """Gemini 3.x reasons before it answers out of the same budget. The same
    trap on Groq's reasoning model once produced a false report that the key
    was broken: 32 tokens, 96 spent thinking, nothing left to say."""
    out = _result()
    _fill_from(
        out,
        {
            "candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}],
            "usageMetadata": {"totalTokenCount": 140, "thoughtsTokenCount": 139},
        },
        True,
    )

    assert not out.ok
    assert "thinking" in (out.error or ""), out.error
    assert out.total_tokens == 140


def test_a_floor_on_the_output_budget_keeps_room_for_an_answer() -> None:
    from app.analysis.gemini_client import MIN_OUTPUT_TOKENS

    assert MIN_OUTPUT_TOKENS >= 256


def test_a_reply_that_is_not_json_is_recorded_as_such() -> None:
    """`invalid_json` is a column on the call log, and the admin page counts
    it separately from a network failure because the fix is different."""
    out = _result()
    _fill_from(
        out,
        {"candidates": [{"content": {"parts": [{"text": "Sorry, I cannot."}]}}]},
        True,
    )

    assert not out.ok
    assert out.invalid_json
    assert out.raw_response, "the reply is kept so the prompt can be fixed"


def test_json_wrapped_in_a_markdown_fence_is_still_json() -> None:
    out = _result()
    _fill_from(
        out,
        {"candidates": [{"content": {"parts": [{"text": '```json\n{"ok": true}\n```'}]}}]},
        True,
    )

    assert out.ok and out.data == {"ok": True}


def test_prose_is_allowed_when_json_was_not_asked_for() -> None:
    out = _result()
    _fill_from(out, {"candidates": [{"content": {"parts": [{"text": "Hello."}]}}]}, False)

    assert out.ok and out.text == "Hello." and not out.invalid_json


def test_a_200_that_is_not_json_is_a_failed_call_not_a_crash(monkeypatch) -> None:
    """A proxy's HTML page, a reply cut off mid-stream. `response.json()`
    raised ValueError straight out of a function that promises never to
    raise, and the caller recorded nothing at all."""
    import httpx

    from app.analysis import pace

    pace.reset()

    def html_page(url, headers=None, json=None, timeout=None):
        return httpx.Response(
            200, content=b"<html><body>Gateway</body></html>",
            headers={"content-type": "text/html"}, request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("httpx.post", html_page)
    result = GeminiClient(api_key="k", max_retries=0).complete("s", "u", LlmPurpose.ANALYSIS)

    assert not result.ok
    assert "not a JSON object" in (result.error or "")
    assert result.raw_response, "the body is kept so the cause can be seen"
    assert result.http_status == 200


def test_a_missing_key_is_raised_rather_than_returned() -> None:
    """A deployment problem, not a call that failed. Returning it as a result
    would put a row in the call log describing a call nobody made."""
    client = GeminiClient(api_key="")
    assert not client.configured
    with pytest.raises(GeminiNotConfigured):
        client.complete("sys", "user", LlmPurpose.HEALTH_CHECK)


# -- the key never escapes ---------------------------------------------------


def test_the_key_goes_in_a_header_and_never_in_the_url(monkeypatch) -> None:
    """A query string is written to every proxy and access log between
    here and Google. The header is not. Checked on the request itself."""
    import httpx

    from app.analysis import gemini_client

    secret = "AIzaSyTESTKEYTESTKEYTESTKEY"
    seen: dict = {}

    def fake_post(url, **kwargs):
        seen["url"] = url
        seen.update(kwargs)
        raise httpx.ConnectError("stopped here")

    monkeypatch.setattr(gemini_client.httpx, "post", fake_post)
    client = GeminiClient(api_key=secret, model="m", max_retries=0, timeout=1)
    client.complete("sys", "user", LlmPurpose.HEALTH_CHECK)

    assert seen["url"].endswith("/models/m:generateContent")
    assert secret not in seen["url"]
    assert "key" not in (seen.get("params") or {})
    assert seen["headers"]["x-goog-api-key"] == secret


def test_the_key_is_not_in_the_result_of_a_failed_call() -> None:
    """The one place a secret surfaces is a crash report."""
    secret = "AIzaSyTESTKEYTESTKEYTESTKEY"
    client = GeminiClient(api_key=secret, model="nope", max_retries=0, timeout=0.001)

    result = client.complete("sys", "user", LlmPurpose.HEALTH_CHECK)

    serialised = f"{result!r}{result.error}{result.raw_response}"
    assert secret not in serialised


def test_settings_offer_the_gemini_key_for_redaction() -> None:
    """`app/logging.py` redacts these from any line that carries one."""
    from app.config import Settings

    settings = Settings(
        secret_key="x" * 40,
        groq_api_key="g" * 40,
        gemini_api_key="AIza" + "z" * 36,
        email_api_key="e" * 40,
    )
    assert "AIza" + "z" * 36 in settings.secret_values()


def test_the_key_is_never_in_the_repr_of_settings() -> None:
    from app.config import Settings

    settings = Settings(gemini_api_key="AIza" + "z" * 36)
    assert "AIza" not in repr(settings)
    assert "AIza" not in str(settings.gemini_api_key)


# -- not asking twice --------------------------------------------------------


def test_a_prompt_key_depends_on_every_part_of_the_question() -> None:
    first = llm.prompt_key("business_profile", "a cement trader in Lahore")
    same = llm.prompt_key("business_profile", "a cement trader in Lahore")
    other_text = llm.prompt_key("business_profile", "a cement trader in Karachi")
    other_task = llm.prompt_key("competitor_classification", "a cement trader in Lahore")

    assert first == same
    assert first != other_text
    assert first != other_task


def test_a_prompt_key_does_not_contain_the_prompt() -> None:
    """A prompt carries a business's own description of itself. There is no
    reason for a cache table to hold a second copy of it."""
    key = llm.prompt_key("business_profile", "Hussain Traders, Lahore, cement")

    assert "Hussain" not in key
    assert len(key) == 64 and all(ch in "0123456789abcdef" for ch in key)


def test_the_cache_is_keyed_on_the_tenant() -> None:
    """A collision across tenants would be the one place in the application
    where one business's analysis could reach another's screen."""
    from app.models.monitoring import LlmCache

    index = next(
        item for item in LlmCache.__table__.indexes if item.name == "uq_llm_cache_question"
    )
    assert [column.name for column in index.columns] == ["user_id", "task", "prompt_key"]
    assert index.unique


def test_a_cached_row_dies_with_its_user() -> None:
    """Deleting an account must not leave analysis of its business behind."""
    from app.models.monitoring import LlmCache

    foreign_key = next(iter(LlmCache.__table__.c.user_id.foreign_keys))
    assert foreign_key.ondelete == "CASCADE"


def test_an_answer_goes_stale() -> None:
    """A judgement about a market six months out of date is worse than no
    judgement, because it does not look out of date."""
    assert dt.timedelta(days=1) <= llm.CACHE_TTL <= dt.timedelta(days=90)


class _RacedSession:
    """A session in which another request stored the same answer first.

    The first lookup misses, the commit is refused by the unique index, and
    the second lookup finds the other request's row.
    """

    def __init__(self, winner) -> None:
        self.winner = winner
        self.lookups = 0
        self.rolled_back = False

    def scalars(self, statement):
        self.lookups += 1
        row = None if self.lookups == 1 else self.winner

        class First:
            def first(self):
                return row

        return First()

    def add(self, row) -> None:
        return None

    def commit(self) -> None:
        from sqlalchemy.exc import IntegrityError

        raise IntegrityError("INSERT INTO llm_cache", {}, Exception("duplicate key"))

    def rollback(self) -> None:
        self.rolled_back = True


def test_two_identical_questions_at_once_share_one_answer() -> None:
    """A double-click on "build my profile". Both requests miss the cache,
    both ask the model, and the unique index refuses the second insert. That
    used to be a 500 on the second click; it is now the other request's
    answer, which is as good as the one we paid for."""
    import json

    from app.models.monitoring import LlmCache

    winner = LlmCache(
        user_id=7, task="business_profile", prompt_key="k",
        payload=json.dumps({"from": "the other request"}), model="m",
        expires_at=dt.datetime.now(dt.UTC) + dt.timedelta(days=1),
    )
    db = _RacedSession(winner)

    ours = _result()
    ours.ok = True
    ours.data = {"from": "this request"}

    answer = llm.cached(db, 7, "business_profile", "k", lambda: ours)

    assert db.rolled_back, "the failed transaction has to be rolled back first"
    assert answer == {"from": "the other request"}


# -- pacing ------------------------------------------------------------------


def test_two_clients_built_separately_share_one_gate() -> None:
    """The bug this module was extracted to fix.

    `_Pace` used to live on the client instance, and almost every caller
    wrote `GroqClient()` at the point of use -- so each call got a fresh
    gate with a last-call time of zero and nothing ever waited. A gate that
    is not shared is not a gate.
    """
    from app.analysis import pace
    from app.analysis.groq_client import GroqClient

    pace.reset()
    first, second = GroqClient(api_key="x"), GroqClient(api_key="y")
    assert first._pace is second._pace


def test_each_provider_queues_on_its_own_gate() -> None:
    """Groq and Gemini have separate limits. Making one wait behind the
    other would spend latency to buy nothing."""
    from app.analysis import pace

    pace.reset()
    assert pace.for_provider("groq") is not pace.for_provider("gemini")
    assert pace.for_provider("groq") is pace.for_provider("groq")


def test_a_gates_interval_is_fixed_when_it_is_created() -> None:
    """Otherwise the spacing everyone gets depends on which caller built the
    gate first, which is not something a reader could predict."""
    from app.analysis import pace

    pace.reset()
    gate = pace.for_provider("groq", 0.5)
    assert pace.for_provider("groq", 99.0) is gate
    assert gate.min_interval == 0.5


def test_a_gate_actually_delays_the_second_caller() -> None:
    """The tolerance is not slack, it is `time.sleep`. On Windows it returns
    a few milliseconds early, so asserting the exact interval makes a test
    that fails on one platform and not the other. Proving the second caller
    waited most of the gap proves the gate works."""
    from app.analysis import pace

    gate = pace.Pace(0.1)
    started = time.monotonic()
    gate.wait()
    gate.wait()
    assert time.monotonic() - started >= 0.08


def test_a_zero_interval_gate_never_sleeps() -> None:
    """Disabling pacing has to be free, not merely fast."""
    from app.analysis import pace

    gate = pace.Pace(0)
    started = time.monotonic()
    for _ in range(100):
        gate.wait()
    assert time.monotonic() - started < 0.05


def test_gemini_waits_on_its_gate_before_calling(monkeypatch) -> None:
    """Gemini had retry backoff but no pacing at all, so a batch of
    classifications left together and collected a row of 429s."""
    from app.analysis import pace

    pace.reset()
    waited: list[str] = []

    real = pace.for_provider

    def recording(name, *args, **kwargs):
        waited.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(pace, "for_provider", recording)
    monkeypatch.setattr(
        "httpx.post", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network"))
    )

    client = GeminiClient(api_key="k", max_retries=0)
    try:
        client.complete("s", "u", LlmPurpose.ANALYSIS)
    except RuntimeError:
        pass

    assert "gemini" in waited


def test_gemini_is_told_how_hard_to_think(monkeypatch) -> None:
    """Thought comes out of the same budget as the reply. With no setting a
    1,200-token discovery call thought for 54 seconds and was cut off ten
    tokens into its JSON; the probe that found it is in the module
    docstring. Every request names a thinking level, so the budget is
    spent on the answer."""
    from app.analysis import gemini_client, pace

    pace.reset()
    sent: list[dict] = []

    def capture(url, headers=None, json=None, timeout=None):
        sent.append(json)
        raise RuntimeError("no network")

    monkeypatch.setattr("httpx.post", capture)
    client = GeminiClient(api_key="k", max_retries=0)
    try:
        client.complete("s", "u", LlmPurpose.ANALYSIS, max_tokens=1200)
    except RuntimeError:
        pass

    config = sent[0]["generationConfig"]
    assert config["thinkingConfig"] == {"thinkingLevel": gemini_client.THINKING_LEVEL}
    assert config["maxOutputTokens"] == 1200
