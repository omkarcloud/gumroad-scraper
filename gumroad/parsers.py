"""Pure parsers for /gumroad/*: the site's answers -> clean snake_case
records. No network.

What the site sends, and what becomes of it:

  money        every price is a whole number of the currency's smallest
               unit (`price_cents`: 4995 = $49.95; the yen and the dong have
               none, so 1500 = ¥1500). Here a price is a number of the
               currency itself, beside its `currency` code.
  conversion   the site shows a visitor the price in their own currency
               when it converts that product (`buyer_currency_display`):
               `converted_price`, null when the site shows the product's own
               price.
  links        the site adds its own tracking to the links it hands out
               (?layout=discover&recommended_by=search): dropped.
  text         descriptions are HTML, a store's About section is a rich-text
               document: both become plain text.
  pages        a page's data is the Inertia page object in its root element
               (scraper_utils.pages.inertia_page).
  own pages    a seller may replace a product's page with a page of their
               own making (the site shows it in a frame). Such a page
               carries no data: the product is read from the site's JSON
               of it, which lacks what only the standard page shows (the
               files, a bundle's products, the offer the page applies, the
               licence flags, the seller's own rating, the converted
               price): those are null there, and `has_custom_page` says so.

A parser answers None when the page is not the kind it reads.
"""
import json
import math
import re
from urllib.parse import urlparse

from gumroad.refs import ROOT_DOMAIN, SINGLE_UNIT_CURRENCIES, SITE, STORE_LAYOUT_SORT
from scraper_utils.dates import iso_datetime, iso_day
from scraper_utils.links import website_of
from scraper_utils.pages import inertia_page
from scraper_utils.text import clean, emails_in, html_to_text, lower_snake, multiline
from scraper_utils.values import amount, as_dict, as_list, bool_or_none, count, g, num, number, rating, to_int

# ---- small pieces ----------------------------------------------------------------------


def _link(value):
    """A link without the query the site adds and without a closing slash."""
    text = clean(value)
    if not text or not text.startswith("http"):
        return None
    return text.split("?")[0].split("#")[0].rstrip("/")


def _currency(value):
    text = clean(value)
    return text.upper() if text else None


def money(cents, currency, subunit=None):
    """The site's smallest-unit amount -> the amount in the currency itself
    (4995, 'usd' -> 49.95; 1500, 'jpy' -> 1500). `subunit` is the number of
    smallest units in one unit when the site names it. None for None / junk."""
    value = num(cents)
    if value is None:
        return None
    if not subunit:
        subunit = 1 if (currency or "").lower() in SINGLE_UNIT_CURRENCIES else 100
    return amount(value / subunit)


def _js_round(value):
    """A number rounded the way the site's scripts do it (Math.round: a half goes up)."""
    return math.floor(value + 0.5)


def converted_price(raw, shown_cents=None, shown_original_cents=None):
    """The price the site shows the visitor in the currency asked for ->
    {amount, original_amount, currency, exchange_rate}; None when the site
    shows the product's own price (it converts some products only).
    `shown_cents` is the price a page shows, in the product's own smallest
    unit, when it is not the `price_cents` the site converted itself (a
    membership priced by its tiers stands there as 0, and a page's own offer
    is not taken off): the page converts that one at the site's rate, and so
    does this (`shown_original_cents`: the price before the offer)."""
    display = as_dict(raw.get("buyer_currency_display"))
    currency = clean(display.get("buyer_currency_shown"))
    cents = display.get("buyer_local_price_cents")
    if display.get("display_mode") != "buyer_local" or not currency or cents is None:
        return None
    subunit = to_int(raw.get("buyer_local_currency_subunit_to_unit"))
    original_cents = raw.get("buyer_local_original_price_cents")
    rate = num(raw.get("buyer_local_currency_rate"))        # smallest unit to smallest unit
    if shown_cents is not None and rate is not None:
        cents = _js_round(shown_cents * rate)
        original_cents = _js_round(shown_original_cents * rate) if shown_original_cents is not None else None
    return {
        "amount": money(cents, currency, subunit),
        "original_amount": money(original_cents, currency, subunit),
        "currency": currency.upper(),
        "exchange_rate": num(display.get("rate")),
    }


def _rating(raw):
    """{count, average} -> {average, count}: no average without a rating."""
    raw = as_dict(raw)
    return {"average": rating(raw.get("average")), "count": count(raw.get("count"))}


