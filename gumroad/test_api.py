"""Offline tests for gumroad/api.py and the transport (fetch.py): how it
reads the site's answers and which exit a request rides. No network: the
fetch calls are replaced by the raw captures in fixtures/, the sessions by
stand-ins.

    python -m pytest gumroad/test_api.py -q
"""
import gzip
import json
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cache  # noqa: E402
from cache import DontCache  # noqa: E402
import config  # noqa: E402
from gumroad import api, fetch, refs  # noqa: E402
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
PRODUCT = "https://o365itpros.gumroad.com/l/O365IT"
STORE = "https://notion4agencies.gumroad.com"


def load(name):
    with open(os.path.join(FIXTURES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def page(name):
    with gzip.open(os.path.join(FIXTURES, name + ".html.gz"), "rt", encoding="utf-8") as f:
        return f.read()


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    """api.py runs through cache.cached_call and keeps the category tree in
    the process: both are switched off here so every test sees its own
    fixture (with DATABASE_HOST set, cache.storage is the real database)."""
    monkeypatch.setattr(cache, "storage", lambda: None, raising=False)
    monkeypatch.setattr(config, "CACHE_ENABLED", False, raising=False)
    api._memo.clear()
    yield
    api._memo.clear()


def answers(monkeypatch, name, *results):
    """Replaces api.<name>: each call records its args and answers the next
    of `results` (the last one again when they run out); an exception is raised."""
    calls, queue = [], list(results)

    def fake(*args, **kwargs):
        calls.append((args, kwargs))
        result = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(api, name, fake)
    return calls


# ---- products/search -------------------------------------------------------------------

def test_search_answer_and_what_is_sent(monkeypatch):
    calls = answers(monkeypatch, "fetch_search", load("search_notion"))
    out = api.products_search(page=1, query="notion template")
    assert list(out) == ["query", "category", "sort", "currency", "products", "facets", "pagination"]
    assert (out["query"], out["category"], out["sort"], out["currency"]) == ("notion template", None, "default", "USD")
    assert len(out["products"]) == 36
    assert out["pagination"] == {"page": 1, "items_per_page": 36, "total_pages": 278, "total_count": 19710}
    args, kwargs = calls[0]
    assert args == (1,) and kwargs["query"] == "notion template" and kwargs["currency"] == config.GUMROAD_DEFAULT_CURRENCY
    assert kwargs["sort"] == "default" and kwargs["category"] is None


def test_search_last_page_drops_the_rows_of_the_page_before(monkeypatch):
    raw = load("search_last_window")                       # asked at offset 9973, the site answered 9965..10000
    answers(monkeypatch, "fetch_search", raw)
    out = api.products_search(page=278, query="notion")
    assert out["pagination"] == {"page": 278, "items_per_page": 36, "total_pages": 278, "total_count": 24506}
    assert len(raw["products"]) == 36 and len(out["products"]) == 28
    assert [p["id"] for p in out["products"]] == [p["id"] for p in raw["products"][8:]]


def test_search_pages_of_a_short_list(monkeypatch):
    answers(monkeypatch, "fetch_search", load("search_past_end"))
    out = api.products_search(page=250, query="lightroom presets")
    assert out["products"] == [] and out["pagination"]["total_pages"] == 131 and out["pagination"]["total_count"] == 4702
    answers(monkeypatch, "fetch_search", load("search_empty"))
    out = api.products_search(page=1, query="zqxjkvbnmwplk")
    assert out["products"] == [] and out["pagination"] == {"page": 1, "items_per_page": 36, "total_pages": 0,
                                                            "total_count": 0}


def test_search_checks_the_category_against_the_sites_tree(monkeypatch):
    discover = answers(monkeypatch, "fetch_discover_page", page("discover"))
    search = answers(monkeypatch, "fetch_search", load("search_category_eur"))
    out = api.products_search(page=2, category="design/icons", tags=["icons"], currency="eur")
    assert out["category"] == "design/icons" and out["currency"] == "EUR" and len(out["products"]) == 36
    assert out["pagination"] == {"page": 2, "items_per_page": 36, "total_pages": 24, "total_count": 838}
    with pytest.raises(NotFound) as e:
        api.products_search(page=1, category="design/nope")
    assert "No category 'design/nope'" in str(e.value)
    assert len(search) == 1                                # the unknown category never reached the site
    assert len(discover) == 1                              # the tree was read once for both calls


def test_search_checks_attributes_against_the_category(monkeypatch):
    answers(monkeypatch, "fetch_discover_page", page("discover"))
    calls = answers(monkeypatch, "fetch_search", load("search_filters"))
    out = api.products_search(page=1, query="python", category="software-development",
                              attributes=["product_type:script"])
    assert out["pagination"]["total_count"] == 1 and out["facets"]["attributes"][0]["name"] == "product_type"
    assert calls[0][1] == {"category": "software-development", "size": api.ATTRIBUTES_SAMPLE}   # the lookup of the keys
    assert calls[1][1]["attributes"] == ["product_type:script"]
    with pytest.raises(ValueError) as e:
        api.products_search(page=1, category="software-development", attributes=["product_type:nope"])
    assert "Unknown attribute" in str(e.value) and "product_type:script" in str(e.value)
    assert len(calls) == 2                                 # the keys were kept, the bad filter never reached the site


def test_search_category_without_attributes(monkeypatch):
    answers(monkeypatch, "fetch_discover_page", page("discover"))
    answers(monkeypatch, "fetch_search", load("search_category_eur"))
    with pytest.raises(ValueError) as e:
        api.products_search(page=1, category="design/icons", attributes=["product_type:script"])
    assert "has no attributes" in str(e.value)


def test_window():
    rows = list(range(36))
    assert api._window(rows, 278, 24506) == rows[8:]
    assert api._window(rows[:28], 278, 24506) == rows[:28]       # already cut: nothing more to drop
    assert api._window(rows, 277, 24506) == rows
    assert api._window(rows, 5, 4702) == rows and api._window([], 200, 4702) == []
    assert fetch.search_offset(1) == 1 and fetch.search_offset(278) == 9973


def test_suggestions(monkeypatch):
    calls = answers(monkeypatch, "fetch_suggestions", load("suggestions"))
    out = api.products_suggestions(query="Notion")
    assert out["query"] == "Notion" and len(out["suggestions"]) == 5 and calls[0][0] == ("notion",)
    answers(monkeypatch, "fetch_suggestions", load("suggestions_none"))
    assert api.products_suggestions(query="zqxjkvbnmwplk") == {"query": "zqxjkvbnmwplk", "suggestions": []}


# ---- products/details, products/reviews -----------------------------------------------

def test_details_reads_the_page_and_the_record(monkeypatch):
    pages = answers(monkeypatch, "fetch_product_page", (PRODUCT, page("product_ebook")))
    records = answers(monkeypatch, "fetch_product_json", load("product_ebook_record"))
    out = api.products_details(product="https://gumroad.com/l/cdqkg")
    assert out["permalink"] == "cdqkg" and out["price"] == 49.95 and out["created_at"] == "2026-06-29T10:07:14Z"
    assert pages[0][0] == ("https://gumroad.com/l/cdqkg", "usd")
    assert records[0][0] == (PRODUCT,)                     # the record is asked at the address the page ended on


def test_details_survive_a_failed_record(monkeypatch):
    answers(monkeypatch, "fetch_product_page", (PRODUCT, page("product_ebook")))
    answers(monkeypatch, "fetch_product_json", fetch.GumroadUpstreamError("HTTP 503"))
    out = api.products_details(product=PRODUCT, currency="eur")
    assert out["name"].startswith("Microsoft 365 for IT Pros") and out["created_at"] is None


class Rows:
    """A stand-in for the response cache: the rows it was given. `call` takes
    cached_call's place in api.py, so the test holds on any cache behind it."""

    def __init__(self):
        self.rows = {}

    def call(self, namespace, data, fn, ttl, cache=True, refresh=False):
        key = (namespace, json.dumps(data, sort_keys=True))
        if key in self.rows and not refresh:
            return json.loads(self.rows[key])
        result = fn(**data)
        if isinstance(result, DontCache):
            return result.data                             # served, not kept
        self.rows[key] = json.dumps(result)
        return result


def test_details_without_their_dates_are_not_kept(monkeypatch):
    rows = Rows()
    monkeypatch.setattr(api, "cached_call", rows.call)
    pages = answers(monkeypatch, "fetch_product_page", (PRODUCT, page("product_ebook")))
    answers(monkeypatch, "fetch_product_json", fetch.GumroadUpstreamError("HTTP 503"), load("product_ebook_record"))
    assert api.products_details(product=PRODUCT)["created_at"] is None
    assert rows.rows == {}                                 # the record call failed: the next call asks again
    assert api.products_details(product=PRODUCT)["created_at"] == "2026-06-29T10:07:14Z"
    assert len(pages) == 2 and len(rows.rows) == 1
    assert api.products_details(product=PRODUCT)["created_at"] == "2026-06-29T10:07:14Z"
    assert len(pages) == 2                                 # the whole product is kept
    # a product the site has no record of is an answer, and is kept
    rows.rows.clear()
    answers(monkeypatch, "fetch_product_json", fetch.GumroadNotFound("no record"))
    assert api.products_details(product=PRODUCT)["created_at"] is None and len(rows.rows) == 1


def test_details_of_a_page_the_seller_built_come_from_the_record(monkeypatch):
    link = "https://lightlanehomeopathy.gumroad.com/l/thelightlaneconstellation"
    answers(monkeypatch, "fetch_product_page", (link, page("product_landing")))
    records = answers(monkeypatch, "fetch_product_json", load("product_landing_record"))
    out = api.products_details(product=link)
    assert out["has_custom_page"] is True and out["permalink"] == "hqvpqv" and out["price"] == 99
    assert records[0][0] == (link,)
    # that page holds no data: without the record there is no product, and the failure is the caller's to see
    answers(monkeypatch, "fetch_product_json", fetch.GumroadUpstreamError("HTTP 503"))
    with pytest.raises(UpstreamError):
        api.products_details(product=link, currency="eur")


def test_details_unknown_and_wrong_pages(monkeypatch):
    answers(monkeypatch, "fetch_product_page", fetch.GumroadNotFound("product x not found"))
    with pytest.raises(NotFound) as e:
        api.products_details(product="https://gumroad.com/l/nope")
    assert str(e.value) == "No product at https://gumroad.com/l/nope."
    answers(monkeypatch, "fetch_product_page", (STORE, page("store_about")))
    answers(monkeypatch, "fetch_product_json", fetch.GumroadNotFound("x"))
    with pytest.raises(UpstreamError):
        api.products_details(product="https://gumroad.com/l/odd")


def test_reviews_take_the_id_from_the_product_page(monkeypatch):
    answers(monkeypatch, "fetch_product_page", (PRODUCT, page("product_ebook")))
    answers(monkeypatch, "fetch_product_json", load("product_ebook_record"))
    calls = answers(monkeypatch, "fetch_reviews", load("reviews_page_1"))
    out = api.products_reviews(product="https://gumroad.com/l/cdqkg", page=1)
    assert calls[0][0] == (PRODUCT, "JXHARbLwFMXHRlCuDZojBQ==", 1)
    assert out["product"] == {"id": "JXHARbLwFMXHRlCuDZojBQ==", "permalink": "cdqkg",
                              "name": "Microsoft 365 for IT Pros (2027 Edition). The Ultimate Guide to Managing "
                                      "Microsoft 365.", "link": PRODUCT}
    assert out["rating"]["count"] == 38 and len(out["reviews"]) == 10
    assert out["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 2, "total_count": None}


def test_reviews_past_the_end_and_of_a_product_without_any(monkeypatch):
    answers(monkeypatch, "fetch_product_page", (PRODUCT, page("product_ebook")))
    answers(monkeypatch, "fetch_product_json", load("product_ebook_record"))
    answers(monkeypatch, "fetch_reviews", load("reviews_past_end"))
    out = api.products_reviews(product=PRODUCT, page=99)
    assert out["reviews"] == [] and out["pagination"]["total_pages"] == 2
    answers(monkeypatch, "fetch_reviews", {"pagination": {"pages": 1, "page": 1}, "reviews": []})
    out = api.products_reviews(product=PRODUCT, page=1)
    assert out["reviews"] == [] and out["pagination"]["total_pages"] == 0


# ---- sellers ---------------------------------------------------------------------------

def test_seller_details(monkeypatch):
    calls = answers(monkeypatch, "fetch_store_page", ("https://mrbio.gumroad.com", page("store_about")))
    out = api.sellers_details(seller="https://mrbio.gumroad.com")
    assert calls[0][0] == ("https://mrbio.gumroad.com", "usd")
    assert out["username"] == "mrbio" and out["website"] == "http://themattbio.com"
    answers(monkeypatch, "fetch_store_page", fetch.GumroadNotFound("store not found"))
    with pytest.raises(NotFound) as e:
        api.sellers_details(seller="https://nosuch.gumroad.com")
    assert str(e.value) == "No store at https://nosuch.gumroad.com."


def test_seller_products_default_to_the_largest_section(monkeypatch):
    answers(monkeypatch, "fetch_store_page", (STORE, page("store_sections")))
    section = json.loads(json.dumps(load("search_notion")))
    for row in section["products"]:
        row["seller"] = None                               # a store's own rows come without their seller
    section["total"] = 148
    calls = answers(monkeypatch, "fetch_search", section)
    out = api.sellers_products(seller=STORE, page=2)
    assert out["section"] == {"id": "rUYc-mnAogzGw8Ct0tTEQw==", "title": None, "tab": "New page",
                              "default_sort": "default", "products_count": 148}
    assert out["seller"] == {"id": "884995341358", "username": "notion4agencies", "name": "notion4agencies",
                             "link": STORE, "avatar": "https://public-files.gumroad.com/wage1su2cxqzhwy171d13umx6mmc",
                             "is_verified": False}
    assert all(p["seller"] == out["seller"] for p in out["products"])
    assert out["pagination"] == {"page": 2, "items_per_page": 36, "total_pages": 5, "total_count": 148}
    args, kwargs = calls[0]
    assert args == (2,) and (kwargs["store"], kwargs["seller_id"], kwargs["section_id"]) == (
        STORE, "884995341358", "rUYc-mnAogzGw8Ct0tTEQw==")
    assert kwargs["sort"] == refs.STORE_LAYOUT_SORT and kwargs["currency"] == "usd"


def test_seller_products_of_a_named_section_and_its_own_order(monkeypatch):
    answers(monkeypatch, "fetch_store_page", (STORE, page("store_sections")))
    calls = answers(monkeypatch, "fetch_search", load("search_empty"))
    out = api.sellers_products(seller=STORE, page=1, section="core systems", query="crm", min_rating=4)
    assert out["section"]["id"] == "25vJOmuqEybAPSkNO3OxaA==" and out["sort"] == "default"
    assert calls[0][1]["sort"] == "highest_rated"          # the order the seller set for that section
    assert calls[0][1]["query"] == "crm" and calls[0][1]["min_rating"] == 4
    api.sellers_products(seller=STORE, page=1, section="25vJOmuqEybAPSkNO3OxaA==", sort="price_desc")
    assert calls[1][1]["sort"] == "price_desc" and calls[1][1]["section_id"] == "25vJOmuqEybAPSkNO3OxaA=="
    with pytest.raises(NotFound) as e:
        api.sellers_products(seller=STORE, page=1, section="nope")
    assert "No product section 'nope'" in str(e.value) and "CORE SYSTEMS (25vJOmuqEybAPSkNO3OxaA==)" in str(e.value)
    assert len(calls) == 2


def test_seller_without_a_product_section(monkeypatch):
    html = page("store_posts").replace("SellerProfileProductsSection", "SellerProfileOtherSection")
    answers(monkeypatch, "fetch_store_page", ("https://gumroad.gumroad.com", html))
    calls = answers(monkeypatch, "fetch_search", load("search_empty"))
    out = api.sellers_products(seller="https://gumroad.gumroad.com", page=1)
    assert out["section"] is None and out["products"] == [] and out["pagination"]["total_count"] == 0
    assert calls == []


# ---- categories ------------------------------------------------------------------------

def test_categories_list(monkeypatch):
    calls = answers(monkeypatch, "fetch_discover_page", page("discover"))
    out = api.categories_list()
    assert out["category"] is None and out["total"] == 365 == len(out["categories"])
    branch = api.categories_list(category="design")
    assert branch["total"] == 36 and branch["categories"][0]["path"] == "design"
    assert all(c["path"] == "design" or c["path"].startswith("design/") for c in branch["categories"])
    with pytest.raises(NotFound):
        api.categories_list(category="nope")
    assert len(calls) == 1
    api._memo.clear()
    answers(monkeypatch, "fetch_discover_page", page("product_ebook"))
    with pytest.raises(UpstreamError):
        api.categories_list()


# ---- the transport's reading of an answer ----------------------------------------------

class Resp:
    def __init__(self, status, text="", headers=None, url="https://gumroad.com/x"):
        self.status_code, self.text, self.headers, self.url = status, text, headers or {}, url

    def json(self):
        return json.loads(self.text)


def test_classify():
    fetch._classify(Resp(200, "{}"), "x")
    with pytest.raises(NotFound):
        fetch._classify(Resp(404, "<title>Page not found (404) - Gumroad</title>"), "x")
    with pytest.raises(BadRequest):
        fetch._classify(Resp(400), "x")
    for status in (401, 403, 429):
        with pytest.raises(Blocked):
            fetch._classify(Resp(status), "x")
    with pytest.raises(Blocked):
        fetch._classify(Resp(200, "", {"cf-mitigated": "challenge"}), "x")
    with pytest.raises(UpstreamError) as e:
        fetch._classify(Resp(503), "x")
    assert not isinstance(e.value, Blocked)


class Session:
    """A stand-in for the curl session of one exit: answers the next queued
    response and records what was asked."""

    def __init__(self, world, exit):
        self.world, self.exit, self.cookies, self.closed = world, exit, {"_gumroad_guid": "x"}, False

    def get(self, url, params=None, headers=None, timeout=None):
        self.world.calls.append((url, params, headers))
        self.world.exits.append(self.exit)
        self.cookies["_gumroad_guid"] = "set by the answer"
        queue = self.world.responses
        result = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(result, Exception):
            raise result
        return result

    def close(self):
        self.closed = True


class World:
    def __init__(self):
        self.responses, self.calls, self.exits, self.sessions = [], [], [], []

    def answer(self, *responses):
        self.responses[:] = responses
        return self


@pytest.fixture
def world(monkeypatch):
    """The transport with its sessions replaced: `world.answer(...)` queues
    the responses, `world.exits` is the exit each request left from."""
    w = World()

    def exit_session(exit=None, impersonate="chrome", **kw):
        sess = Session(w, exit)
        w.sessions.append(sess)
        return sess
    monkeypatch.setattr(fetch.egress, "exit_session", exit_session)
    monkeypatch.setattr(fetch, "_local", threading.local())
    monkeypatch.setattr(fetch, "_hold_until", 0.0)
    fetch._loads.clear()
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0, raising=False)
    monkeypatch.setattr(config, "GUMROAD_EXIT", "direct")
    monkeypatch.setattr(config, "GUMROAD_FALLBACK_EXITS", ("datacenter:isp", "residential:clean-fast"))
    yield w
    fetch._loads.clear()


def test_search_call_as_the_page_sends_it(world):
    world.answer(Resp(200, json.dumps(load("search_empty"))))
    fetch.fetch_search(3, query="notion", category="design/icons", tags=["a", "b"], file_types=["pdf"],
                       attributes=["product_type:script"], min_price=5, max_price=50, min_rating=4, sort="newest",
                       staff_picked=True, currency="usd")
    url, params, headers = world.calls[0]
    assert url == "https://gumroad.com/products/search"
    assert params == {"query": "notion", "taxonomy": "design/icons", "tags": "a,b", "filetypes": "pdf",
                      "taxonomy_attribute_filters": "product_type:script", "min_price": 5, "max_price": 50,
                      "rating": 4, "sort": "newest", "staff_picked": "true", "from": 73, "size": 36, "currency": "usd"}
    assert headers["referer"] == "https://gumroad.com/discover" and headers["accept"] == "application/json, text/html"
    assert world.exits == ["direct"]
    assert world.sessions[0].cookies == {}                 # each call is a first visit: the answer's cookies are let go


def test_store_call_goes_to_the_stores_own_host(world):
    world.answer(Resp(200, json.dumps(load("search_empty"))))
    fetch.fetch_search(1, store=STORE, seller_id="884995341358", section_id="abc==", sort="page_layout", currency="usd")
    url, params, headers = world.calls[0]
    assert url == STORE + "/products/search" and headers["referer"] == STORE + "/"
    assert params == {"sort": "page_layout", "user_id": "884995341358", "section_id": "abc==", "from": 1, "size": 36,
                      "currency": "usd"}


def test_a_failed_call_is_retried_and_not_found_is_not(world):
    world.answer(Resp(503), RuntimeError("timeout"), Resp(200, json.dumps(load("reviews_page_1"))))
    out = fetch.fetch_reviews(PRODUCT, "JXHARbLwFMXHRlCuDZojBQ==", 1)
    assert len(out["reviews"]) == 10 and len(world.calls) == 3
    assert world.calls[0][0] == "https://o365itpros.gumroad.com/product_reviews"
    assert world.calls[0][1] == {"product_id": "JXHARbLwFMXHRlCuDZojBQ==", "page": 1}
    assert world.exits == ["direct"] * 3 and len(world.sessions) == 3      # each retry on a fresh session
    assert [s.closed for s in world.sessions] == [True, True, False]
    world.calls.clear()
    world.answer(Resp(404, ""))
    with pytest.raises(NotFound):
        fetch.fetch_reviews(PRODUCT, "nope", 1)
    assert len(world.calls) == 1


def test_a_page_without_its_data_is_not_the_page(world):
    world.answer(Resp(200, "<html><title>Hold on</title></html>"))
    with pytest.raises(UpstreamError) as e:
        fetch.fetch_product_page(PRODUCT, "usd")
    assert "no page data" in str(e.value)
    world.calls.clear()
    world.answer(Resp(200, page("product_ebook"), url=PRODUCT + "?currency=usd"))
    link, html = fetch.fetch_product_page("https://gumroad.com/l/cdqkg", "usd")
    assert link == PRODUCT and 'data-page="' in html
    world.answer(Resp(200, page("product_landing"), url=PRODUCT))          # a page the seller built holds no data, and is real
    assert 'data-page="' not in fetch.fetch_product_page(PRODUCT, "usd")[1]
    world.answer(Resp(200, page("product_landing"), url=STORE + "/"))      # ... on a product address only
    with pytest.raises(UpstreamError):
        fetch.fetch_store_page(STORE, "usd")
    assert world.calls[0][1] == {"currency": "usd"} and world.calls[0][2]["sec-fetch-mode"] == "navigate"


def test_suggestions_call_is_the_search_boxs_partial_reload(world):
    world.answer(Resp(200, json.dumps(load("suggestions"))))
    fetch.fetch_suggestions("notion")
    url, params, headers = world.calls[0]
    assert url == "https://gumroad.com/discover" and params == {"query": "notion"}
    assert headers["x-inertia"] == "true" and headers["x-inertia-partial-data"] == "autocomplete_results"
    world.answer(Resp(200, json.dumps({"props": {}})))
    with pytest.raises(UpstreamError):
        fetch.fetch_suggestions("notion")


# ---- the exits ---------------------------------------------------------------------------

def test_product_addresses_past_the_first_exits_share_ride_the_fallback(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 3)
    monkeypatch.setattr(config, "GUMROAD_LOADS_WINDOW_S", 60)
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_ADDRESS", 15)
    world.answer(Resp(200, page("product_ebook"), url=PRODUCT))
    for _ in range(5):
        fetch.fetch_product_page(PRODUCT, "usd")
    assert world.exits == ["direct"] * 3 + ["datacenter:isp"] * 2
    world.answer(Resp(200, json.dumps(load("search_empty"))))
    fetch.fetch_search(1, query="x")                       # the search call is not counted: it stays on the first exit
    assert world.exits[-1] == "direct"
    fetch._loads.clear()                                   # the window has passed
    world.answer(Resp(200, page("product_ebook"), url=PRODUCT))
    fetch.fetch_product_page(PRODUCT, "usd")
    assert world.exits[-1] == "direct"


def test_a_link_through_the_main_host_counts_as_two_loads(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 3)
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_ADDRESS", 15)
    world.answer(Resp(200, page("product_ebook"), url=PRODUCT))
    fetch.fetch_product_page("https://gumroad.com/l/cdqkg", "usd")         # the main host redirects to the store: 2 loads
    world.answer(Resp(200, json.dumps(load("product_ebook_record"))))
    fetch.fetch_product_json(PRODUCT)                                       # 1 load: the share of 3 is used up
    fetch.fetch_product_json(PRODUCT)
    assert world.exits == ["direct", "direct", "datacenter:isp"]


def test_a_proxy_session_is_let_go_after_its_share_of_loads(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 0)             # the first exit takes no product address
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_ADDRESS", 2)
    world.answer(Resp(200, json.dumps(load("product_ebook_record"))))
    for _ in range(5):
        fetch.fetch_product_json(PRODUCT)
    assert world.exits == ["datacenter:isp"] * 5
    assert len(world.sessions) == 3 and [s.closed for s in world.sessions] == [True, True, False]


def test_a_refusal_on_the_first_exit_moves_every_call_to_the_fallback_for_a_while(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 15)
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_ADDRESS", 15)
    monkeypatch.setattr(config, "GUMROAD_BLOCK_HOLD_S", 30)
    challenge = Resp(429, "<title>Just a moment...</title>", {"cf-mitigated": "challenge"})
    world.answer(challenge, Resp(200, page("product_ebook"), url=PRODUCT))
    fetch.fetch_product_page(PRODUCT, "usd")
    assert world.exits == ["direct", "datacenter:isp"]
    world.answer(Resp(200, json.dumps(load("search_empty"))))
    fetch.fetch_search(1, query="x")
    assert world.exits[-1] == "datacenter:isp"             # the hold is for every call
    monkeypatch.setattr(fetch, "_hold_until", 0.0)         # the hold has run out
    fetch.fetch_search(1, query="x")
    assert world.exits[-1] == "direct"


def test_a_call_refused_on_the_fallback_goes_one_exit_further(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 0)
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_ADDRESS", 15)
    challenge = Resp(429, "", {"cf-mitigated": "challenge"})
    world.answer(challenge, Resp(200, json.dumps(load("product_ebook_record"))))
    fetch.fetch_product_json(PRODUCT)
    assert world.exits == ["datacenter:isp", "residential:clean-fast"]
    fetch.fetch_product_json(PRODUCT)
    assert world.exits[-1] == "datacenter:isp"             # the next call starts at the first fallback again
    world.exits.clear()
    world.answer(challenge)
    with pytest.raises(Blocked):
        fetch.fetch_product_json(PRODUCT)
    assert world.exits[0] == "datacenter:isp" and set(world.exits[1:]) == {"residential:clean-fast"}
    assert len(world.exits) == config.MAX_RETRIES


def test_a_fallback_exit_that_does_not_answer_is_left_for_the_next(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 0)
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_ADDRESS", 15)
    world.answer(RuntimeError("could not resolve the proxy"), Resp(200, json.dumps(load("product_ebook_record"))))
    fetch.fetch_product_json(PRODUCT)
    assert world.exits == ["datacenter:isp", "residential:clean-fast"]


def test_a_retry_takes_the_first_exit_as_soon_as_it_has_room(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 1)
    fetch._loads.append(fetch.time.monotonic())            # the first exit has had its share of the minute

    class Answers(list):
        def pop(self, index):
            fetch._loads.clear()                           # the minute passes while the fallback exit hangs
            return list.pop(self, index)
    world.responses = Answers([RuntimeError("could not resolve the proxy"),
                               Resp(200, json.dumps(load("product_ebook_record")))])
    fetch.fetch_product_json(PRODUCT)
    assert world.exits == ["datacenter:isp", "direct"]


def test_a_failure_that_is_no_refusal_is_retried_on_the_first_exit_and_holds_nobody(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 15)
    world.answer(RuntimeError("timeout"), Resp(200, json.dumps(load("product_ebook_record"))))
    fetch.fetch_product_json(PRODUCT)
    assert world.exits == ["direct", "direct"]
    world.answer(Resp(200, json.dumps(load("search_empty"))))
    fetch.fetch_search(1, query="x")
    assert world.exits[-1] == "direct"


def test_without_fallback_exits_everything_rides_the_first(world, monkeypatch):
    monkeypatch.setattr(config, "GUMROAD_FALLBACK_EXITS", ())
    monkeypatch.setattr(config, "GUMROAD_LOADS_PER_WINDOW", 1)
    world.answer(Resp(429, "", {"cf-mitigated": "challenge"}), Resp(200, json.dumps(load("product_ebook_record"))))
    for _ in range(3):
        fetch.fetch_product_json(PRODUCT)
    assert set(world.exits) == {"direct"} and len(world.exits) == 4
