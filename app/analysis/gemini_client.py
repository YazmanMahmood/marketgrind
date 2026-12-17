"""The only place in the codebase that talks to Gemini.

A second model, for the two jobs where the extra capability earns its
latency: building a business profile out of what somebody wrote about their
company, and judging whether a company named in an article is really a
competitor. Both are one-off, user-triggered and reasoning-heavy. Everything
per-article stays on Groq, which is several times faster and is what the
collection pipeline needs.

Three decisions worth stating.

**Same result type as Groq.** `complete()` returns an `LlmResult`, so a
caller can be handed either client and the admin portal's call log keeps one
shape. A call that is never logged is a call the admin page cannot see, and
that was true before a second provider existed.

**HTTP rather than a SDK.** The surface we need is one POST. Adding
`google-genai` would pull a large dependency tree into a deployment that
already has `httpx`, for a single endpoint whose shape is stable.

**Thinking tokens are budgeted for.** Gemini 3.x spends tokens thinking
before it answers, and they come out of the same budget as the reply. The
same trap on Groq's reasoning model once produced an empty response and a
false report that the API key was broken: 32 tokens, 96 spent thinking,
nothing left to say. `MIN_OUTPUT_TOKENS` is the floor that stops it
happening again -- and it was not enough on its own. Competitor discovery
asked for 1,200 tokens and got back a JSON object cut off mid-word after
54 seconds: the model had thought its way through the budget and was
stopped at `MAX_TOKENS` ten tokens into the answer. Probed on 2026-12-09:
with no thinking setting a 300-token call finished `MAX_TOKENS` with 286
tokens of thought and 10 of reply; with `thinkingLevel: "low"` it finished
`STOP` in 64. `THINKING_LEVEL` is sent on every call for that reason. The
questions this product asks are extraction and classification over
evidence it supplies, not puzzles; a model that thinks less and answers
within the budget is the one that gets logged as a success.

The API key reaches this module from settings and is handed to the request as
a query parameter, which is what this API expects. It is never put in a log
line, an error message or a result object -- `app/logging.py` redacts it from
anything that slips through.
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

import httpx

from app.analysis import pace
from app.analysis.groq_client import LlmResult, extract_json
from app.config import get_settings
from app.logging import get_logger
from app.models.enums import LlmPurpose

log = get_logger("gemini")

API_BASE = "https://generativelanguage.googleapis.com/v1beta"

#: Waits between retries, in seconds.
_BACKOFF_SECONDS = (1.0, 4.0, 10.0)

#: A reply needs room for the thinking that precedes it. Below this the model
#: can spend its whole budget reasoning and return nothing, which reads as a
#: broken key rather than a budget that was too small.
MIN_OUTPUT_TOKENS = 512

#: How hard the model may think before answering. See the module docstring:
#: thought comes out of `maxOutputTokens`, and at the default level it ate
#: the whole budget on a routine extraction. "low" is what the API accepts
#: for this model family ("minimal" also answered; a numeric budget is the
#: 2.5-era spelling and worked too).
THINKING_LEVEL = "low"


class GeminiNotConfigured(RuntimeError):
    """No API key. Raised rather than returned: this is a deployment problem,
    not a call that failed, and it must not be recorded as one."""


class GeminiClient:
    """A thin, well-behaved wrapper over the Generative Language API.

    Deliberately *not* a singleton created at import time: importing this
    module must work on a machine with no API key, because the tests, the
    schema tooling and `--help` all import it.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        min_interval_seconds: float = pace.DEFAULT_MIN_INTERVAL_SECONDS,
    ) -> None:
        settings = get_settings()
        self.min_interval = min_interval_seconds
        self._api_key = (
            api_key if api_key is not None else settings.gemini_api_key.get_secret_value()
        )
        self.model = model or settings.gemini_model
        self.timeout = timeout if timeout is not None else settings.gemini_timeout_seconds
        self.max_retries = (
            max_retries if max_retries is not None else settings.gemini_max_retries
        )

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def _require_key(self) -> str:
        if not self.configured:
            raise GeminiNotConfigured(
                "GEMINI_API_KEY is not set. Put it in .env (the file is gitignored) "
                "and restart; see .env.example."
            )
        return self._api_key

    # -- the call ------------------------------------------------------------

    def complete(
        self,
        system: str,
        user: str,
        purpose: LlmPurpose,
        *,
        json_object: bool = True,
        temperature: float = 0.1,
        max_tokens: int = 1600,
        tools: list[dict[str, Any]] | None = None,
    ) -> LlmResult:
        """Make one request, retrying transient failures.

        Returns an LlmResult in every ordinary case, including failure. Only
        GeminiNotConfigured escapes, because a missing key is not something to
        retry or record -- it means the deployment is wrong.

        The signature matches `GroqClient.complete` on purpose, so the router
        in `app/analysis/llm.py` can hand a caller either one.
        """
        key = self._require_key()
        result = LlmResult(
            purpose=purpose,
            model=self.model,
            started_at=dt.datetime.now(dt.UTC),
        )

        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                # Low but not zero. Zero makes a model that has gone wrong go
                # wrong identically on every retry.
                "temperature": temperature,
                "maxOutputTokens": max(max_tokens, MIN_OUTPUT_TOKENS),
                "thinkingConfig": {"thinkingLevel": THINKING_LEVEL},
            },
        }
        # A grounded call cannot also ask for a JSON mime type: the API
        # rejects the pair. The JSON is still pulled out of the text below,
        # so a caller gets `data` either way.
        if json_object and not tools:
            body["generationConfig"]["responseMimeType"] = "application/json"
        if tools:
            body["tools"] = tools

        url = f"{API_BASE}/models/{self.model}:generateContent"
        started = time.monotonic()

        # Gemini had retry backoff but no pacing at all, so nothing stopped a
        # batch of competitor classifications leaving together and collecting
        # a row of 429s. The gate is shared by every client in this process
        # and is separate from Groq's: the two have their own limits, and
        # queueing behind each other would waste both.
        pace.for_provider("gemini", self.min_interval).wait()

        for attempt in range(self.max_retries + 1):
            result.retry_count = attempt
            try:
                # The key travels in a header, never in the URL. A query
                # string is written to every proxy and access log between
                # here and Google; a header is not.
                response = httpx.post(
                    url, headers={"x-goog-api-key": key}, json=body, timeout=self.timeout
                )
            except httpx.TimeoutException as exc:
                result.error = f"timeout after {self.timeout}s: {_brief(exc)}"
                result.attempts.append("timeout")
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break
            except httpx.HTTPError as exc:
                result.error = f"connection failed: {_brief(exc)}"
                result.attempts.append("connection")
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break

            result.http_status = response.status_code

            if response.status_code == 429:
                result.rate_limited = True
                # The body says which limit: requests a minute, a daily
                # cap, or a tool this tier does not have. Those call for
                # different responses, so the message is kept.
                result.error = f"rate limited: {_message_of(response)}"[:300]
                result.raw_response = response.text[:4000]
                result.attempts.append("429")
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break

            if response.status_code >= 400:
                result.error = f"HTTP {response.status_code}: {_message_of(response)}"
                result.attempts.append(f"HTTP {response.status_code}")
                result.raw_response = response.text[:4000]
                # 4xx other than 429 is our mistake -- a retired model id, a
                # bad key, a malformed request. Retrying cannot fix it and
                # only burns quota.
                if 400 <= response.status_code < 500:
                    break
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break

            result.attempts.append("200")
            # A 200 whose body is not the API's JSON -- a proxy's HTML page,
            # a reply cut off mid-stream -- used to raise ValueError straight
            # out of a function that promises never to raise, and the caller
            # recorded nothing at all. It is a failed call like any other.
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if not isinstance(payload, dict):
                result.error = "HTTP 200 but the body was not a JSON object"
                result.raw_response = response.text[:4000]
                break
            _fill_from(result, payload, json_object)
            break

        result.latency_ms = int((time.monotonic() - started) * 1000)

        if result.ok:
            log.info(
                "gemini ok",
                extra={
                    "model": self.model,
                    "purpose": str(purpose),
                    "latency_ms": result.latency_ms,
                    "tokens": result.total_tokens,
                },
            )
        else:
            log.warning(
                "gemini failed",
                extra={
                    "model": self.model,
                    "purpose": str(purpose),
                    "error": result.error,
                    "attempts": ",".join(result.attempts),
                },
            )
        return result