def _username(link):
    """A store's username from its address; None for the store of a seller
    without one (its address carries the seller id) and for another link."""
    host = (urlparse(link or "").hostname or "").lower()
    if not host.endswith("." + ROOT_DOMAIN):
        return None
    name = host[: -len(ROOT_DOMAIN) - 1]
    return None if not name or name.isdigit() else name


def seller_brief(raw):
    """The seller of a product row or a product page -> {id, username,
    name, link, avatar, is_verified}. None when the row carries none (the
    rows of a store's own list)."""
    if not isinstance(raw, dict) or not raw:
        return None
    link = _link(raw.get("profile_url"))
    return {
        "id": clean(raw.get("id")),
        "username": _username(link),
        "name": clean(raw.get("name")),
        "link": link,
        "avatar": clean(raw.get("avatar_url")),
        "is_verified": bool_or_none(raw.get("is_verified")),
    }


# ---- product rows ----------------------------------------------------------------------

def product_row(raw, seller=None):
    """One product of a search answer or of a store's list. `seller` fills
    the seller of a store's rows, which the site leaves out there."""
    currency = clean(raw.get("currency_code"))
    return {
        "id": clean(raw.get("id")),
        "permalink": clean(raw.get("permalink")),
        "name": clean(raw.get("name")),
        "link": _link(raw.get("url")),
        "type": clean(raw.get("native_type")),
        "description": clean(raw.get("description")),
        "thumbnail": clean(raw.get("thumbnail_url")),
        "price": money(raw.get("price_cents"), currency),
        "original_price": money(raw.get("original_price_cents"), currency),
        "currency": _currency(currency),
        "sale_label": clean(raw.get("sale_label")),
        "is_pay_what_you_want": bool_or_none(raw.get("is_pay_what_you_want")),
        "recurrence": clean(raw.get("recurrence")),
        "duration_in_months": to_int(raw.get("duration_in_months")),
        "converted_price": converted_price(raw),
        "rating": _rating(raw.get("ratings")),
        "is_sales_limited": bool_or_none(raw.get("is_sales_limited")),
        "quantity_remaining": to_int(raw.get("quantity_remaining")),
        "seller": seller_brief(raw.get("seller")) or seller,
    }


def facets(payload):
    """The refinements a search answer offers: the tags and file types of
    its products with their counts, and the category's own attributes
    (their `key` is what the `attributes` param takes)."""
    def counted(rows):
        return [{"name": clean(r.get("key")), "count": count(r.get("doc_count"))}
                for r in as_list(rows) if isinstance(r, dict) and clean(r.get("key"))]

    attributes = []
    for group in as_list(payload.get("taxonomy_attributes_data")):
        if not isinstance(group, dict):
            continue
        attributes.append({
            "name": clean(group.get("name")),
            "label": clean(group.get("label")),
            "values": [{"key": clean(f.get("key")), "label": clean(f.get("label")), "count": count(f.get("doc_count"))}
                       for f in as_list(group.get("filters")) if isinstance(f, dict) and clean(f.get("key"))],
        })
    return {"tags": counted(payload.get("tags_data")), "file_types": counted(payload.get("filetypes_data")),
            "attributes": attributes}


def attribute_keys(payload):
    """Every attribute key a search answer offers ('product_type:script')."""
    return [value["key"] for group in facets(payload)["attributes"] for value in group["values"]]


def parse_search(payload, seller=None):
    """The search call's answer -> {total, products, facets}."""
    return {
        "total": count(payload.get("total")),
        "products": [product_row(r, seller) for r in as_list(payload.get("products")) if isinstance(r, dict)],
        "facets": facets(payload),
    }


# ---- suggestions -----------------------------------------------------------------------

def parse_suggestions(payload):
    """The search box's answer -> the products it suggests."""
    rows = g(payload, "props", "autocomplete_results", "products")
    return [{
        "name": clean(r.get("name")),
        "link": _link(r.get("url")),
        "seller_name": clean(r.get("seller_name")),
        "thumbnail": clean(r.get("thumbnail_url")),
    } for r in as_list(rows) if isinstance(r, dict) and clean(r.get("name"))]


# ---- a product page --------------------------------------------------------------------

