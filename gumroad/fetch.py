"""Gumroad transport: plain curl_cffi with chrome TLS on the pages a
visitor opens and on the JSON calls those pages make. No browser, no
login, no cookie and no token. One session per request thread; a retryable
failure drops the session, so the retry rides a fresh connection (and, on
a proxy exit, a fresh address).

Exits: config.GUMROAD_EXIT (in production the server's own IP), then
config.GUMROAD_FALLBACK_EXITS in order. The site counts the product
addresses (/l/<name>, the page and its .json alike, whatever the product)
one client address loads: past about 20 in a minute it answers HTTP 429
with a challenge page, for 10 to 20 seconds (measured 2026-12-05; one load
every 3 seconds was never refused, and neither were the search call, the
reviews call and a store page at one a second). So:

  - the first exit loads config.GUMROAD_LOADS_PER_WINDOW product addresses
    in config.GUMROAD_LOADS_WINDOW_S and no more; the rest ride the first
    fallback exit, where every session is an address of its own, let go
    after config.GUMROAD_LOADS_PER_ADDRESS loads;
  - should the site refuse the first exit all the same, EVERY thread
    moves to the next one for config.GUMROAD_BLOCK_HOLD_S, and a call
    that fails there too (refused, or the exit itself does not answer)
    goes one exit further for that call.

The site is an Inertia.js app: every page carries its whole data as JSON in
the `data-page` attribute of its root element, and the calls its scripts
make answer plain JSON. Every surface answered 200 on 2026-12-05:

  the search call      gumroad.com/products/search
      query, taxonomy (a category path), tags, filetypes,
      taxonomy_attribute_filters (lists joined with a comma), min_price,
      max_price, rating, sort, staff_picked, from (1-based offset), size and
      currency. A store's list is the same call with user_id + section_id.
      The page itself loads 36 products; `size` takes that number.
      The site serves the first 10,000 products of a search: an offset past
      them is moved back to the last full window, an offset past a shorter
      list answers no rows. A category, an attribute or a sort it does not
      know is ignored without a word, so the endpoints check them first.
  a product page       <store>.gumroad.com/l/<name> (gumroad.com/l/<either
                       name> and gum.co/<name> redirect there). Unknown: 404.
                       A seller may put a page of their own making there:
                       the site shows it in a frame, with no page data (1 of
                       24 products of a search page, 2026-12-05).
  a product's JSON     the same link + ".json": the product once more, with
                       the dates the page leaves out. Unknown: 404.
  the reviews call     /product_reviews?product_id=<id>&page=<n>, 10 a page,
                       newest first. Unknown product id: 404 with no body.
  a store page         <username>.gumroad.com/ (the seller's profile, the
                       sections of the store and its posts). Unknown: 404.
  the Discover page    gumroad.com/discover: its data holds the category tree.
  search suggestions   gumroad.com/discover?query=<text> asked the way the
                       search box does: an Inertia partial reload that
                       answers `autocomplete_results` alone.

`currency` (or the cookie the footer's selector sets) decides the currency
the site converts each price to; without it the answer follows the
country of the address the call leaves from.

The site gives every new visitor an id cookie and builds a "recently
viewed" list and curated results on it, so each call goes out without the
cookies an earlier call was given: every answer is a first visit's.

The calls a page makes also carry the CSRF token of that page
(x-csrf-token). The GET calls used here answer the same without it
(measured 2026-12-05), so no page is loaded just to earn one.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  GumroadUpstreamError  transport failure / 5xx / an unexpected body   retryable
  GumroadBlocked        401 / 403 / 429 / a challenge page             retryable
  GumroadBadRequest     the site rejected the parameters (400)        never retried
  GumroadNotFound       unknown product / store / reviews             never retried
"""
import threading
import time
from collections import deque
from urllib.parse import urlparse

import config
import egress
from gumroad.refs import PAGE_SIZE, REVIEWS_PAGE_SIZE, SITE, store_username
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import pages, retry, sessions

IMPERSONATE = "chrome"
TIMEOUT = 25

