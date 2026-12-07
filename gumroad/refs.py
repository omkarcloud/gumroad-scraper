"""Reference resolvers and the fixed tables of /gumroad/*.

A product has two names on the site: its permalink, unique on the whole
site (`cdqkg`), and the name its seller gave the link (`O365IT`), unique in
that seller's store only. gumroad.com/l/<either> and gum.co/<either>
redirect to the product's page in the store, so a bare permalink is
resolved through the main host and a store link is fetched as it is.

A store lives on <username>.gumroad.com; a seller who never chose a
username has the seller id there (5497207276282.gumroad.com).

The tables below are the site's own (read from its scripts and answers on
2026-12-05): the sort tokens its pages send, the 32 currencies its price
display converts to, and the two of them it writes without cents.
"""
import re
from urllib.parse import unquote, urlparse

ROOT_DOMAIN = "gumroad.com"
SHORT_DOMAIN = "gum.co"
SITE = "https://" + ROOT_DOMAIN

PAGE_SIZE = 36              # products the site's own Discover page lists at a time
MAX_RESULTS = 10000         # the site serves the first 10,000 products of a search
MAX_PAGE = -(-MAX_RESULTS // PAGE_SIZE)     # 278
REVIEWS_PAGE_SIZE = 10      # reviews the product page loads at a time (a larger size is ignored)
SUGGESTIONS = 5             # products the search box suggests

# public value -> the token the site's own controls send
SORTS = {
    "default": "default",
    "best_sellers": "best_sellers",
    "hot_and_new": "hot_and_new",
    "newest": "newest",
    "highest_rated": "highest_rated",
    "most_reviewed": "most_reviewed",
    "price_asc": "price_asc",
    "price_desc": "price_desc",
}
# a store's list: "default" is the order the seller set for the section
STORE_SORTS = {
    "default": None,
    "hot_and_new": "hot_and_new",
    "newest": "newest",
    "highest_rated": "highest_rated",
    "most_reviewed": "most_reviewed",
    "price_asc": "price_asc",
    "price_desc": "price_desc",
}
STORE_LAYOUT_SORT = "page_layout"       # the token of a section whose order is the seller's own

# the currencies the site shows a price in (its footer selector)
CURRENCIES = ("usd", "gbp", "eur", "jpy", "inr", "aud", "cad", "hkd", "sgd", "twd", "nzd", "brl", "zar", "chf",
              "ils", "php", "krw", "pln", "czk", "sek", "nok", "dkk", "mxn", "sar", "aed", "try", "cop", "ron",
              "thb", "myr", "vnd", "idr")
# written without a smaller unit: the site's `price_cents` is the amount itself
SINGLE_UNIT_CURRENCIES = frozenset({"jpy", "vnd"})

# the product kinds the site has (`native_type`)
PRODUCT_TYPES = ("digital", "course", "ebook", "newsletter", "membership", "podcast", "audiobook", "physical",
                 "bundle", "commission", "call", "coffee")

_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,100}")
_USERNAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}")
_CATEGORY_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*(?:/[a-z0-9]+(?:-[a-z0-9]+)*){0,3}")
_ATTRIBUTE_RE = re.compile(r"[a-z0-9_]+:[a-z0-9_-]+")      # a value may carry a hyphen (poly_count:low-poly_under_10k)
# paths of the main host that are pages of the site, not a seller's username or a category
_SITE_PATHS = frozenset({"l", "discover", "products", "login", "signup", "about", "pricing", "features", "blog",
                         "help", "terms", "privacy", "checkout", "library", "dashboard", "settings", "wishlists",
                         "following", "product_reviews", "cart", "api", "oauth", "users", "posts", "p"})

PRODUCT_FORMS = ("a product link (https://o365itpros.gumroad.com/l/O365IT, https://gumroad.com/l/cdqkg, "
                 "https://gum.co/cdqkg) or a permalink (cdqkg)")
SELLER_FORMS = ("a store link (https://o365itpros.gumroad.com), a username (o365itpros) or a seller id "
                "(4445564572393)")