_IMG_RE = re.compile(r'<img\b[^>]*?\bsrc="([^"]+)"', re.I)
_LD_JSON_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I)

# the site's list of shares runs from one star to five
_STARS = (1, 2, 3, 4, 5)


def _stars(raw):
    """[share of 1 star, ..., share of 5 stars] -> [{stars, percent}], five
    stars first. [] when the product has no rating."""
    shares = as_list(as_dict(raw).get("percentages"))
    if len(shares) != len(_STARS) or not count(as_dict(raw).get("count")):
        return []
    return [{"stars": stars, "percent": number(share)} for stars, share in reversed(list(zip(_STARS, shares)))]


def _cover(raw, main_id):
    return {
        "id": clean(raw.get("id")),
        "type": clean(raw.get("type")),
        "file_type": clean(raw.get("filetype")),
        "link": clean(raw.get("url")),
        "original_link": clean(raw.get("original_url")),
        "thumbnail": clean(raw.get("thumbnail")),
        "width": to_int(raw.get("width")),
        "height": to_int(raw.get("height")),
        "original_width": to_int(raw.get("native_width")),
        "original_height": to_int(raw.get("native_height")),
        "is_main": (raw.get("id") == main_id) if main_id else None,      # None: the site did not say which one
    }


def _files(raw):
    """{formats, total_size, count} -> the files a buyer gets; None when
    the site names none."""
    if not isinstance(raw, dict):
        return None
    return {"count": to_int(raw.get("count")), "total_size_bytes": to_int(raw.get("total_size")),
            "formats": [f for f in (clean(x) for x in as_list(raw.get("formats"))) if f]}


def _option(raw, currency, base_cents, default_recurrence, files):
    """One version / tier of a product. A membership tier has a price per
    billing period; any other option adds its difference to the product's
    price."""
    by_period = as_dict(raw.get("recurrence_price_values"))
    prices = [{"recurrence": period, "price": money(as_dict(v).get("price_cents"), currency),
               "suggested_price": money(as_dict(v).get("suggested_price_cents"), currency)}
              for period, v in by_period.items()]
    if by_period:
        price = money(as_dict(by_period.get(default_recurrence)).get("price_cents"), currency)
    else:
        difference = num(raw.get("price_difference_cents"))
        price = money((num(base_cents) or 0) + (difference or 0), currency) if base_cents is not None else None
    return {
        "id": clean(raw.get("id")),
        "name": clean(raw.get("name")),
        "description": multiline(raw.get("description")),
        "price": price,
        "price_difference": money(raw.get("price_difference_cents"), currency),
        "prices": prices,
        "is_pay_what_you_want": bool_or_none(raw.get("is_pwyw")),
        "quantity_left": to_int(raw.get("quantity_left")),
        "duration_in_minutes": to_int(raw.get("duration_in_minutes")),
        "files": _files(as_dict(files).get(raw.get("id"))),
    }


def _recurrences(raw, options, currency):
    """The billing periods of a subscription -> [{recurrence, price}]. A
    membership with tiers prices each period per tier, so the period's
    price is its cheapest tier's."""
    out = []
    for row in as_list(as_dict(raw).get("enabled")):
        if not isinstance(row, dict):
            continue
        period = clean(row.get("recurrence"))
        cents = num(row.get("price_cents"))
        tier_cents = [num(g(o, "recurrence_price_values", period, "price_cents")) for o in options]
        tier_cents = [c for c in tier_cents if c is not None]
        if not cents and tier_cents:
            cents = min(tier_cents)
        out.append({"id": clean(row.get("id")), "recurrence": period, "price": money(cents, currency)})
    return out


def _discount(raw, currency):
    """The offer the page applies by itself -> {code, type, percent,
    amount, ...}; None without one."""
    raw = as_dict(raw)
    discount = as_dict(raw.get("discount"))
    if raw.get("valid") is not True or not discount:
        return None
    kind = clean(discount.get("type"))
    return {
        "code": clean(raw.get("code")),
        "type": kind,
        "percent": number(discount.get("percents")) if kind == "percent" else None,
        "amount": money(discount.get("cents"), currency) if kind != "percent" else None,
        "expires_at": iso_datetime(discount.get("expires_at")),
        "minimum_quantity": to_int(discount.get("minimum_quantity")),
        "minimum_amount": money(discount.get("minimum_amount_cents"), currency),
        "duration_in_billing_cycles": to_int(discount.get("duration_in_billing_cycles")),
    }


