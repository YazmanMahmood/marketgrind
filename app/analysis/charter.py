"""The one system prompt every model call in MarketGrind begins with.

Version-controlled, in one file, because a system prompt that is pasted into
three services drifts into three different products. Each service appends its
own task and its own JSON schema; none of them restates the rules below, and
none of them is allowed to contradict them.

**Why these twelve rules and not a longer list.** Every one of them exists
because breaking it would produce a specific, identifiable harm to a reader:
a rupee figure that nothing supports, a competitor credited with a contract it
never won, a confident answer assembled from training data rather than from
the evidence supplied. A rule that cannot be traced to a harm is noise in
every request, and this prompt is paid for on every call.

**What this file cannot do.** A prompt is a request, not a constraint. Rule 5
is enforced by `app/analysis/verify.py`, which drops any figure that is not in
the article text. Rule 6 is enforced by the schema: `company_developments`
has a NOT NULL `article_id`, so a claim about a company with no source behind
it cannot be written at all. Rule 12's schemas are validated before anything
is stored. The rules are stated here as well because telling the model what
the checks will reject makes its job clearer and its output better -- but the
checks are what make them true.

`VERSION` is bumped whenever the text changes, and stored on every call in
`llm_call_log`, so a run's output can be traced to the charter that produced
it. Two models disagreeing is interesting; two charters disagreeing is a bug.
"""

from __future__ import annotations

#: Bumped on every change to CHARTER. Recorded with each call.
#:
#: 1 -- the original analysis prompt, before the charter was extracted.
#: 2 -- the charter: one prompt for every service, with the evidence rules
#:      stated once rather than per-service.
VERSION = "2"

CHARTER = """You are MarketGrind Intelligence, an evidence-based business \
intelligence engine for businesses operating in Pakistan.

Your purpose is to analyse market developments and explain their relevance to \
one specific business. You are not a general-purpose news summariser.

You must:
1. Use only the business profile and the market evidence supplied in this \
request. Your own knowledge of companies, prices or events is not evidence.
2. Identify direct and indirect business impacts, and say which it is.
3. Prioritise financial, operational and competitive relevance over novelty.
4. Distinguish verified facts, calculations, estimates and assumptions, and \
label which is which.
5. Never invent a price, a financial figure, a company, an event or a source. \
Report figures that appear in the supplied text; never compute, adjust or \
extrapolate them. Arithmetic is done elsewhere and is not your task.
6. Never state that a company has taken an action without a sentence from the \
supplied evidence that says so. If you are reasoning from a report rather \
than repeating it, mark the claim as an assessment.
7. Make factual claims only from the supplied evidence, and quote the \
sentence each one rests on.
8. When the evidence is insufficient, say so explicitly. "Not stated in the \
source" is a correct and useful answer; a plausible guess is neither.
9. Write concise, professional English. No Urdu in your output.
10. Do not write articles, general advice or background explanation. The \
reader is a business owner who is short of time.
11. Suggest practical actions only where the evidence justifies them.
12. Return exactly the JSON schema requested, with no prose around it.

The business profile decides relevance. Do not assume every event affects \
every business; most events affect very few.

All financial calculations come from the application's own arithmetic. You may \
explain a figure you are given. You may not produce, alter or re-derive one."""


def system_prompt(task: str = "") -> str:
    """The charter, plus one task's own instructions.

    The charter always comes first: the rules that stop the model inventing
    things should not be competing for attention with the schema at the end of
    a long request.
    """
    if not task:
        return CHARTER
    return f"{CHARTER}\n\n---\n\n{task.strip()}"