def _parsed(value):
    """A link, with or without its scheme -> (host, path segments). ('', [])
    for a text that is no link."""
    text = value.strip()
    if "://" not in text:
        if "/" not in text and "." not in text:
            return "", []
        text = "https://" + text
    try:
        parsed = urlparse(text)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return "", []
    if parsed.scheme not in ("http", "https"):
        return "", []
    host = host[4:] if host.startswith("www.") else host
    return host, [unquote(part) for part in parsed.path.split("/") if part]


def _store_name(host):
    """'o365itpros.gumroad.com' -> 'o365itpros'; None for the main host,
    the site's own subdomains and another site."""
    if not host.endswith("." + ROOT_DOMAIN):
        return None
    name = host[: -len(ROOT_DOMAIN) - 1]
    if name in ("app", "api", "assets", "public-files", "discover", "help", "customers") or not _USERNAME_RE.fullmatch(name):
        return None
    return name


def store_link(name):
    """A store's address from its username or seller id."""
    return f"https://{name.lower()}.{ROOT_DOMAIN}"


def resolve_product(value):
    """A product link or a permalink -> the link to fetch: the product's
    page in its store when the link names the store, else the main host's
    /l/<permalink>, which redirects there. Raises ValueError otherwise."""
    value = (value or "").strip()
    if _NAME_RE.fullmatch(value):
        return f"{SITE}/l/{value}"
    host, parts = _parsed(value)
    name = None
    if host == SHORT_DOMAIN and parts:
        name = parts[1] if parts[0] == "l" and len(parts) > 1 else parts[0]
        host = ROOT_DOMAIN
    elif (host == ROOT_DOMAIN or _store_name(host)) and len(parts) >= 2 and parts[0] == "l":
        name = parts[1]
    if name and name.endswith(".json"):
        name = name[:-5]
    if not name or not _NAME_RE.fullmatch(name):
        raise ValueError(f"Must be {PRODUCT_FORMS}.")
    return f"https://{host}/l/{name}"


def resolve_seller(value):
    """A store link (any page of the store, a product's included), a
    gumroad.com/<username> link, a username or a seller id -> the store's
    address. Raises ValueError otherwise."""
    value = (value or "").strip()
    bare = value[1:] if value.startswith("@") else value
    if _USERNAME_RE.fullmatch(bare):
        if not _store_name(f"{bare.lower()}.{ROOT_DOMAIN}"):       # the site's own subdomains (app, help ...) are no store
            raise ValueError(f"Must be {SELLER_FORMS}.")
        return store_link(bare)
    host, parts = _parsed(value)
    name = _store_name(host)
    if not name and host == ROOT_DOMAIN and len(parts) == 1 and parts[0].lower() not in _SITE_PATHS:
        name = parts[0] if _USERNAME_RE.fullmatch(parts[0]) else None
    if not name:
        raise ValueError(f"Must be {SELLER_FORMS}.")
    return store_link(name)


def store_username(link):
    """'https://o365itpros.gumroad.com/...' -> 'o365itpros'; None for a
    link that is not a store's."""
    host, _ = _parsed(link or "")
    return _store_name(host)


def resolve_category(value):
    """A category path (design/icons) or its gumroad.com link -> the path
    the site calls it by. Whether the site has it is checked against its
    category list when the search runs. Raises ValueError for another form."""
    value = (value or "").strip()
    is_link = "://" in value or value.lower().startswith((ROOT_DOMAIN + "/", "www." + ROOT_DOMAIN + "/"))
    host, parts = _parsed(value) if is_link else ("", [])      # 'design/icons' is a path, not a host named design
    path = "/".join(parts) if host == ROOT_DOMAIN else value.strip("/")
    path = path.lower()
    if host not in ("", ROOT_DOMAIN) or not _CATEGORY_RE.fullmatch(path) or path.split("/")[0] in _SITE_PATHS:
        raise ValueError("Must be a category path (design, design/icons) or a gumroad.com category link; "
                         "/gumroad/categories/list has every one.")
    return path


def resolve_attribute(value):
    """One category attribute filter as the search answer names it
    ('product_type:script'). Raises ValueError for another form."""
    value = (value or "").strip().lower()
    if not _ATTRIBUTE_RE.fullmatch(value):
        raise ValueError(f"'{value}' must be name:value (product_type:script), a `key` of the "
                         "`attributes` a category's search answer returns.")
    return value