def _discounted_cents(cents, offer):
    """The price once the page's own offer (its raw `discount_code`) is
    taken off, in the smallest unit: the page's own arithmetic. An offer
    that starts at a quantity above one, or at an amount above the price,
    is not taken off the price of one."""
    cents = num(cents)
    discount = as_dict(as_dict(offer).get("discount"))
    if cents is None or as_dict(offer).get("valid") is not True or not discount:
        return cents
    if (num(discount.get("minimum_quantity")) or 0) > 1 or cents < (num(discount.get("minimum_amount_cents")) or 0):
        return cents
    if discount.get("type") == "percent":
        percent = num(discount.get("percents"))
        if percent is None:
            return cents
        off = _js_round(cents * (percent / 100))        # the site rounds what it takes off, not what is left
        return max(_js_round(cents - off), 0)
    off = num(discount.get("cents"))
    return _js_round(max(cents - off, 0)) if off is not None else cents


def _bundle_product(raw):
    currency = clean(raw.get("currency_code"))
    return {
        "id": clean(raw.get("id")),
        "name": clean(raw.get("name")),
        "link": _link(raw.get("url")),
        "type": clean(raw.get("native_type")),
        "thumbnail": clean(raw.get("thumbnail_url")),
        "price": money(raw.get("price"), currency),
        "currency": _currency(currency),
        "quantity": to_int(raw.get("quantity")),
        "variant": clean(g(raw, "variant", "name")) if isinstance(raw.get("variant"), dict) else clean(raw.get("variant")),
        "rating": _rating(raw.get("ratings")),
    }


def _refund_policy(raw):
    if not isinstance(raw, dict):
        return None
    return {"title": clean(raw.get("title")), "text": html_to_text(raw.get("fine_print")),
            "updated_at": iso_day(raw.get("updated_at"))}


def _social(profile):
    """The accounts a seller's profile names -> {x, youtube}."""
    handle = clean(profile.get("twitter_handle"))
    channel = clean(profile.get("youtube_channel_id"))
    return {"x": f"https://x.com/{handle.lstrip('@')}" if handle else None,
            "youtube": f"https://www.youtube.com/channel/{channel}" if channel else None}


def _reputation(raw):
    """A seller's rating over the whole store -> ({average, count}, the
    number of products it is counted over)."""
    raw = as_dict(raw)
    return _rating(raw), to_int(raw.get("products_count"))


def _isbns(html):
    """The ISBNs a book's page names in its structured data, in order."""
    found = []
    for body in _LD_JSON_RE.findall(html or ""):
        try:
            data = json.loads(body)
        except ValueError:
            continue
        for item in as_list(as_dict(data).get("workExample")):
            isbn = clean(as_dict(item).get("isbn"))
            if isbn and isbn not in found:
                found.append(isbn)
    return found


def _custom_permalink(link, permalink):
    """The name the seller gave the link, when it is not the permalink."""
    name = (link or "").rstrip("/").rsplit("/", 1)[-1]
    return name if name and name != permalink else None


# A product page its seller built: the site shows it in this frame, around no page data.
_LANDING_RE = re.compile(r'<iframe\b[^>]*\bid="gumroad-landing-frame"[^>]*?\bsrc="/l/([A-Za-z0-9_-]+)/landing/embed"', re.S)


def is_custom_page(html):
    """True for a product page that is the seller's own making."""
    return bool(_LANDING_RE.search(html or ""))


def _record_as_page_product(html, record):
    """The site's JSON of a product, shaped like the `product` of a page's
    data (most keys are the same in both). The record names the product by
    the seller's own link name; the permalink stands in the frame's address."""
    found = _LANDING_RE.search(html or "")
    if not found or not isinstance(record, dict) or not record.get("id"):
        return None
    return {
        **record,
        "permalink": found.group(1),
        "long_url": record.get("url"),
        "pwyw": {"suggested_price_cents": record.get("suggested_price_cents")} if record.get("is_pay_what_you_want") else None,
    }


