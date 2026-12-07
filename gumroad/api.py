"""The /gumroad/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the upstream pieces as well as
on the answers, so endpoints that read the same thing pay one fetch:

  gumroad.product      a product page, parsed: products/details answers it,
                       products/reviews takes the product's id, link and
                       rating from the same row
  gumroad.store        a store page, parsed: sellers/details answers it,
                       sellers/products takes the seller and the store's
                       sections from the same row
  gumroad.categories   the category tree: categories/list answers it, and
                       every `category` param is checked against it
  gumroad.attributes   the attribute keys a category has: the `attributes`
                       param is checked against them
  gumroad.search / .store_products / .reviews / .suggestions
                       one answer each

Why the checks: the site answers a category, an attribute, a sort or a
currency it does not know as if it was not sent (the whole catalog comes
back), so an unknown value would look like a real answer. Sort and
currency are closed lists in the schema; a category is matched against the
site's tree (unknown: 404), an attribute against the category's own
(unknown: 400).

Paging: 36 products a page, the site's own. The site serves the first
10,000 products of a search; asked for the window that would cross that
line it moves the window back so it ends at product 10,000, so the last
page (278) arrives with the rows of page 277 in front: they are cut off
here (_window).
"""
import threading
from collections import OrderedDict

import config
from cache import DontCache, cached_call
from gumroad import cache_config as ttl
from gumroad import parsers
from gumroad import refs
from gumroad.fetch import (GumroadNotFound, GumroadUpstreamError, fetch_discover_page, fetch_product_json,
                           fetch_product_page, fetch_reviews, fetch_search, fetch_store_page, fetch_suggestions,
                           search_offset)
from scraper_utils import memo

MEMO_MAX = 64               # the category tree and the attribute keys of the categories asked for, kept in this process
MEMO_TTL = 3600             # seconds a piece stays in this process before the shared cache is asked again
ATTRIBUTES_SAMPLE = 2       # products asked with a category's attributes: the answer is read for its facets alone

_SELLER_KEYS = ("id", "username", "name", "link", "avatar", "is_verified")
_SECTION_KEYS = ("id", "title", "tab", "default_sort", "products_count")
_PRODUCT_KEYS = ("id", "permalink", "name", "link")

_memo = OrderedDict()
_memo_lock = threading.Lock()


def _memoized(key, fn, ttl):
    return memo.memoized(_memo, _memo_lock, MEMO_MAX, key, fn, ttl)


def _shared(name, params, build, cache_ttl):
    """A piece every request reads: this process's copy, then the service's
    response cache (the pods share it), then build()."""
    return memo.shared_raw(_memoized, "gumroad.", MEMO_TTL, name, params, build, cache_ttl)


def _currency(currency):
    return currency or config.GUMROAD_DEFAULT_CURRENCY


# ---- categories (shared) ---------------------------------------------------------------

def _load_categories():
    rows = parsers.parse_categories(fetch_discover_page())
    if not rows:
        raise GumroadUpstreamError("the Discover page carried no category list")
    return rows


def _categories():
    return _shared("categories", {}, _load_categories, ttl.CATEGORIES_CACHE)


def _category(path):
    """The site's own record of a category path. Unknown -> NotFound."""
    row = next((c for c in _categories() if c["path"] == path), None)
    if row is None:
        raise GumroadNotFound(f"No category '{path}' on gumroad.com; /gumroad/categories/list has every one.")
    return row


def _load_attribute_keys(path):
    return parsers.attribute_keys(fetch_search(1, category=path, size=ATTRIBUTES_SAMPLE))


def _check_attributes(path, attributes):
    """Every attribute key must be one the category has (the site would
    ignore another and answer the whole category)."""
    known = _shared("attributes", {"category": path}, lambda: _load_attribute_keys(path), ttl.CATEGORIES_CACHE)
    unknown = [key for key in attributes if key not in known]
    if not unknown:
        return
    if not known:
        raise ValueError(f"The category '{path}' has no attributes to filter by.")
    raise ValueError(f"Unknown attribute for the category '{path}': {', '.join(unknown)}. It has: {', '.join(known)}.")


