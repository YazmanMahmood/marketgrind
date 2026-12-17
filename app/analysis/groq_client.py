"""The only place in the codebase that talks to Groq.

Everything here is built around one awkward fact: a language model is an
unreliable network service that also sometimes answers the wrong question.
Both failure modes have to be survivable, and both have to be *countable* --
the admin portal is required to show real numbers for request volume, rate
limiting and latency, and the only way to do that honestly is for every single
call to produce a row.

So `complete()` never raises for an ordinary failure. It returns an LlmResult
describing what happened, and the caller writes that result to `llm_call_log`
whether the call worked or not. A call that is never logged is a call the
admin page cannot see.

The API key reaches this module as a SecretStr and is handed straight to the
SDK. It is never put in a log line, an error message or a result object.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from app.analysis import pace
from app.config import get_settings
from app.logging import get_logger
from app.models.enums import LlmPurpose
from app.models.monitoring import LlmCallLog

log = get_logger("groq")

#: Waits between retries, in seconds. Short, then longer: a 429 on Groq's free
#: tier usually clears in a second or two, and a worker that sleeps for a
#: minute holds up every other article in the batch.
_BACKOFF_SECONDS = (1.0, 4.0, 10.0)

#: A floor on the gap between consecutive calls from this process. Not a rate
#: limiter -- Groq's own limits are the real constraint and we discover them
#: from the 429s we log -- just enough to stop a batch of forty articles
#: arriving as forty simultaneous requests. Re-exported from `pace`, which
#: owns the gate itself.
DEFAULT_MIN_INTERVAL_SECONDS = pace.DEFAULT_MIN_INTERVAL_SECONDS

#: Models wrap JSON in a markdown fence often enough to be worth handling,
#: instructions notwithstanding.
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


#: How long the fallback model stands in after a daily limit, before the
#: primary is tried again. Groq's day resets within this.
FALLBACK_HOURS = 8


class GroqNotConfigured(RuntimeError):
    """No API key. Raised rather than returned: this is a deployment problem,
    not a call that failed, and it must not be recorded as one."""


@dataclass
class LlmResult:
    """What happened on one call to Groq. One of these becomes one log row."""

    purpose: LlmPurpose
    model: str
    started_at: dt.datetime
    ok: bool = False
    text: str | None = None
    data: dict[str, Any] | None = None
    latency_ms: int | None = None
    http_status: int | None = None
    rate_limited: bool = False
    invalid_json: bool = False
    retry_count: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    error: str | None = None
    raw_response: str | None = None
    attempts: list[str] = field(default_factory=list)
    #: What a grounded reply searched and cited: one {"title", "uri"} per
    #: source Gemini's Google Search tool returned. Empty for an ordinary
    #: call, and always empty from Groq, which has no such tool.
    sources: list[dict[str, str]] = field(default_factory=list)
    #: Google's Search Suggestions for a grounded reply: the HTML block
    #: Gemini returns as `searchEntryPoint.renderedContent`, which the
    #: terms require to be shown with the result, unmodified. None for an
    #: ordinary call and always None from Groq.
    search_entry_point: str | None = None
    #: The queries the search tool ran, for the log and the panel.
    search_queries: list[str] = field(default_factory=list)
    #: The attempt this answer replaced, when `llm.complete` fell back from
    #: one provider to another. Kept so the failure reaches `llm_call_log`
    #: too: the admin page is meant to show the fallback happening, and a
    #: log that held only the Groq answer showed a Gemini that never failed.
    preceded_by: "LlmResult | None" = None

    def log_rows(self, article_id: int | None = None) -> list[LlmCallLog]:
        """Every call behind this answer, oldest first. What a caller adds
        to the session, so a fallback cannot hide the failure before it."""
        rows: list[LlmCallLog] = []
        if self.preceded_by is not None:
            rows.extend(self.preceded_by.log_rows(article_id))
        rows.append(self.to_log(article_id))
        return rows

    def to_log(self, article_id: int | None = None) -> LlmCallLog:
        """The database row for this call.

        `raw_response` is kept only on failure. On success it would be a large
        amount of storage holding text we have already parsed into columns;
        on failure it is the only way to find out what the model actually said
        and fix the prompt.
        """
        return LlmCallLog(
            article_id=article_id,
            purpose=self.purpose,
            model=self.model,
            started_at=self.started_at,
            latency_ms=self.latency_ms,
            ok=self.ok,
            http_status=self.http_status,
            rate_limited=self.rate_limited,
            invalid_json=self.invalid_json,
            retry_count=self.retry_count,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            total_tokens=self.total_tokens,
            error=self.error[:2000] if self.error else None,
            raw_response=None if self.ok else (self.raw_response or None),
        )


def extract_json(text: str) -> dict[str, Any] | None:
    """Get a JSON object out of a model's reply.

    Tries, in order: the text as-is; the contents of a markdown fence; and the
    span from the first `{` to the last `}`. That last one rescues a reply with
    a sentence of commentary in front of the JSON, which is a common failure
    and a cheap one to recover from.
    """
    if not text:
        return None

    for candidate in _json_candidates(text):
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _json_candidates(text: str) -> list[str]:
    candidates = [text.strip()]

    fenced = _FENCE.match(text)
    if fenced:
        candidates.append(fenced.group(1))

    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    return candidates


class GroqClient:
    """A thin, well-behaved wrapper over the official SDK.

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
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key if api_key is not None else settings.groq_api_key.get_secret_value()
        self.model = model or settings.groq_model
        self.primary_model = self.model
        fallback = (settings.groq_fallback_model or "").strip()
        self.fallback_model = fallback if fallback and fallback != self.model else None
        self.timeout = timeout if timeout is not None else settings.groq_timeout_seconds
        # Our own retry loop, not the SDK's: the SDK cannot tell us how many
        # attempts it made, and that count is one of the numbers the admin
        # page is required to show.
        self.max_retries = max_retries if max_retries is not None else settings.groq_max_retries
        # Process-wide, not per-instance. Most callers build a client at the
        # point of use, so a gate stored on the instance gave each call its
        # own and paced nothing. See app/analysis/pace.py.
        self._pace = pace.for_provider("groq", min_interval_seconds)
        self._client: Any = None
        # When the fallback model took over, and until when. The switch used
        # to be for the life of the client, which for the shared worker
        # client meant until the next deploy -- days after the allowance
        # was back. Guarded, because the worker's threads share one client.
        self._fallback_until: float | None = None
        self._switch_lock = threading.Lock()

    def _model_for_now(self) -> str:
        """The model to ask, going back to the primary once its day is over."""
        with self._switch_lock:
            if (
                self.fallback_model
                and self.model == self.fallback_model
                and self._fallback_until is not None
                and time.monotonic() >= self._fallback_until
            ):
                log.info(
                    "groq allowance should be back; returning to the primary model",
                    extra={"model": self.primary_model},
                )
                self.model = self.primary_model
                self._fallback_until = None
            return self.model

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def _sdk(self) -> Any:
        if not self.configured:
            raise GroqNotConfigured(
                "GROQ_API_KEY is not set. Put it in .env (the file is gitignored) "
                "and restart; see .env.example."
            )
        if self._client is None:
            from groq import Groq

            self._client = Groq(
                api_key=self._api_key,
                timeout=self.timeout,
                max_retries=0,  # we do our own, so that attempts are countable
            )
        return self._client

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
    ) -> LlmResult:
        """Make one completion request, retrying transient failures.

        Returns an LlmResult in every ordinary case, including failure. Only
        GroqNotConfigured escapes, because a missing key is not something to
        retry or record -- it means the deployment is wrong.
        """
        from groq import (
            APIConnectionError,
            APIStatusError,
            APITimeoutError,
            RateLimitError,
        )

        sdk = self._sdk()
        model = self._model_for_now()
        result = LlmResult(
            purpose=purpose,
            model=model,
            started_at=dt.datetime.now(dt.UTC),
        )

        request: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            # Low but not zero. Zero makes a model that has gone wrong go
            # wrong identically on every retry.
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_object:
            request["response_format"] = {"type": "json_object"}

        started = time.monotonic()

        for attempt in range(self.max_retries + 1):
            result.retry_count = attempt
            self._pace.wait()
            try:
                response = sdk.chat.completions.create(**request)
            except RateLimitError as exc:
                result.rate_limited = True
                result.http_status = 429
                result.error = f"rate limited: {_brief(exc)}"
                result.attempts.append("429")
                # A per-day limit will not clear by waiting a few seconds.
                # Groq's limits are per model, so the other model is a
                # fresh allowance; switch once and carry on.
                if (
                    self.fallback_model
                    and request["model"] != self.fallback_model
                    and _is_daily_limit(exc)
                ):
                    log.info(
                        "groq daily limit reached, switching model",
                        extra={"from_model": request["model"], "to_model": self.fallback_model},
                    )
                    request["model"] = self.fallback_model
                    result.model = self.fallback_model
                    result.attempts.append(f"switched to {self.fallback_model}")
                    # For every caller of this client, not just this call:
                    # the allowance will not be back for hours, and every
                    # call that asked the first model again would spend a
                    # request to be told so. Until the day turns, and then
                    # the primary is tried again (see `_model_for_now`).
                    with self._switch_lock:
                        self.model = self.fallback_model
                        self._fallback_until = time.monotonic() + FALLBACK_HOURS * 3600
                    continue
                if attempt < self.max_retries:
                    time.sleep(_retry_after(exc) or _backoff(attempt))
                    continue
                break
            except APITimeoutError as exc:
                result.error = f"timeout after {self.timeout}s: {_brief(exc)}"
                result.attempts.append("timeout")
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break
            except APIConnectionError as exc:
                result.error = f"connection failed: {_brief(exc)}"
                result.attempts.append("connection")
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break
            except APIStatusError as exc:
                status = getattr(exc, "status_code", None)
                result.http_status = status
                result.error = f"HTTP {status}: {_brief(exc)}"
                result.attempts.append(f"HTTP {status}")
                # 4xx other than 429 is our mistake -- a retired model id, a
                # bad key, a malformed request. Retrying cannot fix it and
                # only burns quota.
                if status == 404 and request["model"] == self.fallback_model:
                    # The fallback id is retired. Forget it for this
                    # client's life and go back to the first model, which
                    # at least exists; a day's limit is better than a model
                    # that answers nothing.
                    log.warning(
                        "groq fallback model unknown; disabling it",
                        extra={"model": self.fallback_model},
                    )
                    self.fallback_model = None
                    self.model = self.primary_model
                    break
                if status is not None and 400 <= status < 500:
                    break
                if attempt < self.max_retries:
                    time.sleep(_backoff(attempt))
                    continue
                break
            except Exception as exc:  # pragma: no cover - defensive
                result.error = f"{type(exc).__name__}: {_brief(exc)}"
                result.attempts.append(type(exc).__name__)
                break
            else:
                result.latency_ms = int((time.monotonic() - started) * 1000)
                return self._read_response(response, result, json_object)

        result.latency_ms = int((time.monotonic() - started) * 1000)
        log.warning(
            "groq call failed",
            extra={
                "purpose": purpose.value,
                "model": self.model,
                "attempts": ", ".join(result.attempts),
                "detail": (result.error or "")[:200],
            },
        )
        return result

    def _read_response(self, response: Any, result: LlmResult, json_object: bool) -> LlmResult:
        """Turn the SDK's reply into a result, including the token counts."""
        usage = getattr(response, "usage", None)
        if usage is not None:
            result.prompt_tokens = getattr(usage, "prompt_tokens", None)
            result.completion_tokens = getattr(usage, "completion_tokens", None)
            result.total_tokens = getattr(usage, "total_tokens", None)

        result.http_status = 200
        try:
            text = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError):
            result.error = "groq returned a response with no message content"
            result.raw_response = str(response)[:4000]
            return result

        result.text = text
        if not json_object:
            result.ok = bool(text and text.strip())
            if not result.ok:
                result.error = "groq returned an empty reply"
            return result

        data = extract_json(text or "")
        if data is None:
            result.invalid_json = True
            result.error = "groq did not return parsable JSON"
            result.raw_response = (text or "")[:4000]
            return result

        result.data = data
        result.ok = True
        return result

    # -- diagnostics ---------------------------------------------------------

    #: Token budget for the health check. Far more than `{"ok": true}` needs,
    #: and deliberately so: a reasoning model spends tokens thinking before it
    #: emits anything, and gpt-oss-120b burns about ninety-six of them on a
    #: question this trivial. A budget sized to the *answer* leaves the model
    #: cut off mid-thought, so JSON mode rejects the empty output and the
    #: health check reports a failure that is entirely its own doing. This was
    #: 32, and it made a working key look broken.
    HEALTH_CHECK_MAX_TOKENS = 256

    def health_check(self) -> LlmResult:
        """The smallest real call there is, for the admin 'Test Groq' button.

        A real round trip, not a ping: it proves the key works, the model id
        exists and JSON mode is available, which is all three of the things
        that actually break.
        """
        return self.complete(
            system='Reply with exactly this JSON and nothing else: {"ok": true}',
            user="Health check.",
            purpose=LlmPurpose.HEALTH_CHECK,
            max_tokens=self.HEALTH_CHECK_MAX_TOKENS,
        )

    def available_models(self) -> list[str]:
        """Model ids the account can use, newest listing first.

        Used by `python -m app.cli test-groq` to check the configured model id
        against the live list instead of trusting a value in a config file
        that may name a model Groq has since retired.
        """
        sdk = self._sdk()
        listing = sdk.models.list()
        return sorted(
            model.id for model in getattr(listing, "data", []) if getattr(model, "id", None)
        )


