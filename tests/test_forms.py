"""Tests for reading a form body.

These exist because Phase 4 shipped a wrong assumption: that Starlette would
parse a urlencoded body without `python-multipart`. It will not -- it asserts
the library is present before it even looks at the content type -- so every
form in the admin portal would have failed at runtime. Nothing caught it
because no test had posted a form.

So now one does, for every shape a browser actually sends.
"""

from __future__ import annotations

import asyncio

import pytest
from starlette.requests import Request

from app.web.forms import FORM_CONTENT_TYPE, MAX_BODY_BYTES, read_form


def request_with(body: bytes, content_type: str = FORM_CONTENT_TYPE) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/",
        "headers": [
            (b"content-type", content_type.encode()),
            (b"content-length", str(len(body)).encode()),
        ],
    }
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(scope, receive)


def parse(body: bytes, content_type: str = FORM_CONTENT_TYPE):
    return asyncio.run(read_form(request_with(body, content_type)))


def test_a_simple_form_is_read() -> None:
    form = parse(b"email=owner%40hussaintraders.pk&password=secret")
    assert form.get("email") == "owner@hussaintraders.pk"
    assert form.get("password") == "secret"


def test_a_checkbox_group_keeps_every_value() -> None:
    """The failure that matters: a dict would keep only the last one, turning
    "I follow six topics" into "I follow one" with no error anywhere."""
    form = parse(b"topics=fuel&topics=exchange_rate&topics=tax_fbr")
    assert form.getlist("topics") == ["fuel", "exchange_rate", "tax_fbr"]


def test_a_blank_field_is_a_real_answer() -> None:
    """Clearing a company name is somebody deliberately emptying a field, not
    a field that was never submitted."""
    form = parse(b"company_name=&full_name=Imran")
    assert form.get("company_name") == ""
    assert "company_name" in form


def test_a_plus_is_a_space_and_percent_escapes_are_decoded() -> None:
    form = parse(b"name=Imran+Hussain&company=Hussain+%26+Sons")
    assert form.get("name") == "Imran Hussain"
    assert form.get("company") == "Hussain & Sons"


def test_urdu_survives_the_round_trip() -> None:
    """A Karachi trader typing their company name in Urdu must not get
    mojibake stored in the database."""
    form = parse("company=%D8%AD%D8%B3%DB%8C%D9%86+%D9%B9%D8%B1%DB%8C%DA%88%D8%B1%D8%B2".encode())
    assert form.get("company") == "حسین ٹریڈرز"


def test_a_charset_parameter_on_the_content_type_is_tolerated() -> None:
    form = parse(b"a=1", "application/x-www-form-urlencoded; charset=UTF-8")
    assert form.get("a") == "1"


def test_a_multipart_body_yields_nothing_rather_than_raising() -> None:
    """Nothing here accepts an upload. An empty form means the route sees
    missing fields and refuses, which is right for a request we did not
    expect."""
    form = parse(b"--boundary\r\n", "multipart/form-data; boundary=boundary")
    assert len(form) == 0


def test_a_json_body_yields_nothing() -> None:
    assert len(parse(b'{"email": "x@y.pk"}', "application/json")) == 0


def test_an_oversized_body_is_refused() -> None:
    assert len(parse(b"a=" + b"x" * (MAX_BODY_BYTES + 10))) == 0


def test_bytes_that_are_not_utf8_yield_nothing_rather_than_raising() -> None:
    assert len(parse(b"name=\xff\xfe\xfd")) == 0


def test_an_empty_body_is_an_empty_form() -> None:
    assert len(parse(b"")) == 0


@pytest.mark.parametrize("body", [b"=", b"&&&", b"a", b"%%%=1", b"a=%"])
def test_malformed_bodies_do_not_raise(body: bytes) -> None:
    """A hand-made request must produce a refused form, not a 500."""
    parse(body)