def product_core(raw, offer=None):
    """The fields every full product object carries (a product page, a
    store's featured product): identity, price, rating, pictures. `offer`
    is the raw offer the page applies by itself, when it has one."""
    currency = clean(raw.get("currency_code"))
    permalink = clean(raw.get("permalink"))
    link = _link(raw.get("long_url"))
    options = [o for o in as_list(raw.get("options")) if isinstance(o, dict)]
    default_recurrence = clean(g(raw, "recurrences", "default"))
    list_cents = num(raw.get("price_cents"))
    tier_cents = [num(g(o, "recurrence_price_values", default_recurrence, "price_cents")) for o in options]
    tier_cents = [c for c in tier_cents if c is not None]
    if not list_cents and raw.get("is_tiered_membership") and tier_cents:
        list_cents = min(tier_cents)        # the page prints "from" the cheapest tier
    price_cents = _discounted_cents(list_cents, offer)
    if price_cents == num(raw.get("price_cents")):
        converted = converted_price(raw)
    else:       # a tier's price, or the price after the page's offer: the site converted neither
        converted = converted_price(raw, price_cents, list_cents if price_cents != list_cents else None)
    pwyw = as_dict(raw.get("pwyw"))
    main_cover = raw.get("main_cover_id")
    return {
        "id": clean(raw.get("id")),
        "permalink": permalink,
        "custom_permalink": _custom_permalink(link, permalink),
        "name": clean(raw.get("name")),
        "link": link,
        "type": clean(raw.get("native_type")),
        "summary": multiline(raw.get("summary")),
        "description": html_to_text(raw.get("description_html")),
        "description_images": list(dict.fromkeys(_IMG_RE.findall(raw.get("description_html") or ""))),
        "thumbnail": clean(raw.get("thumbnail_url")),
        "covers": [_cover(c, main_cover) for c in as_list(raw.get("covers")) if isinstance(c, dict)],
        "price": money(price_cents, currency),
        "original_price": money(list_cents, currency) if price_cents != list_cents else None,
        "currency": _currency(currency),
        "is_pay_what_you_want": isinstance(raw.get("pwyw"), dict),
        "suggested_price": money(pwyw.get("suggested_price_cents"), currency),
        "recurrence": default_recurrence,
        "recurrences": _recurrences(raw.get("recurrences"), options, currency),
        "duration_in_months": to_int(raw.get("duration_in_months")),
        "converted_price": converted,
        "rating": {**_rating(raw.get("ratings")), "distribution": _stars(raw.get("ratings"))},
        "sales_count": to_int(raw.get("sales_count")),
    }


