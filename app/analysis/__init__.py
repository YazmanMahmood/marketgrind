"""Language handling and Groq analysis.

The order of work for one article is always the same:

    detect language -> pre-filter -> translate if needed -> analyse -> verify

Each step can decline to pass the article on, and the reason is recorded. The
pre-filter in particular exists to make sure Groq is only asked about things
that might actually matter to a Pakistani business, because the alternative is
paying for an opinion on a cricket score.
"""
