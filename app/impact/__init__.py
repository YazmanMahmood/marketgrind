"""The Business Impact Estimator.

This package is the other half of the rule stated in the README: **the
language model never invents a number.** Groq's job ends at
`extracted_facts` -- "diesel, up, 9.5, PKR per litre, effective 2026-12-01",
every figure checked against the article it came from. Everything a user is
ever told about what that costs *them* is worked out here, in ordinary Python
arithmetic, from those facts plus their own business profile.

Four files, and the split matters:

``profile.py``      turns a business profile into the two numbers the formulas
                    need -- a monthly cost base and an exposure share -- and is
                    honest about which of them it had to assume.
``coefficients.py`` the tunable dials, their defaults, and the loader that
                    prefers an admin's edit over the default.
``formulas.py``     the arithmetic. Pure functions of plain numbers: no
                    database, no ORM objects, no clock. That is what makes
                    them testable, and the tests are the only reason to
                    believe the figures.
``engine.py``       picks the facts, calls the right formula, and writes the
                    result down with everything behind it.

Nothing in here raises on bad input. A missing fact, an empty profile, a
nonsense unit -- each produces an *unestimable* result carrying the reason, in
words a user can act on. "We cannot estimate this" is a correct answer; a
confident wrong number is not.
"""

from app.impact.engine import compute, estimate_for, recent_for, run_estimates
from app.impact.formulas import Band, Outcome

__all__ = [
    "Band",
    "Outcome",
    "compute",
    "estimate_for",
    "recent_for",
    "run_estimates",
]