def parse_product(html, record=None):
    """A product page (+ the site's own JSON of the product, for its two
    dates) -> the full record. A page of the seller's own making carries no
    data: the product is then read from that JSON alone. None when the page
    is not a product's."""
    page = inertia_page(html)
    props = as_dict(as_dict(page).get("props"))
    raw = props.get("product")
    custom_page = False
    if not isinstance(raw, dict) or not raw.get("id"):
        raw, props, custom_page = _record_as_page_product(html, record), {}, True
        if raw is None:
            return None
    record = as_dict(record)
    currency = clean(raw.get("currency_code"))
    profile = as_dict(props.get("creator_profile"))
    core = product_core(raw, props.get("discount_code"))
    options = [o for o in as_list(raw.get("options")) if isinstance(o, dict)]
    file_summaries = as_dict(raw.get("file_summaries"))
    seller_rating, rated_products = _reputation(raw.get("seller_reputation") or profile.get("reputation"))
    seller = seller_brief(raw.get("seller"))
    if seller:
        seller.update({"social": _social(profile), "rating": seller_rating, "rated_products_count": rated_products})
    free_trial = as_dict(g(raw, "free_trial", "duration"))
    rental = as_dict(raw.get("rental"))
    installments = as_dict(raw.get("installment_plan"))
    return {
        **core,
        "sale_label": clean(props.get("sale_label")),
        "discount": _discount(props.get("discount_code"), currency),
        "rental_price": money(raw.get("rental_price_cents") or rental.get("price_cents"), currency),
        "is_rent_only": bool_or_none(rental.get("rent_only")),
        "free_trial": {"amount": to_int(free_trial.get("amount")), "unit": clean(free_trial.get("unit"))}
                      if free_trial else None,
        "installment_plan": {"installments": to_int(installments.get("number_of_installments")),
                             "recurrence": clean(installments.get("recurrence"))} if installments else None,
        "preorder_release_date": iso_datetime(g(raw, "preorder", "release_date")),
        "attributes": [{"name": clean(a.get("name")), "value": clean(a.get("value"))}
                       for a in as_list(raw.get("attributes")) if isinstance(a, dict) and clean(a.get("name"))],
        "options": [_option(o, currency, raw.get("price_cents"), core["recurrence"], file_summaries.get("options"))
                    for o in options],
        "bundle_products": [_bundle_product(b) for b in as_list(raw.get("bundle_products")) if isinstance(b, dict)],
        "files": _files(file_summaries.get("product")),
        "public_files": [{"id": clean(f.get("id")), "name": clean(f.get("name")), "extension": clean(f.get("extension")),
                          "size_bytes": to_int(f.get("file_size")), "link": clean(f.get("url"))}
                         for f in as_list(raw.get("public_files")) if isinstance(f, dict)],
        "isbns": _isbns(html),
        "refund_policy": _refund_policy(raw.get("refund_policy")),
        "is_published": bool_or_none(raw.get("is_published")),
        "is_physical": bool_or_none(raw.get("is_physical")),
        "is_recurring_billing": bool_or_none(raw.get("is_recurring_billing")),
        "is_tiered_membership": bool_or_none(raw.get("is_tiered_membership")),
        "is_licensed": bool_or_none(raw.get("is_licensed")),
        "is_multiseat_license": bool_or_none(raw.get("is_multiseat_license")),
        "is_streamable": bool_or_none(raw.get("streamable")),
        "is_stream_only": bool_or_none(raw.get("is_stream_only")),
        "is_quantity_enabled": bool_or_none(raw.get("is_quantity_enabled")),
        "is_sales_limited": bool_or_none(raw.get("is_sales_limited")),
        "quantity_remaining": to_int(raw.get("quantity_remaining")),
        "is_eligible_for_installments": bool_or_none(raw.get("eligible_for_installment_plans")),
        "seller": seller,
        "collaborator": seller_brief(raw.get("collaborating_user")),
        "has_custom_page": custom_page,
        "created_at": iso_datetime(record.get("created_at")),
        "updated_at": iso_datetime(record.get("updated_at")),
    }


# ---- reviews ---------------------------------------------------------------------------

def _review(raw):
    video = as_dict(raw.get("video"))
    return {
        "id": clean(raw.get("id")),
        "rating": to_int(raw.get("rating")),
        "text": multiline(raw.get("message")),
        "date": iso_datetime(raw.get("created_at")),
        "reviewer": {"name": clean(g(raw, "rater", "name")), "avatar": clean(g(raw, "rater", "avatar_url"))},
        "seller_response": multiline(g(raw, "response", "message")),
        "video": {"id": clean(video.get("id")), "thumbnail": clean(video.get("thumbnail_url"))} if video else None,
    }


def parse_reviews(payload):
    """The reviews call's answer -> {reviews, total_pages}."""
    return {
        "reviews": [_review(r) for r in as_list(payload.get("reviews")) if isinstance(r, dict)],
        "total_pages": to_int(g(payload, "pagination", "pages")) or 0,
    }


# ---- a store page ----------------------------------------------------------------------

_SECTION_TYPES = {
    "SellerProfileProductsSection": "products",
    "SellerProfilePostsSection": "posts",
    "SellerProfileSubscribeSection": "subscribe",
    "SellerProfileRichTextSection": "rich_text",
    "SellerProfileFeaturedProductSection": "featured_product",
    "SellerProfileWishlistsSection": "wishlists",
}
PRODUCTS_SECTION = "products"

# the accounts a store's own text may link to, by the site that holds them
_SOCIAL_HOSTS = {
    "x.com": "x", "twitter.com": "x", "youtube.com": "youtube", "youtu.be": "youtube", "instagram.com": "instagram",
    "facebook.com": "facebook", "tiktok.com": "tiktok", "linkedin.com": "linkedin", "threads.net": "threads",
    "threads.com": "threads", "pinterest.com": "pinterest", "twitch.tv": "twitch", "discord.gg": "discord",
    "discord.com": "discord", "t.me": "telegram", "telegram.me": "telegram", "snapchat.com": "snapchat",
    "spotify.com": "spotify", "soundcloud.com": "soundcloud",
}
# a web address written out in a bio ("Check heyismail.co for offers"): its last part must be one of these
_BARE_SITE_RE = re.compile(
    r"(?<![\w@./-])((?:https?://|www\.)[^\s<>()\"']+|(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+"
    r"(?:com|co|io|net|org|me|dev|app|ai|xyz|store|shop|design|studio|art|so|gg|tv|club|info|site|online|blog|link|"
    r"page|tech|pro|cc|to|ly|fm|uk|de|fr|es|it|nl|in|au|ca|br|jp)(?:/[^\s<>()\"']*)?)(?![\w@-])", re.I)