def categories_list(category=None):
    rows = _categories()
    if category:
        _category(category)
        rows = [c for c in rows if c["path"] == category or c["path"].startswith(category + "/")]
    return {"category": category, "total": len(rows), "categories": rows}


# ---- lists -----------------------------------------------------------------------------

def _window(rows, page, total):
    """The rows that belong to `page`. On the page that crosses the site's
    10,000-product line the site answers the last full window instead: the
    rows in front, which are the page before's, are dropped."""
    if total <= refs.MAX_RESULTS:
        return rows
    own = refs.MAX_RESULTS - search_offset(page) + 1
    if own <= 0:
        return []
    return rows[-own:] if len(rows) > own else rows


def _pagination(page, total):
    reachable = min(total, refs.MAX_RESULTS)
    return {"page": page, "items_per_page": refs.PAGE_SIZE, "total_pages": -(-reachable // refs.PAGE_SIZE),
            "total_count": total}


def _fetch_search(page, currency, sort, query=None, category=None, tags=None, file_types=None, attributes=None,
                  min_price=None, max_price=None, min_rating=None, staff_picked=None):
    parsed = parsers.parse_search(fetch_search(
        page, query=query, category=category, tags=tags, file_types=file_types, attributes=attributes,
        min_price=min_price, max_price=max_price, min_rating=min_rating, sort=sort, staff_picked=staff_picked,
        currency=currency))
    parsed["products"] = _window(parsed["products"], page, parsed["total"])
    return parsed


def products_search(page, query=None, category=None, tags=None, file_types=None, attributes=None, min_price=None,
                    max_price=None, min_rating=None, staff_picked=None, sort="default", currency=None):
    currency = _currency(currency)
    if category:
        _category(category)
    if attributes:
        _check_attributes(category, attributes)
    params = {"page": page, "currency": currency, "sort": sort, "query": query, "category": category, "tags": tags,
              "file_types": file_types, "attributes": attributes, "min_price": min_price, "max_price": max_price,
              "min_rating": min_rating, "staff_picked": staff_picked or None}
    parsed = cached_call("gumroad.search", params, _fetch_search, ttl.SEARCH_CACHE)
    return {
        "query": query,
        "category": category,
        "sort": sort,
        "currency": currency.upper(),
        "products": parsed["products"],
        "facets": parsed["facets"],
        "pagination": _pagination(page, parsed["total"]),
    }


def _fetch_suggestions(query):
    return parsers.parse_suggestions(fetch_suggestions(query))


def products_suggestions(query):
    rows = cached_call("gumroad.suggestions", {"query": query.lower()}, _fetch_suggestions, ttl.SUGGESTIONS_CACHE)
    return {"query": query, "suggestions": rows}


# ---- one product -----------------------------------------------------------------------

def _fetch_product(product, currency):
    link, html = fetch_product_page(product, currency)
    record_failed = False
    if parsers.is_custom_page(html):
        # a page of the seller's own making carries no data: the product is the site's JSON of it
        record = fetch_product_json(link)
    else:
        # the product's two dates stand in the site's JSON of it alone; the page is the product without them
        try:
            record = fetch_product_json(link)
        except GumroadNotFound:
            record = None
        except GumroadUpstreamError:
            record, record_failed = None, True
    parsed = parsers.parse_product(html, record)
    if parsed is None:
        raise GumroadUpstreamError(f"the page at {link} carried no product")
    # a product without its dates because the record call failed is served but not kept: the next call asks again
    return DontCache(parsed) if record_failed else parsed


def _product(product, currency):
    """A product in full (cached). Unknown -> NotFound."""
    try:
        return cached_call("gumroad.product", {"product": product, "currency": currency}, _fetch_product,
                           ttl.PRODUCT_CACHE)
    except GumroadNotFound:
        raise GumroadNotFound(f"No product at {product}.")


def products_details(product, currency=None):
    return _product(product, _currency(currency))


def _fetch_reviews(link, product_id, page):
    return parsers.parse_reviews(fetch_reviews(link, product_id, page))


def products_reviews(product, page):
    record = _product(product, config.GUMROAD_DEFAULT_CURRENCY)
    parsed = cached_call("gumroad.reviews", {"link": record["link"], "product_id": record["id"], "page": page},
                         _fetch_reviews, ttl.REVIEWS_CACHE)
    # the site says one page for a product nobody wrote a review of
    total_pages = 0 if page == 1 and not parsed["reviews"] else parsed["total_pages"]
    return {
        "product": {key: record[key] for key in _PRODUCT_KEYS},
        "rating": record["rating"],
        "reviews": parsed["reviews"],
        # the site counts ratings, not written reviews: the pages are its own count, a total is not given
        "pagination": {"page": page, "items_per_page": refs.REVIEWS_PAGE_SIZE, "total_pages": total_pages,
                       "total_count": None},
    }


# ---- one store -------------------------------------------------------------------------

def _fetch_store(seller, currency):
    link, html = fetch_store_page(seller, currency)
    parsed = parsers.parse_store(html)
    if parsed is None:
        raise GumroadUpstreamError(f"the page at {link} carried no store")
    return parsed


def _store(seller, currency):
    """A store's page, parsed (cached). Unknown -> NotFound."""
    try:
        return cached_call("gumroad.store", {"seller": seller, "currency": currency}, _fetch_store, ttl.STORE_CACHE)
    except GumroadNotFound:
        raise GumroadNotFound(f"No store at {seller}.")


def sellers_details(seller, currency=None):
    return _store(seller, _currency(currency))


def _pick_section(store, wanted):
    """The product section a list is read from: the one asked for by id or
    title, else the one with the most products (a store may show the same
    products in several). None for a store without products."""
    sections = [s for s in store["sections"] if s["type"] == parsers.PRODUCTS_SECTION]
    if wanted:
        low = wanted.lower()
        found = (next((s for s in sections if s["id"] == wanted), None)
                 or next((s for s in sections if (s["title"] or "").lower() == low), None))
        if found is None:
            names = ", ".join(f"{s['title'] or 'untitled'} ({s['id']})" for s in sections) or "none"
            raise GumroadNotFound(f"No product section '{wanted}' in the store {store['link']}. Its product sections: "
                                  f"{names}.")
        return found
    return max(sections, key=lambda s: s["products_count"] or 0, default=None)


def _fetch_store_products(store, seller_id, section_id, page, sort, currency, query=None, tags=None, file_types=None,
                          min_price=None, max_price=None, min_rating=None):
    parsed = parsers.parse_search(fetch_search(
        page, query=query, tags=tags, file_types=file_types, min_price=min_price, max_price=max_price,
        min_rating=min_rating, sort=sort, currency=currency, store=store, seller_id=seller_id, section_id=section_id))
    parsed["products"] = _window(parsed["products"], page, parsed["total"])
    return parsed


def sellers_products(seller, page, section=None, query=None, tags=None, file_types=None, min_price=None,
                     max_price=None, min_rating=None, sort="default", currency=None):
    currency = _currency(currency)
    store = _store(seller, currency)
    brief = {key: store[key] for key in _SELLER_KEYS}
    picked = _pick_section(store, section)
    if picked is None:
        parsed = {"total": 0, "products": [], "facets": {"tags": [], "file_types": [], "attributes": []}}
    else:
        own_order = picked["default_sort"]
        token = refs.STORE_SORTS[sort] or (refs.STORE_LAYOUT_SORT if own_order in (None, "default") else own_order)
        params = {"store": store["link"], "seller_id": store["id"], "section_id": picked["id"], "page": page,
                  "sort": token, "currency": currency, "query": query, "tags": tags, "file_types": file_types,
                  "min_price": min_price, "max_price": max_price, "min_rating": min_rating}
        parsed = cached_call("gumroad.store_products", params, _fetch_store_products, ttl.SEARCH_CACHE)
    for row in parsed["products"]:
        if row.get("seller") is None:       # the site leaves the seller out of a store's own rows
            row["seller"] = brief
    return {
        "seller": brief,
        "section": {key: picked[key] for key in _SECTION_KEYS} if picked else None,
        "query": query,
        "sort": sort,
        "currency": currency.upper(),
        "products": parsed["products"],
        "facets": parsed["facets"],
        "pagination": _pagination(page, parsed["total"]),
    }