def _fill_from(result: LlmResult, payload: dict[str, Any], json_object: bool) -> None:
    """Read one successful response into the result.

    An empty `parts` is treated as a failure rather than an empty answer. It
    means the model stopped -- usually on the output budget, with the whole
    budget spent thinking -- and a caller that saw `ok=True` with no text
    would record a successful call that said nothing.
    """
    usage = payload.get("usageMetadata") or {}
    result.prompt_tokens = usage.get("promptTokenCount")
    result.completion_tokens = usage.get("candidatesTokenCount")
    result.total_tokens = usage.get("totalTokenCount")

    candidates = payload.get("candidates") or []
    if not candidates:
        result.error = "no candidates in response"
        result.raw_response = str(payload)[:4000]
        return

    first = candidates[0]
    parts = (first.get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts).strip()

    if not text:
        reason = first.get("finishReason", "unknown")
        thinking = usage.get("thoughtsTokenCount")
        result.error = (
            f"empty reply (finishReason={reason}"
            + (f", {thinking} tokens spent thinking" if thinking else "")
            + ")"
        )
        result.raw_response = str(payload)[:4000]
        return

    result.text = text
    result.ok = True

    # What a grounded reply actually looked at. Kept as (title, uri) pairs
    # so a caller can say "this came from a search result" rather than
    # "the model remembered it", which is the whole difference.
    grounding = first.get("groundingMetadata") or {}
    for chunk in grounding.get("groundingChunks") or []:
        web = chunk.get("web") or {}
        if web.get("uri"):
            result.sources.append({"title": str(web.get("title") or ""), "uri": str(web["uri"])})
    # The Search Suggestions block and the queries, exactly as returned.
    # The terms ask for the block to be displayed with grounded results,
    # unmodified; it is passed through to whoever shows the answer.
    entry = grounding.get("searchEntryPoint") or {}
    rendered = entry.get("renderedContent")
    if isinstance(rendered, str) and rendered.strip():
        result.search_entry_point = rendered
    result.search_queries = [
        str(q) for q in (grounding.get("webSearchQueries") or []) if isinstance(q, str)
    ]

    if json_object:
        parsed = extract_json(text)
        if parsed is None:
            result.invalid_json = True
            result.ok = False
            result.error = "reply was not valid JSON"
            result.raw_response = text[:4000]
        else:
            result.data = parsed


def _message_of(response: httpx.Response) -> str:
    """The human half of a Google error body, without the key in it."""
    try:
        return str((response.json().get("error") or {}).get("message", ""))[:300]
    except ValueError:
        return response.text[:300]


def _backoff(attempt: int) -> float:
    return _BACKOFF_SECONDS[min(attempt, len(_BACKOFF_SECONDS) - 1)]


def _brief(exc: Exception) -> str:
    return str(exc)[:300] or type(exc).__name__