_BLOCK_NODES = frozenset({"paragraph", "heading", "listItem", "blockquote", "codeBlock", "horizontalRule",
                          "bulletList", "orderedList", "image", "table", "tableRow"})


def _host(link):
    host = (urlparse(link if "://" in link else "https://" + link).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def rich_text(doc):
    """A store's rich-text document -> (its plain text, the links it
    holds in order: what a text points at and the pictures and embeds it
    shows)."""
    parts, links = [], []

    def walk(node):
        if not isinstance(node, dict):
            return
        kind = node.get("type")
        attrs = as_dict(node.get("attrs"))
        for mark in as_list(node.get("marks")):
            href = clean(g(mark, "attrs", "href"))
            if href and href not in links:
                links.append(href)
        for key in ("href", "src", "url"):
            value = clean(attrs.get(key))
            if value and value not in links:
                links.append(value)
        if kind == "text":
            parts.append(node.get("text") or "")
        elif kind == "hardBreak":
            parts.append("\n")
        if kind == "listItem":
            parts.append("- ")
        for child in as_list(node.get("content")):
            walk(child)
        if kind in _BLOCK_NODES:
            parts.append("\n")

    walk(doc)
    return multiline("".join(parts)), links


def _own_address(link, own_host):
    """True for a link into the store itself or the site."""
    host = _host(link)
    return host == ROOT_DOMAIN or host.endswith("." + ROOT_DOMAIN) or host == "gum.co" or host == own_host


def contact_links(texts, links, own_host=None):
    """What a store's own words say about reaching its seller -> (website,
    emails, social): the first address that is the seller's own site, every
    email address, and the first account on each social site. `texts` are
    the bio and the About texts, `links` the links those texts hold."""
    emails, social, website = [], {}, None
    candidates = list(links)
    for text in texts:
        candidates += [m.group(1).rstrip(".,;:!?") for m in _BARE_SITE_RE.finditer(text or "")]
        for email in emails_in(text):
            if email not in emails:
                emails.append(email)
    for link in candidates:
        if link.lower().startswith("mailto:"):
            for email in emails_in(link[7:].split("?")[0]):
                if email not in emails:
                    emails.append(email)
            continue
        if link.lower().startswith(("tel:", "sms:", "javascript:")) or _own_address(link, own_host):
            continue
        host = _host(link)
        network = next((name for site, name in _SOCIAL_HOSTS.items() if host == site or host.endswith("." + site)), None)
        if network:
            social.setdefault(network, link if "://" in link else "https://" + link)
        elif website is None:
            website = website_of(link)
    return website, emails, social


def _section(raw, tab):
    """One section of a store's page, whatever its kind: the keys are the
    same for all, the ones a kind does not have are null."""
    kind = raw.get("type")
    results = as_dict(raw.get("search_results"))
    text, _ = rich_text(raw.get("text")) if isinstance(raw.get("text"), dict) else (None, [])
    featured = g(raw, "props", "product")
    product = None
    if isinstance(featured, dict) and featured.get("id"):
        core = product_core(featured, g(raw, "props", "discount_code"))
        product = {key: core[key] for key in ("id", "permalink", "name", "link", "type", "summary", "description",
                                               "thumbnail", "price", "original_price", "currency",
                                               "is_pay_what_you_want", "suggested_price", "recurrence",
                                               "converted_price", "rating", "sales_count")}
    sort = clean(raw.get("default_product_sort"))
    return {
        "id": clean(raw.get("id")),
        "type": _SECTION_TYPES.get(kind) or lower_snake(re.sub(r"^SellerProfile|Section$", "", kind or "")) or None,
        "title": clean(raw.get("header")),
        "tab": tab,
        "default_sort": "default" if sort == STORE_LAYOUT_SORT else sort,
        "products_count": count(results.get("total")) if isinstance(raw.get("search_results"), dict) else None,
        "posts_count": len(as_list(raw.get("posts"))) if isinstance(raw.get("posts"), list) else None,
        "text": text,
        "product": product,
    }


def parse_store(html):
    """A store's page -> the seller's profile, the sections of the store
    and its posts. None when the page is not a store's."""
    page = inertia_page(html)
    props = as_dict(as_dict(page).get("props"))
    profile = props.get("creator_profile")
    if not isinstance(profile, dict) or not profile.get("external_id") or "tabs" not in props:
        return None
    host = clean(profile.get("subdomain"))
    link = f"https://{host}" if host else None
    tab_of = {section_id: clean(tab.get("name")) for tab in as_list(props.get("tabs")) if isinstance(tab, dict)
              for section_id in as_list(tab.get("sections"))}
    raw_sections = [s for s in as_list(props.get("sections")) if isinstance(s, dict)]
    order = {section_id: i for i, section_id in enumerate(tab_of)}
    raw_sections.sort(key=lambda s: order.get(s.get("id"), len(order)))
    sections = [_section(s, tab_of.get(s.get("id"))) for s in raw_sections]

    texts, links, posts = [multiline(props.get("bio"))], [], []
    for raw in raw_sections:
        if isinstance(raw.get("text"), dict):
            text, found = rich_text(raw["text"])
            texts.append(text)
            links += found
        for post in as_list(raw.get("posts")):
            if isinstance(post, dict) and clean(post.get("slug")):
                posts.append({"id": clean(post.get("id")), "title": clean(post.get("name")), "slug": clean(post.get("slug")),
                              "link": f"{link}/p/{post['slug']}" if link else None,
                              "published_at": iso_datetime(post.get("published_at"))})
    website, emails, found_social = contact_links(texts, links, own_host=host)
    social = {**found_social, **{k: v for k, v in _social(profile).items() if v}}
    seller_rating, rated_products = _reputation(profile.get("reputation"))
    return {
        "id": clean(profile.get("external_id")),
        "username": clean(g(props, "seller_analytics", "username")) or _username(link),
        "name": clean(profile.get("name")),
        "link": link,
        "avatar": clean(profile.get("avatar_url")),
        "bio": multiline(props.get("bio")),
        "is_verified": bool_or_none(profile.get("is_verified")),
        "website": website,
        "email": emails[0] if emails else None,
        "emails": emails,
        "social": {"x": social.pop("x", None), "youtube": social.pop("youtube", None), **social},
        "rating": seller_rating,
        "rated_products_count": rated_products,
        "posts_count": len(posts),
        "tabs": [{"name": clean(tab.get("name")), "section_ids": [s for s in as_list(tab.get("sections")) if s]}
                 for tab in as_list(props.get("tabs")) if isinstance(tab, dict)],
        "sections": sections,
        "posts": posts,
    }


# ---- categories ------------------------------------------------------------------------

def parse_categories(html):
    """The Discover page -> every category of the site, parents before
    their children: {id, name, slug, path, link, parent_path, level,
    children_count}. `path` is what the `category` param takes. None when
    the page carries no category list."""
    page = inertia_page(html)
    rows = g(page, "props", "taxonomies_for_nav")
    if not isinstance(rows, list):
        return None
    by_key = {str(r.get("key")): r for r in rows if isinstance(r, dict) and r.get("key") is not None and clean(r.get("slug"))}

    def path_of(key, depth=0):
        row = by_key.get(key)
        if row is None or depth > 8:
            return None
        parent = row.get("parent_key")
        if parent is None:
            return row["slug"]
        above = path_of(str(parent), depth + 1)
        return f"{above}/{row['slug']}" if above else None

    children = {}
    for key, row in by_key.items():
        children.setdefault(str(row.get("parent_key")) if row.get("parent_key") is not None else None, []).append(key)
    out = []

    def add(key):
        row = by_key[key]
        path = path_of(key)
        if not path:
            return
        parent_path = path.rsplit("/", 1)[0] if "/" in path else None
        out.append({
            "id": key,
            "name": clean(row.get("label")),
            "slug": row["slug"],
            "path": path,
            "link": f"{SITE}/{path}",
            "parent_path": parent_path,
            "level": path.count("/") + 1,
            "children_count": len(children.get(key, [])),
        })
        for child in children.get(key, []):
            add(child)

    for key in children.get(None, []):
        add(key)
    return out
