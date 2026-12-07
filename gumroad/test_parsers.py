"""Offline tests for gumroad/parsers.py against the raw captures in
fixtures/ (taken 2026-12-05 through gumroad/fetch.py with currency=usd,
untrimmed; the pages are gzipped).

    python -m pytest gumroad/test_parsers.py -q
"""
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gumroad import parsers  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load(name):
    with open(os.path.join(FIXTURES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def page(name):
    with gzip.open(os.path.join(FIXTURES, name + ".html.gz"), "rt", encoding="utf-8") as f:
        return f.read()


def product(name, record=None):
    return parsers.parse_product(page(name), load(record) if record else None)


# ---- money -----------------------------------------------------------------------------

def test_money_is_a_number_of_the_currency_itself():
    assert parsers.money(4995, "usd") == 49.95
    assert parsers.money(12700, "USD") == 127
    assert parsers.money(1500, "jpy") == 1500             # the yen has no smaller unit
    assert parsers.money(250000, "vnd") == 250000
    assert parsers.money(16500000, "krw") == 165000       # the site counts the won in hundredths
    assert parsers.money(2409, "jpy", 1) == 2409 and parsers.money(5201, "usd", 100) == 52.01
    assert parsers.money(0, "usd") == 0
    assert parsers.money(None, "usd") is None and parsers.money("x", "usd") is None


def test_converted_price_is_null_when_the_site_shows_the_own_price():
    shown = {"buyer_currency_display": {"buyer_currency_shown": "usd", "product_currency": "usd",
                                        "buyer_local_price_cents": None, "rate": None, "display_mode": "default"}}
    assert parsers.converted_price(shown) is None
    assert parsers.converted_price({}) is None


# ---- search ----------------------------------------------------------------------------

def test_search_page():
    answer = parsers.parse_search(load("search_notion"))
    assert answer["total"] == 19710 and len(answer["products"]) == 36
    row = answer["products"][0]
    assert row == {
        "id": "rS7gSD0HH4dRnYrlzIQHkg==",
        "permalink": "hpqcg",
        "name": "Headquarters Notion Productivity Template",
        "link": "https://productivesetups.gumroad.com/l/headquarters",          # the site's tracking query is gone
        "type": "digital",
        "description": row["description"],
        "thumbnail": "https://public-files.gumroad.com/amydmj889wi1brzz5eeztpayq9ii",
        "price": 79,
        "original_price": None,
        "currency": "AUD",
        "sale_label": None,
        "is_pay_what_you_want": False,
        "recurrence": None,
        "duration_in_months": None,
        "converted_price": {"amount": 52.01, "original_amount": None, "currency": "USD",
                            "exchange_rate": 0.6583997987930215},
        "rating": {"average": 5.0, "count": 203},
        "is_sales_limited": False,
        "quantity_remaining": None,
        "seller": {"id": "3915531815605", "username": "productivesetups", "name": "Productive Setups",
                   "link": "https://productivesetups.gumroad.com",
                   "avatar": "https://public-files.gumroad.com/m8ls0womb4jilyjylxr3c8k779bw", "is_verified": False},
    }
    assert row["description"].startswith("Simplify Your Life and Accomplish More")
    assert all(r["link"] and "?" not in r["link"] for r in answer["products"])
    assert all(r["seller"]["link"] and "?" not in r["seller"]["link"] for r in answer["products"])
    limited = next(r for r in answer["products"] if r["name"] == "Complete Template Bundle")
    assert limited["is_sales_limited"] is True and limited["quantity_remaining"] == 4
    assert answer["facets"]["tags"][0] == {"name": "notion template", "count": 11356}
    assert answer["facets"]["file_types"] and answer["facets"]["attributes"] == []


def test_search_rows_in_a_currency_without_cents_and_on_sale():
    rows = parsers.parse_search(load("search_jpy"))["products"]
    assert len(rows) == 12
    assert rows[0]["price"] == 350 and rows[0]["currency"] == "USD"
    assert rows[0]["converted_price"] == {"amount": 56254, "original_amount": None, "currency": "JPY",
                                          "exchange_rate": 160.72506306}
    sale = next(r for r in rows if r["sale_label"] == "Sale")
    assert (sale["price"], sale["original_price"]) == (160, 399.99)
    assert sale["converted_price"]["amount"] == 25716 and sale["converted_price"]["original_amount"] == 64288


def test_search_of_staff_picks_is_a_short_list_with_its_own_facets():
    answer = parsers.parse_search(load("search_staff_picked"))
    assert answer["total"] == 49 and len(answer["products"]) == 36         # 49 picks: a second page of 13
    assert len({row["id"] for row in answer["products"]}) == 36
    row = answer["products"][0]
    assert (row["name"], row["price"], row["currency"]) == ("Graphic Guide to Residential Design (PDF Ebook)", 40, "USD")
    assert row["rating"] == {"average": 5.0, "count": 241} and row["seller"]["username"] == "luisfurushio"
    assert all("?" not in row["link"] for row in answer["products"])
    assert answer["facets"]["tags"][0] == {"name": "character design", "count": 5}
    assert len(answer["facets"]["file_types"]) == 8 and answer["facets"]["attributes"] == []


def test_search_facets_of_a_category_with_attributes():
    answer = parsers.parse_search(load("search_filters"))
    assert answer["total"] == 1 and answer["products"][0]["price"] == 2.99
    group = answer["facets"]["attributes"][0]
    assert (group["name"], group["label"]) == ("product_type", "Product type")
    assert {"key": "product_type:script", "label": "Script", "count": 1} in group["values"]
    assert "product_type:plugin_extension" in parsers.attribute_keys(load("search_filters"))


def test_search_without_results_and_past_the_end():
    empty = parsers.parse_search(load("search_empty"))
    assert empty == {"total": 0, "products": [], "facets": {"tags": [], "file_types": [], "attributes": []}}
    past = parsers.parse_search(load("search_past_end"))
    assert past["total"] == 4702 and past["products"] == []


def test_store_rows_take_the_seller_they_are_given():
    seller = {"id": "1", "username": "shop", "name": "Shop", "link": "https://shop.gumroad.com", "avatar": None,
              "is_verified": True}
    raw = {"total": 1, "products": [{"id": "a==", "permalink": "abc", "name": "A", "seller": None,
                                     "ratings": {"count": 0, "average": 0.0}, "price_cents": 5900,
                                     "currency_code": "usd", "url": "https://shop.gumroad.com/l/abc?layout=profile"}]}
    row = parsers.parse_search(raw, seller)["products"][0]
    assert row["seller"] is seller and row["link"] == "https://shop.gumroad.com/l/abc"
    assert row["rating"] == {"average": None, "count": 0} and row["description"] is None
    assert parsers.parse_search(raw)["products"][0]["seller"] is None


def test_suggestions():
    rows = parsers.parse_suggestions(load("suggestions"))
    assert len(rows) == 5
    assert rows[0] == {"name": "Headquarters Notion Productivity Template",
                       "link": "https://productivesetups.gumroad.com/l/headquarters",
                       "seller_name": "Productive Setups",
                       "thumbnail": "https://public-files.gumroad.com/amydmj889wi1brzz5eeztpayq9ii"}
    assert parsers.parse_suggestions(load("suggestions_none")) == []
    assert parsers.parse_suggestions({}) == []


# ---- product pages ---------------------------------------------------------------------

def test_product_ebook():
    p = product("product_ebook", "product_ebook_record")
    assert (p["id"], p["permalink"], p["custom_permalink"]) == ("JXHARbLwFMXHRlCuDZojBQ==", "cdqkg", "O365IT")
    assert p["link"] == "https://o365itpros.gumroad.com/l/O365IT" and p["type"] == "ebook"
    assert (p["price"], p["original_price"], p["currency"], p["converted_price"]) == (49.95, None, "USD", None)
    assert p["summary"].startswith("Four books:")
    assert p["description"].startswith("The Ultimate Guide to Planning") and "<" not in p["description"][:400]
    assert p["rating"]["average"] == 5.0 and p["rating"]["count"] == 38
    assert p["rating"]["distribution"][0] == {"stars": 5, "percent": 97}
    assert p["rating"]["distribution"][-1] == {"stars": 1, "percent": 0}
    assert p["covers"][0]["is_main"] is True and p["covers"][0]["file_type"] == "png"
    assert (p["covers"][0]["width"], p["covers"][0]["original_width"]) == (670, 1000)
    assert {"name": "Pages", "value": "1000"} in p["attributes"]
    assert p["files"] == {"count": 8, "total_size_bytes": 99193668, "formats": ["EPUB", "PDF"]}
    assert p["isbns"] == ["9798182132220", "979-8-90514-905-4"]
    assert p["seller"] == {
        "id": "4445564572393", "username": "o365itpros", "name": "Office 365 for IT Pros",
        "link": "https://o365itpros.gumroad.com",
        "avatar": "https://public-files.gumroad.com/40ioerlztecsf4ztlczil27a49ru", "is_verified": True,
        "social": {"x": "https://x.com/12Knocksinna", "youtube": None},
        "rating": {"average": 5.0, "count": 104}, "rated_products_count": 3}
    assert (p["created_at"], p["updated_at"]) == ("2026-06-29T10:07:14Z", "2026-11-30T18:16:28Z")
    assert p["sales_count"] is None and p["discount"] is None and p["options"] == [] and p["collaborator"] is None
    assert p["is_published"] is True and p["is_physical"] is False and p["is_pay_what_you_want"] is False


def test_product_without_its_record_has_no_dates():
    p = product("product_ebook")
    assert p["created_at"] is None and p["updated_at"] is None and p["price"] == 49.95


def test_product_never_carries_the_sellers_analytics_ids():
    text = json.dumps(product("product_physical"))
    assert "G-1TB0Q9TZ6D" not in text and "analytics" not in text


def test_membership_is_priced_from_its_cheapest_tier():
    p = product("product_membership", "product_membership_record")
    assert p["type"] == "membership" and p["is_tiered_membership"] is True and p["is_recurring_billing"] is True
    assert (p["price"], p["recurrence"]) == (127, "monthly")
    assert [(r["recurrence"], r["price"]) for r in p["recurrences"]][:4] == [
        ("monthly", 127), ("quarterly", 343), ("biannually", 648), ("yearly", 1295)]
    tier = p["options"][0]
    assert tier["name"] == "Core Access" and tier["price"] == 127
    assert tier["prices"][0] == {"recurrence": "monthly", "price": 127, "suggested_price": None}
    assert p["refund_policy"]["title"] == "7-day money back guarantee"
    assert p["refund_policy"]["text"].startswith("Once you receive the link") and "<p>" not in p["refund_policy"]["text"]
    assert p["created_at"] == "2021-06-14T15:52:19Z"


def test_bundle_lists_its_products():
    p = product("product_bundle")
    assert p["type"] == "bundle" and p["price"] == 149 and p["rating"] == {"average": None, "count": 0, "distribution": []}
    first = p["bundle_products"][0]
    assert first == {"id": "rS7gSD0HH4dRnYrlzIQHkg==", "name": "Headquarters Notion Productivity Template",
                     "link": "https://productivesetups.gumroad.com/l/headquarters", "type": "digital",
                     "thumbnail": "https://public-files.gumroad.com/amydmj889wi1brzz5eeztpayq9ii", "price": 79,
                     "currency": "AUD", "quantity": 1, "variant": None, "rating": {"average": 5.0, "count": 203}}
    assert p["description_images"] == ["https://public-files.gumroad.com/gnzwygrxqpmbwdy1uhhe1z59yn58"]
    assert p["refund_policy"] == {"title": "No refunds allowed", "text": None, "updated_at": "2025-04-12"}


def test_physical_product_with_versions():
    p = product("product_physical")          # the page of a product opened inside its store (Products/Profile/Show)
    assert p["is_physical"] is True and p["type"] == "physical" and p["price"] == 34
    assert [o["name"] for o in p["options"]][:2] == ["S - Black", "M - Black"]
    assert p["options"][0]["price"] == 34 and p["options"][0]["price_difference"] == 0 and p["options"][0]["prices"] == []
    assert len(p["covers"]) == 2 and p["seller"]["rated_products_count"] == 44


def test_pay_what_you_want_sales_count_and_licence():
    free = product("product_pwyw")
    assert free["is_pay_what_you_want"] is True and free["price"] == 0 and free["covers"] == []
    assert free["is_streamable"] is True and free["files"]["formats"] == ["MP4"]
    sold = product("product_sales_count")
    assert sold["sales_count"] == 31558 and sold["is_licensed"] is True and sold["custom_permalink"] is None
    assert sold["refund_policy"]["text"] == "This software is non-refundable."


def test_product_in_another_currency_is_converted():
    p = product("product_converted")
    assert (p["price"], p["currency"]) == (79, "AUD")
    assert p["converted_price"] == {"amount": 52.01, "original_amount": None, "currency": "USD",
                                    "exchange_rate": 0.6583997987930215}
    assert len(p["description_images"]) > 3


def test_product_on_sale_shows_the_price_after_the_offer():
    p = product("product_sale")
    assert (p["price"], p["original_price"], p["sale_label"]) == (160, 399.99, "Sale")
    assert p["discount"] == {"code": "black", "type": "percent", "percent": 60, "amount": None, "expires_at": None,
                             "minimum_quantity": None, "minimum_amount": None, "duration_in_billing_cycles": None}


def test_offer_is_taken_off_the_way_the_page_does_it():
    def offer(**discount):
        return {"valid": True, "code": "x", "discount": discount}
    # the page rounds what it takes off (a half goes up), then the rest: $49.95 at 50% is $24.97
    assert parsers._discounted_cents(4995, offer(type="percent", percents=50)) == 2497
    assert parsers._discounted_cents(39999, offer(type="percent", percents=60)) == 16000
    assert parsers._discounted_cents(4995, offer(type="fixed", cents=1000)) == 3995
    assert parsers._discounted_cents(500, offer(type="fixed", cents=1000)) == 0
    # an offer for two or more, or from an amount above the price, is not taken off the price of one
    assert parsers._discounted_cents(4995, offer(type="percent", percents=50, minimum_quantity=2)) == 4995
    assert parsers._discounted_cents(4995, offer(type="percent", percents=50, minimum_quantity=1)) == 2497
    assert parsers._discounted_cents(4995, offer(type="percent", percents=50, minimum_amount_cents=5000)) == 4995
    assert parsers._discounted_cents(4995, offer(type="percent", percents=50, minimum_amount_cents=4995)) == 2497
    assert parsers._discounted_cents(4995, {"valid": False, "discount": {"type": "percent", "percents": 50}}) == 4995
    assert parsers._discounted_cents(4995, None) == 4995 and parsers._discounted_cents(None, None) is None


def test_converted_price_is_of_the_price_the_page_shows():
    local = {"buyer_currency_display": {"buyer_currency_shown": "inr", "product_currency": "usd",
                                        "buyer_local_price_cents": 0, "rate": 92.984944, "display_mode": "buyer_local"},
             "buyer_currency": "inr", "buyer_local_currency_rate": 92.984944,
             "buyer_local_currency_subunit_to_unit": 100, "buyer_local_price_cents": 0}
    # a membership priced by its tiers: the site converts the product's own price, which is 0
    # (theaccountantguy.gumroad.com/l/pdfoutputmonthly, 2026-12-05; its search row says 83686)
    tiered = parsers.product_core({
        "id": "thI7jQT6hf_oTT9BOWhDXg==", "permalink": "kulex", "currency_code": "usd", "price_cents": 0,
        "is_tiered_membership": True, "recurrences": {"default": "monthly", "enabled": [
            {"recurrence": "monthly", "price_cents": 0, "id": "dNFsAPIYKyD0NgtBqzasWA=="}]},
        "options": [{"id": "MObLyCLFx9gRJnXd0_Tm3w==", "name": "Hobby Plan", "price_difference_cents": 0,
                     "recurrence_price_values": {"monthly": {"price_cents": 900, "suggested_price_cents": None}}}],
        **local})
    assert tiered["price"] == 9
    assert tiered["converted_price"] == {"amount": 836.86, "original_amount": None, "currency": "INR",
                                         "exchange_rate": 92.984944}
    # a page's own offer: the site converts the price before it
    priced = {"id": "a==", "permalink": "abc", "currency_code": "usd", "price_cents": 39999, **local,
              "buyer_local_price_cents": 3719305,
              "buyer_currency_display": {**local["buyer_currency_display"], "buyer_local_price_cents": 3719305}}
    plain = parsers.product_core(priced)
    assert plain["price"] == 399.99 and plain["converted_price"]["amount"] == 37193.05
    assert plain["converted_price"]["original_amount"] is None
    sale = parsers.product_core(priced, {"valid": True, "code": "black", "discount": {"type": "percent", "percents": 60}})
    assert (sale["price"], sale["original_price"]) == (160, 399.99)
    assert (sale["converted_price"]["amount"], sale["converted_price"]["original_amount"]) == (14877.59, 37193.05)
    # a product in a currency without cents: the rate is from smallest unit to smallest unit
    yen = {**priced, "buyer_local_currency_rate": 1.6072506306, "buyer_local_currency_subunit_to_unit": 1,
           "buyer_currency_display": {**priced["buyer_currency_display"], "buyer_currency_shown": "jpy",
                                      "rate": 160.72506306, "buyer_local_price_cents": 64288}}
    sale = parsers.product_core(yen, {"valid": True, "code": "black", "discount": {"type": "percent", "percents": 60}})
    assert sale["converted_price"] == {"amount": 25716, "original_amount": 64288, "currency": "JPY",
                                       "exchange_rate": 160.72506306}     # what the search row of that product says


def test_a_page_of_the_sellers_own_making_is_read_from_the_products_record():
    html, record = page("product_landing"), load("product_landing_record")
    assert parsers.is_custom_page(html) and not parsers.is_custom_page(page("product_ebook"))
    product = parsers.parse_product(html, record)
    assert list(product) == list(parsers.parse_product(page("product_ebook"), load("product_ebook_record")))
    assert product["has_custom_page"] is True
    assert (product["id"], product["permalink"], product["custom_permalink"]) == (
        "dbX0cXLP3GuQPR5SqPsypg==", "hqvpqv", "thelightlaneconstellation")      # the permalink stands in the frame's address
    assert product["link"] == "https://lightlanehomeopathy.gumroad.com/l/thelightlaneconstellation"
    assert (product["price"], product["currency"], product["original_price"]) == (99, "USD", None)
    assert product["description"].startswith("Your homeopathy study and practice, connected.")
    assert product["rating"]["count"] == 8 and product["rating"]["distribution"][0] == {"stars": 5, "percent": 100}
    assert product["covers"][0]["is_main"] is None and product["covers"][0]["original_width"] == 1280
    assert product["refund_policy"]["title"] == "No refunds allowed" and product["refund_policy"]["updated_at"] == "2026-07-20"
    assert product["seller"]["username"] == "lightlanehomeopathy" and product["seller"]["rating"] == {"average": None, "count": None}
    assert (product["created_at"], product["updated_at"]) == ("2025-10-22T21:27:17Z", "2026-10-31T04:16:54Z")
    # what only the site's own page shows is unknown here, not false
    assert product["files"] is None and product["is_licensed"] is None and product["discount"] is None
    assert product["converted_price"] is None
    # without the record there is nothing to read
    assert parsers.parse_product(html, None) is None
    assert parsers.parse_product(page("product_ebook"), load("product_ebook_record"))["has_custom_page"] is False


def test_a_page_that_is_no_product_is_none():
    assert parsers.parse_product(page("store_about")) is None
    assert parsers.parse_product("<html><title>Page not found (404) - Gumroad</title></html>") is None
    assert parsers.parse_product(None) is None


# ---- reviews ---------------------------------------------------------------------------

def test_reviews_page():
    answer = parsers.parse_reviews(load("reviews_page_1"))
    assert answer["total_pages"] == 2 and len(answer["reviews"]) == 10
    assert answer["reviews"][0] == {
        "id": "sJynFNfU-vKWxQw993I_cA==", "rating": 5,
        "text": "Another great update to THE Microsoft 365 book(s). Thanks you for hard work.",
        "date": "2026-11-03T05:46:51Z",
        "reviewer": {"name": "Marcus Rowell",
                     "avatar": "https://assets.gumroad.com/images/gumroad-default-avatar-5.png"},
        "seller_response": None, "video": None}
    dates = [r["date"] for r in answer["reviews"]]
    assert dates == sorted(dates, reverse=True)                    # newest first, as the site sends them
    assert parsers.parse_reviews(load("reviews_past_end")) == {"reviews": [], "total_pages": 2}


def test_review_with_the_sellers_answer():
    raw = {"pagination": {"pages": 1, "page": 1}, "reviews": [
        {"id": "r1", "rating": 4, "message": "Good\n", "rater": {"name": "A", "avatar_url": None},
         "created_at": "2026-01-02T03:04:05Z", "response": {"message": "Glad it helped you! <3"},
         "video": {"id": "v1", "thumbnail_url": "https://t/1.jpg"}}]}
    row = parsers.parse_reviews(raw)["reviews"][0]
    assert row["seller_response"] == "Glad it helped you! <3" and row["text"] == "Good"
    assert row["video"] == {"id": "v1", "thumbnail": "https://t/1.jpg"}


# ---- stores ----------------------------------------------------------------------------

def test_store_with_many_sections():
    s = parsers.parse_store(page("store_sections"))
    assert (s["id"], s["username"], s["link"]) == ("884995341358", "notion4agencies", "https://notion4agencies.gumroad.com")
    assert s["bio"].startswith("Premium Notion systems") and s["is_verified"] is False
    assert s["rating"] == {"average": None, "count": None} and s["rated_products_count"] is None
    assert (s["website"], s["email"], s["emails"]) == (None, None, [])
    assert s["tabs"][0]["name"] == "New page" and len(s["tabs"][0]["section_ids"]) == 9
    assert [x["id"] for x in s["sections"]] == s["tabs"][0]["section_ids"]          # in the order of the page
    assert s["sections"][0]["type"] == "subscribe" and s["sections"][0]["products_count"] is None
    core = s["sections"][1]
    assert core == {"id": "25vJOmuqEybAPSkNO3OxaA==", "type": "products", "title": "CORE SYSTEMS", "tab": "New page",
                    "default_sort": "highest_rated", "products_count": 42, "posts_count": None, "text": None,
                    "product": None}
    whole = s["sections"][-1]
    assert (whole["title"], whole["default_sort"], whole["products_count"]) == (None, "default", 148)
    assert "analytics" not in json.dumps(s)


def test_store_about_text_gives_the_website_and_the_email():
    s = parsers.parse_store(page("store_about"))
    assert s["website"] == "http://themattbio.com" and s["email"] == "hello@themattbio.com"
    assert s["emails"] == ["hello@themattbio.com"]
    assert s["social"] == {"x": "https://x.com/themattbio", "youtube": None}
    assert s["rating"] == {"average": 4.9, "count": 1646} and s["rated_products_count"] == 45
    about = next(x for x in s["sections"] if x["type"] == "rich_text")
    assert about["tab"] == "About"
    assert about["text"] == "Digital Product Dealer™\nSite: themattbio.com\nContact: hello@themattbio.com"
    assert s["posts_count"] == 44 and s["posts"][0] == {
        "id": "v5RsQBHL3UIwxj3dSk1i9Q==", "title": "Pre-Order LIVE: Notion Shopify Kit 🛍️",
        "slug": "pre-order-live-notion-shopify-kit",
        "link": "https://mrbio.gumroad.com/p/pre-order-live-notion-shopify-kit", "published_at": "2024-08-08T14:06:07Z"}
    assert "G-1TB0Q9TZ6D" not in json.dumps(s)                  # the seller's analytics id stays out


def test_store_bio_names_a_website_and_features_a_product():
    s = parsers.parse_store(page("store_featured"))
    assert s["website"] == "https://heyismail.co" and s["email"] is None
    featured = next(x for x in s["sections"] if x["type"] == "featured_product")
    assert featured["product"]["name"] == "Buy me a Coffee ☕" and featured["product"]["type"] == "coffee"
    assert featured["product"]["link"] == "https://heyismail.gumroad.com/l/dbgbf" and featured["product"]["price"] == 0
    assert sum(1 for x in s["sections"] if x["type"] == "products") == 9


def test_store_posts():
    s = parsers.parse_store(page("store_posts"))
    assert s["username"] == "gumroad" and s["is_verified"] is True and s["posts_count"] == 168 == len(s["posts"])
    assert s["posts"][0]["link"] == ("https://gumroad.gumroad.com/p/"
                                     "updated-oss-hackathon-extended-to-sept-15-100k-grand-prize")
    assert s["website"] is None                                   # a link into the site itself is nobody's website


def test_a_page_that_is_no_store_is_none():
    assert parsers.parse_store(page("product_ebook")) is None
    assert parsers.parse_store("<html></html>") is None


def test_contact_links():
    website, emails, social = parsers.contact_links(
        ["Mail me: Hi@Example.com. Shop at www.example.com/shop, more on instagram.com/me",
         "Uses Node.js and v2.0 of things, see my.store"],
        ["mailto:sales@example.com?subject=x", "https://gumroad.com/discover", "https://x.com/me", "tel:+1"],
        own_host="me.gumroad.com")
    assert website == "https://www.example.com"
    assert emails == ["hi@example.com", "sales@example.com"]
    assert social == {"x": "https://x.com/me", "instagram": "https://instagram.com/me"}
    assert parsers.contact_links([None, ""], []) == (None, [], {})
    assert parsers.contact_links(["built with Node.js, v2.0"], [])[0] is None


def test_rich_text():
    doc = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "Line one"}, {"type": "hardBreak"},
                                          {"type": "text", "text": "two", "marks": [
                                              {"type": "link", "attrs": {"href": "https://a.example"}}]}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "item"}]}]}]},
        {"type": "image", "attrs": {"src": "https://img.example/1.png"}}]}
    assert parsers.rich_text(doc) == ("Line one\ntwo\n- item", ["https://a.example", "https://img.example/1.png"])
    assert parsers.rich_text(None) == (None, [])


# ---- categories ------------------------------------------------------------------------

def test_categories():
    rows = parsers.parse_categories(page("discover"))
    assert len(rows) == 365 and sum(1 for r in rows if r["level"] == 1) == 18
    assert rows[0] == {"id": "54", "name": "Drawing & Painting", "slug": "drawing-and-painting",
                       "path": "drawing-and-painting", "link": "https://gumroad.com/drawing-and-painting",
                       "parent_path": None, "level": 1, "children_count": 3}
    deep = next(r for r in rows if r["path"] == "drawing-and-painting/digital-illustration/illustration-brushes/blender")
    assert deep["level"] == 4 and deep["parent_path"] == "drawing-and-painting/digital-illustration/illustration-brushes"
    paths = [r["path"] for r in rows]
    assert len(set(paths)) == 365
    for row in rows:                                               # a parent always stands before its children
        assert row["parent_path"] is None or paths.index(row["parent_path"]) < paths.index(row["path"])
    assert parsers.parse_categories(page("product_ebook")) is None
