"""The social media intelligence engine.

§5 of the brief, built in the order the brief lists it and no faster.

``platforms.py``  the five platforms: how to recognise an account page, and
                  what may lawfully be collected from each. Three of the
                  five answer "nothing", and saying so is a feature.
``discovery.py``  finding a company's accounts and proving they are its own,
                  by reading the company's own website. Steps 1 to 4.
``youtube.py``    the one platform that lets us read another company's
                  public posts for free and without a review. Step 5.
``collect.py``    storing what came back against the verified account it
                  came from, and reporting every account we may not read.

Step 7 -- having a model reason about what was collected -- is deliberately
not here yet. It is a separate job, and building it on unverified accounts
would have been building on sand.

The split between discovery and collection is what stops a platform that
offers no lawful method from blocking the half that works. Discovery runs
for all five platforms today. Collection runs for YouTube, could run for
Instagram once somebody creates the free business account it needs, and
will not run for LinkedIn at all -- and the interface can say which of
those three a given empty panel is.
"""

from app.social import collect, discovery, platforms, youtube

__all__ = ["collect", "discovery", "platforms", "youtube"]
