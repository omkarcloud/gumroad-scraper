"""Offline tests for the website contacts option (website_contacts_crawl_mode)
of sellers/details: the seller's own website, named in the store's About
text or bio, read for emails, phones and socials. The option belongs to the
hosted service (contact_client.py and the contact scraper); where that
module is absent, this file is skipped.

    python -m pytest gumroad/test_website_contacts.py -q
"""
import gzip
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

cc = pytest.importorskip("contact_client", reason="website contacts are an option of the hosted service")

import cache  # noqa: E402
import config  # noqa: E402
from gumroad import api, schemas  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
STORE = "https://mrbio.gumroad.com"


def page(name):
    with gzip.open(os.path.join(FIXTURES, name + ".html.gz"), "rt", encoding="utf-8") as f:
        return f.read()


@pytest.fixture(autouse=True)
def _no_response_cache(monkeypatch):
    """The endpoints run through cache.cached_call, switched off here so every
    test sees its own fixture (see test_api.py)."""
    monkeypatch.setattr(cache, "storage", lambda: None, raising=False)
    monkeypatch.setattr(config, "CACHE_ENABLED", False, raising=False)


@pytest.fixture
def crawls(monkeypatch):
    """Replaces the crawl: records (website, mode) and answers a small result."""
    seen = []

    def crawl(website, mode="key_pages"):
        seen.append((website, mode))
        return {"domain": website.split("//")[-1], "emails": [{"value": "hello@example.com"}]}
    monkeypatch.setattr(cc, "get_website_contacts", crawl)
    return seen


def _impl(monkeypatch, fixture, store=STORE):
    calls = []

    def fake(seller, currency=None):
        calls.append((seller, currency))
        return seller, page(fixture)
    monkeypatch.setattr(api, "fetch_store_page", fake)
    return cc.with_website_contacts(api.sellers_details, "gumroad", None, after=("social",)), calls


def test_schema_gains_the_option_off_by_default():
    schema = cc.with_crawl_mode(schemas.SellersDetailsSchema)
    assert schema().load({"seller": "mrbio"}) == {"seller": STORE, "currency": None,
                                                  "website_contacts_crawl_mode": "off"}
    assert "website_contacts_crawl_mode" not in schemas.SellersDetailsSchema().fields


def test_details_are_untouched_unless_asked(monkeypatch, crawls):
    impl, _ = _impl(monkeypatch, "store_about")
    out = impl(seller=STORE, currency=None, website_contacts_crawl_mode="off")
    assert "website_contacts" not in out and out["website"] == "http://themattbio.com"
    assert crawls == []


def test_website_contacts_follow_the_sellers_own_contact_fields(monkeypatch, crawls):
    impl, calls = _impl(monkeypatch, "store_about")
    out = impl(seller=STORE, currency=None, website_contacts_crawl_mode="homepage")
    keys = list(out)
    at = keys.index("website")
    assert keys[at:at + 5] == ["website", "email", "emails", "social", "website_contacts"]
    assert out["website_contacts"]["emails"] == [{"value": "hello@example.com"}]
    assert crawls == [("http://themattbio.com", "homepage")]
    assert calls == [(STORE, "usd")]                                 # the crawl mode never reaches the scraper


def test_a_website_named_in_the_bio_is_read_too(monkeypatch, crawls):
    impl, _ = _impl(monkeypatch, "store_featured")
    out = impl(seller="https://heyismail.gumroad.com", currency=None, website_contacts_crawl_mode="key_pages")
    assert out["website"] == "https://heyismail.co" and out["website_contacts"]["domain"] == "heyismail.co"
    assert crawls == [("https://heyismail.co", "key_pages")]


def test_a_seller_without_a_website_gets_a_null(monkeypatch, crawls):
    impl, _ = _impl(monkeypatch, "store_sections")
    out = impl(seller="https://notion4agencies.gumroad.com", currency=None, website_contacts_crawl_mode="key_pages")
    assert out["website"] is None and out["website_contacts"] is None and crawls == []
