"""What a business is, and what it therefore depends on.

The gap this package closes: `business_profiles.industry` was collected at
registration and then read in exactly one place -- choosing an impact
coefficient. `article_industries` was written by the model on every article and
read by nothing. So a haulier and a cement importer who followed the same
topics received byte-identical feeds, and the industry question at sign-up
bought the user nothing.

`industries.py` is the map between the two: for each industry, what it buys,
what moves its costs, and which of the model's industry labels are its news.
That map is what lets the product answer "does this affect *my* business"
rather than "is this about fuel".

It is a table, not a model call. An industry's dependencies do not change
between requests, they need to be auditable, and a business owner disagreeing
with ours should be able to correct it in settings rather than argue with a
language model.
"""

from app.business import assistant, profiler
from app.business.industries import (
    INDUSTRIES,
    Industry,
    dependencies_for,
    industry_by_slug,
    label_for,
)

__all__ = [
    "INDUSTRIES",
    "assistant",
    "profiler",
    "Industry",
    "dependencies_for",
    "industry_by_slug",
    "label_for",
]