def _is_daily_limit(exc: Exception) -> bool:
    """Whether this 429 is the day's allowance gone rather than a minute's.

    Groq names the window in the message: "on tokens per day (TPD)" against
    "on tokens per minute (TPM)". Only the former is worth changing model
    for; the latter clears before the fallback would have answered.
    """
    text = _brief(exc).lower()
    return "per day" in text or "(tpd)" in text or "(rpd)" in text


def _backoff(attempt: int) -> float:
    return _BACKOFF_SECONDS[min(attempt, len(_BACKOFF_SECONDS) - 1)]


def _retry_after(exc: Any) -> float | None:
    """Honour a Retry-After header when the service sends one."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    try:
        # Cap it: a service asking us to wait five minutes is telling us to
        # come back later, not to block the batch.
        return min(float(raw), 30.0)
    except (TypeError, ValueError):
        return None


def _brief(exc: Exception) -> str:
    """A short error string with no chance of carrying a key in it."""
    text = str(exc).replace("\n", " ").strip()
    return text[:300] if text else type(exc).__name__


_shared: GroqClient | None = None
_shared_lock = threading.Lock()


def get_client() -> GroqClient:
    """The process-wide client, so that pacing is shared between callers."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = GroqClient()
        return _shared


def reset_client() -> None:
    """Drop the shared client. For tests, and for a settings change."""
    global _shared
    with _shared_lock:
        _shared = None