SEARCH_PATH = "/products/search"
REVIEWS_PATH = "/product_reviews"
DISCOVER = SITE + "/discover"
CUSTOM_PAGE_FRAME = 'id="gumroad-landing-frame"'    # the frame the site shows a seller's own product page in

# A page a visitor opens (samples: pages/2-l_O365IT_ebb186.html.request.json).
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,"
               "*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}
# A JSON call a page's script makes (samples: calls/p2-01-o365itpros_product_reviews.request.json);
# `referer` is the page that makes it.
JSON_HEADERS = {
    "accept": "application/json, text/html",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}
# The search box's partial reload of the Discover page (calls.md, page 1, call 2).
SUGGESTIONS_HEADERS = {
    "accept": "text/html, application/xhtml+xml",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "x-requested-with": "XMLHttpRequest",
    "x-inertia": "true",
    "x-inertia-partial-component": "Discover/Index",
    "x-inertia-partial-data": "autocomplete_results",
}


class GumroadUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class GumroadBlocked(GumroadUpstreamError, Blocked):
    """401 / 403 / 429, or a challenge page — retryable."""


class GumroadBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class GumroadNotFound(NotFound):
    """No such product, store or review list — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread and exit (a curl handle must not be
# shared across threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()

_lock = threading.Lock()
_hold_until = 0.0       # process-wide: until then every thread starts on the second exit of the ladder
_loads = deque()        # process-wide: when the last product addresses were loaded on the first exit


def _ladder():
    """The exits in the order they are tried: the knob, then the fallbacks."""
    return (config.GUMROAD_EXIT,) + tuple(getattr(config, "GUMROAD_FALLBACK_EXITS", None) or ())


def _room_on_first_exit(loads):
    """True, and the loads are counted, while the first exit stays within
    the product addresses the site lets one address load in the window."""
    now = time.monotonic()
    with _lock:
        while _loads and now - _loads[0] > config.GUMROAD_LOADS_WINDOW_S:
            _loads.popleft()
        if len(_loads) + loads > config.GUMROAD_LOADS_PER_WINDOW:
            return False
        _loads.extend([now] * loads)
        return True


def _exit(counted=0):
    """The exit the next request rides: the first of the ladder; the second
    while the hold runs, or when the request loads product addresses
    (`counted` of them) and the first exit has had its share; from the
    second, one further for each failure this call met there."""
    ladder = _ladder()
    if len(ladder) < 2:
        return ladder[0]
    if _hold_until <= time.monotonic() and (not counted or _room_on_first_exit(counted)):
        return ladder[0]
    return ladder[min(1 + getattr(_local, "refused", 0), len(ladder) - 1)]


def _step(failed_exit, refused):
    """A call failed on `failed_exit`. On the first exit of the ladder, when
    the site refused it: every thread starts on the second one for a while
    (any other failure there is retried in place). Further down, whatever
    the failure (a proxy exit that does not answer included): this call
    moves one exit on."""
    global _hold_until
    ladder = _ladder()
    if len(ladder) < 2:
        return
    if failed_exit != ladder[0]:
        _local.refused = getattr(_local, "refused", 0) + 1
    elif refused:
        with _lock:
            _hold_until = max(_hold_until, time.monotonic() + config.GUMROAD_BLOCK_HOLD_S)


def _address_loads():
    """{exit: product addresses this thread's session on it has loaded}."""
    used = getattr(_local, "loads", None)
    if used is None:
        used = _local.loads = {}
    return used


def _session(counted=0):
    """The thread's session on the exit this request rides. A session on a
    proxy exit is one address: it is let go once it has loaded its share of
    product addresses, so the next one starts on a fresh address."""
    exit = _local.exit = _exit(counted)
    store = sessions.thread_store(_local)
    used = _address_loads()
    if counted and exit != _ladder()[0]:
        if used.get(exit, 0) + counted > config.GUMROAD_LOADS_PER_ADDRESS:
            sessions.drop_keyed(store, exit)
            used[exit] = 0
        used[exit] = used.get(exit, 0) + counted
    return sessions.keyed(store, exit, lambda: egress.exit_session(exit, impersonate=IMPERSONATE), len(_ladder()))


def _drop_session():
    """Close the session the thread's last request rode, so the retry rides
    a fresh connection (and, on a proxy exit, a fresh address)."""
    exit = getattr(_local, "exit", None)
    sessions.drop_keyed(sessions.thread_store(_local), exit)
    _address_loads()[exit] = 0


def _on_failure(error):
    _step(getattr(_local, "exit", None), isinstance(error, GumroadBlocked))
    _drop_session()


def _retrying(fn):
    """fn() under the shared retry policy: only GumroadUpstreamError
    (Blocked included) is retried, each retry on a fresh session; NotFound
    and BadRequest surface at once."""
    _local.refused = 0
    try:
        return retry.run(fn, config, GumroadUpstreamError, _on_failure)
    finally:
        _local.refused = 0


# ---- one request ---------------------------------------------------------------------

def _classify(resp, label):
    """A 200 passes. 404 -> NotFound; 400 -> BadRequest; 401 / 403 / 429
    and a challenge page -> Blocked; anything else -> upstream error."""
    status = resp.status_code
    if pages.is_challenged(status, resp.headers, resp.text if status != 200 else ""):
        raise GumroadBlocked(f"challenge page for {label}")
    if status == 200:
        return
    if status == 404:
        raise GumroadNotFound(f"{label} not found")
    if status == 400:
        raise GumroadBadRequest(f"the site rejected {label}")
    if status in (401, 403, 429):
        raise GumroadBlocked(f"HTTP {status} for {label}")
    raise GumroadUpstreamError(f"HTTP {status} for {label}")


def _get(url, params, headers, label, counted=0):
    """One GET -> the response of a 200 (no retry here). The cookies the
    answer sets are let go, so the next call is a first visit again.
    `counted` is the number of product addresses the request loads, which
    the site counts per client address."""
    sess = _session(counted)
    try:
        resp = sess.get(url, params=params or None, headers=headers, timeout=TIMEOUT)
    except Exception as e:
        raise GumroadUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
    finally:
        try:
            sess.cookies.clear()
        except Exception:
            pass
    _classify(resp, label)
    return resp


def _json(resp, label):
    try:
        payload = resp.json()
    except Exception:
        raise GumroadUpstreamError(f"non-JSON answer for {label}: {resp.text[:120]!r}")
    if not isinstance(payload, dict):
        raise GumroadUpstreamError(f"unexpected payload for {label}: {resp.text[:120]!r}")
    return payload


def _get_json(url, params, headers, label, check=None, counted=0):
    """GET -> the decoded JSON object, retried. `check(payload)` names
    what is missing from an answer that is not the real one (retried too)."""
    def once():
        payload = _json(_get(url, params, headers, label, counted), label)
        missing = check(payload) if check else None
        if missing:
            raise GumroadUpstreamError(f"{label} answered no {missing}: {str(payload)[:120]!r}")
        return payload
    return _retrying(once)


def _get_page(url, params, label, counted=0, also=None):
    """A page -> (the address it ended on, its HTML), retried. A 200
    without the page data (or the `also` mark, where a real page may come
    without data) is not the real page: retried as well."""
    def once():
        resp = _get(url, params, PAGE_HEADERS, label, counted)
        if 'data-page="' not in resp.text and not (also and also in resp.text):
            raise GumroadUpstreamError(f"no page data in {label}: {pages.page_title(resp.text)[:80]!r}")
        return str(resp.url), resp.text
    return _retrying(once)


def _product_loads(link):
    """The product addresses one request for `link` loads: one in the
    product's own store, two through the main host, which redirects there."""
    return 1 if store_username(link) else 2


def _origin(link):
    parsed = urlparse(link)
    return f"{parsed.scheme}://{parsed.netloc}"


def _joined(values):
    """The site's list params are one value, joined with commas."""
    return ",".join(str(v) for v in values) if values else None


# ---- search --------------------------------------------------------------------------

def search_offset(page, size=PAGE_SIZE):
    """The site's 1-based offset of a page's first product."""
    return (max(page, 1) - 1) * size + 1


def fetch_search(page, query=None, category=None, tags=None, file_types=None, attributes=None, min_price=None,
                 max_price=None, min_rating=None, sort=None, staff_picked=None, currency=None, store=None,
                 seller_id=None, section_id=None, size=PAGE_SIZE):
    """One page of the search call -> the site's answer as it sent it
    (total, products, tags_data, filetypes_data, taxonomy_attributes_data).
    With `store` (a store's address), `seller_id` and `section_id` it is one
    section of that store."""
    params = {
        "query": query,
        "taxonomy": category,
        "tags": _joined(tags),
        "filetypes": _joined(file_types),
        "taxonomy_attribute_filters": _joined(attributes),
        "min_price": min_price,
        "max_price": max_price,
        "rating": min_rating,
        "sort": sort,
        "staff_picked": "true" if staff_picked else None,
        "user_id": seller_id,
        "section_id": section_id,
        "from": search_offset(page, size),
        "size": size,
        "currency": currency,
    }
    params = {k: v for k, v in params.items() if v is not None}
    base = store or SITE
    headers = {**JSON_HEADERS, "referer": (store + "/") if store else DISCOVER}
    label = f"store section {section_id}" if store else f"search {query or category or ''!r}"
    return _get_json(base + SEARCH_PATH, params, headers, label,
                     check=lambda p: None if isinstance(p.get("products"), list) else "product list")


def fetch_suggestions(query):
    """The search box's suggestions for a text -> the Inertia answer
    ({"props": {"autocomplete_results": {"products": [...]}}})."""
    label = f"suggestions {query!r}"
    return _get_json(DISCOVER, {"query": query}, {**SUGGESTIONS_HEADERS, "referer": DISCOVER}, label,
                     check=lambda p: None if isinstance((p.get("props") or {}).get("autocomplete_results"), dict)
                     else "autocomplete_results")


# ---- pages ---------------------------------------------------------------------------

def fetch_product_page(link, currency=None):
    """A product page -> (the address it ended on, without its query; its
    HTML). `link` is refs.resolve_product's. Unknown product -> NotFound.
    The page is the site's own (with its data) or one the seller built
    (CUSTOM_PAGE_FRAME, no data: the product is in fetch_product_json)."""
    final, text = _get_page(link, {"currency": currency} if currency else None, f"product {link}",
                             counted=_product_loads(link), also=CUSTOM_PAGE_FRAME)
    return final.split("?")[0], text


def fetch_product_json(link):
    """The site's own JSON of a product (the page's link + ".json").
    Unknown product -> NotFound."""
    label = f"product record {link}"
    return _get_json(link + ".json", None, {**JSON_HEADERS, "referer": link}, label,
                     check=lambda p: None if "id" in p else "id", counted=_product_loads(link))


def fetch_store_page(store, currency=None):
    """A store's page -> (the address it ended on, without its query; its
    HTML). `store` is refs.resolve_seller's. Unknown store -> NotFound."""
    final, text = _get_page(store + "/", {"currency": currency} if currency else None, f"store {store}")
    return final.split("?")[0], text


def fetch_discover_page():
    """The Discover page's HTML (its data holds the category tree)."""
    return _get_page(DISCOVER, None, "the Discover page")[1]


# ---- reviews -------------------------------------------------------------------------

def fetch_reviews(product_link, product_id, page):
    """One page of a product's written reviews, newest first ->
    {"pagination": {"pages", "page"}, "reviews": [...]}. A page past the
    last answers no rows; an unknown product id -> NotFound."""
    label = f"reviews of {product_link}"
    return _get_json(_origin(product_link) + REVIEWS_PATH, {"product_id": product_id, "page": page},
                     {**JSON_HEADERS, "referer": product_link}, label,
                     check=lambda p: None if isinstance(p.get("reviews"), list) else "review list")


__all__ = ["GumroadUpstreamError", "GumroadBlocked", "GumroadBadRequest", "GumroadNotFound", "PAGE_SIZE",
           "REVIEWS_PAGE_SIZE", "fetch_search", "fetch_suggestions", "fetch_product_page", "fetch_product_json",
           "fetch_store_page", "fetch_discover_page", "fetch_reviews", "search_offset"]
