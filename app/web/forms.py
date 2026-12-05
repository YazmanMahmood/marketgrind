"""Reading an HTML form body, without adding a dependency.

Phase 4 assumed Starlette would parse `application/x-www-form-urlencoded`
bodies on its own and only need `python-multipart` for file uploads. That was
wrong: `Request.form()` asserts the library is present before it ever looks at
the content type, so every form in the admin portal would have failed at
runtime. The tests had not posted a form, so nothing caught it until Phase 7.

Two ways out. One is to add `python-multipart`, which is the conventional
answer and a perfectly good library. The other is the twelve lines below,
which is what this is -- because nothing in this application uploads a file,
and a urlencoded body is a query string with a different name.

`parse_qsl` does the actual work: percent-decoding, `+` for space, repeated
keys. The result is wrapped in Starlette's own `FormData`, so callers get the
same `.get()` and `.getlist()` they would have had, and swapping back to
`request.form()` later is a one-line change in this file.
"""

from __future__ import annotations

from urllib.parse import parse_qsl

from starlette.datastructures import FormData
from starlette.requests import Request

#: A cap on how much of a request body we will parse. Our largest form is the
#: onboarding page, which is a few kilobytes of text; a megabyte is generous
#: and still stops an oversized body from occupying memory.
MAX_BODY_BYTES = 1024 * 1024

#: What a browser posts from a page that declares UTF-8, which every page
#: here does.
FORM_CONTENT_TYPE = "application/x-www-form-urlencoded"


async def read_form(request: Request) -> FormData:
    """The submitted form, as Starlette's FormData.

    Returns an empty FormData for anything that is not a urlencoded body --
    including a multipart upload, which this application does not accept.
    Callers then see missing fields and refuse the request, which is the
    correct outcome for a request we did not expect.
    """
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type != FORM_CONTENT_TYPE:
        return FormData([])

    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        return FormData([])

    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        # A browser posting from a UTF-8 page does not do this. Something
        # else did, and an empty form is the right answer to it.
        return FormData([])

    # keep_blank_values, because an empty text field is a real answer: it is
    # how somebody clears their company name.
    return FormData(parse_qsl(text, keep_blank_values=True, encoding="utf-8"))
