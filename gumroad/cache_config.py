"""Cache TTL per /gumroad/* surface (cache.py, keyed on the validated
params). Every row is what a first-time visitor is shown; the converted
prices in it move with the day's exchange rate.
"""
from datetime import timedelta

# products/search and a store's product list: new products arrive all day,
# the best-seller and "hot and new" orders move with sales
SEARCH_CACHE = timedelta(hours=1)
# the product behind products/details and products/reviews: price, rating
# and the sales counter of a product that sells
PRODUCT_CACHE = timedelta(hours=1)
# products/reviews pages: a product gains a written review every few days
REVIEWS_CACHE = timedelta(hours=3)
# products/suggestions: follows what sells
SUGGESTIONS_CACHE = timedelta(hours=6)
# the store page behind sellers/details and sellers/products: the profile,
# the sections of the store and its posts
STORE_CACHE = timedelta(hours=3)
# the category tree, and the attributes a category has: the site changes
# them with its own releases
CATEGORIES_CACHE = timedelta(hours=24)
