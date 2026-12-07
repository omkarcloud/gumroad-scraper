"""Configuration for the Gumroad Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT            port the API listens on (default 8000)
    GUMROAD_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                    (default: none, requests go out from your own connection).
                    Your own connection reaches every page. Gumroad lets one IP
                    open about 20 product pages a minute (product details, and
                    the first reviews call of a product); for more than that,
                    set a datacenter proxy that gives each connection a new IP.
    CACHE           0 fetches anew on every call (default 1: an answer is kept in memory for
                    a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

GUMROAD_PROXY = os.environ.get("GUMROAD_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
GUMROAD_BLOCK_HOLD_S = 30
GUMROAD_DEFAULT_CURRENCY = 'usd'
GUMROAD_EXIT = GUMROAD_PROXY      # the exit every session leaves through: your proxy, or direct
GUMROAD_FALLBACK_EXITS = ()      # proxy URLs that take the product pages past GUMROAD_LOADS_PER_WINDOW a minute,
                                 # your own connection keeping the rest; () = every request on GUMROAD_EXIT
GUMROAD_LOADS_PER_ADDRESS = 15
GUMROAD_LOADS_PER_WINDOW = 15
GUMROAD_LOADS_WINDOW_S = 60
MAX_RETRIES = 3
RETRY_BACKOFF = 2
