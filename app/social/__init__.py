"""The social media intelligence engine.

§5 of the brief, built in the order the brief lists it and no faster.

``platforms.py``  the five platforms: how to recognise an account page, and
                  what may lawfully be collected from each. Four of the five
                  answer "nothing", and saying so is a feature.
``discovery.py``  finding a company's accounts and proving they are its own,
                  by reading the company's own website. Steps 1 to 4.

Steps 5 onwards -- collecting from a verified page, and analysing what comes
back -- are deliberately not here. They are a separate job with separate
rules, and building them on top of unverified accounts would have been
building on sand. The split is also what stops a platform that offers no
lawful method from blocking the half that works: discovery runs for all five
platforms today, collection runs for none of them, and the interface can
explain exactly why.
"""

from app.social import discovery, platforms

__all__ = ["discovery", "platforms"]
