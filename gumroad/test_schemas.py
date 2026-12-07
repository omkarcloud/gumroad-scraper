"""Offline tests for the /gumroad/* request schemas and the reference
resolvers behind them.

    python -m pytest gumroad/test_schemas.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gumroad import refs, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

STORE_PRODUCT = "https://o365itpros.gumroad.com/l/O365IT"


def ok(schema, query):
    data, error = load_query(schema, query)
    assert error is None, error
    return data


def bad(schema, query):
    data, error = load_query(schema, query)
    assert data is None
    return error["error"]


# ---- resolvers -------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("cdqkg", "https://gumroad.com/l/cdqkg"),
    ("O365IT", "https://gumroad.com/l/O365IT"),
    (STORE_PRODUCT, STORE_PRODUCT),
    (STORE_PRODUCT + "?layout=discover&recommended_by=search", STORE_PRODUCT),
    (STORE_PRODUCT + ".json", STORE_PRODUCT),
    ("o365itpros.gumroad.com/l/O365IT/", STORE_PRODUCT),
    ("https://gumroad.com/l/cdqkg", "https://gumroad.com/l/cdqkg"),
    ("https://www.gumroad.com/l/cdqkg/some-offer-code", "https://gumroad.com/l/cdqkg"),
    ("https://gum.co/cdqkg", "https://gumroad.com/l/cdqkg"),
    ("https://gum.co/l/cdqkg", "https://gumroad.com/l/cdqkg"),
    ("https://5497207276282.gumroad.com/l/abc", "https://5497207276282.gumroad.com/l/abc"),
])
def test_resolve_product(value, expected):
    assert refs.resolve_product(value) == expected


@pytest.mark.parametrize("value", [
    "", "a b", "https://example.com/l/cdqkg", "https://o365itpros.gumroad.com", "https://gumroad.com/discover",
    "https://o365itpros.gumroad.com/p/a-post", "https://gumroad.com/l/", "ftp://gumroad.com/l/cdqkg",
])
def test_resolve_product_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_product(value)
    assert "product link" in str(e.value)


@pytest.mark.parametrize("value, expected", [
    ("o365itpros", "https://o365itpros.gumroad.com"),
    ("@O365ITPros", "https://o365itpros.gumroad.com"),
    ("4445564572393", "https://4445564572393.gumroad.com"),
    ("https://o365itpros.gumroad.com", "https://o365itpros.gumroad.com"),
    ("https://o365itpros.gumroad.com/?recommended_by=search", "https://o365itpros.gumroad.com"),
    (STORE_PRODUCT, "https://o365itpros.gumroad.com"),
    ("mrbio.gumroad.com/p/a-post", "https://mrbio.gumroad.com"),
    ("https://gumroad.com/mrbio", "https://mrbio.gumroad.com"),
])
def test_resolve_seller(value, expected):
    assert refs.resolve_seller(value) == expected


@pytest.mark.parametrize("value", [
    "", "a b", "https://example.com/mrbio", "https://gumroad.com/discover", "https://gumroad.com/l/cdqkg",
    "https://gumroad.com", "https://app.gumroad.com", "https://gumroad.com/design/icons",
    "app", "Help", "@discover",                 # the site's own subdomains, as a bare name too
])
def test_resolve_seller_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_seller(value)
    assert "store link" in str(e.value)


def test_store_username():
    assert refs.store_username("https://o365itpros.gumroad.com/l/O365IT") == "o365itpros"
    assert refs.store_username("https://gumroad.com/l/cdqkg") is None
    assert refs.store_username("https://example.com") is None and refs.store_username(None) is None


@pytest.mark.parametrize("value, expected", [
    ("design", "design"),
    ("Design/Icons", "design/icons"),
    ("/3d/3d-assets/", "3d/3d-assets"),
    ("https://gumroad.com/design/icons?sort=newest", "design/icons"),
    ("gumroad.com/software-development", "software-development"),
])
def test_resolve_category(value, expected):
    assert refs.resolve_category(value) == expected


@pytest.mark.parametrize("value", ["", "no such", "https://example.com/design", "https://gumroad.com/l/cdqkg",
                                   "https://gumroad.com/discover", "a/b/c/d/e", "design//icons"])
def test_resolve_category_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_category(value)
    assert "/gumroad/categories/list" in str(e.value)


def test_resolve_attribute():
    assert refs.resolve_attribute(" Product_Type:Script ") == "product_type:script"
    assert refs.resolve_attribute("poly_count:low-poly_under_10k") == "poly_count:low-poly_under_10k"   # the site's own key
    for value in ("", "script", "a:b:c", "product type:script"):
        with pytest.raises(ValueError):
            refs.resolve_attribute(value)


def test_the_page_table():
    assert refs.PAGE_SIZE == 36 and refs.MAX_PAGE == 278 and refs.MAX_PAGE * refs.PAGE_SIZE >= refs.MAX_RESULTS
    assert len(refs.CURRENCIES) == 32 and set(refs.SINGLE_UNIT_CURRENCIES) <= set(refs.CURRENCIES)
    assert set(refs.STORE_SORTS) < set(refs.SORTS)


# ---- products/search -------------------------------------------------------------------

def test_search_defaults():
    assert ok(schemas.ProductsSearchSchema, {}) == {
        "query": None, "category": None, "tags": None, "file_types": None, "attributes": None, "min_price": None,
        "max_price": None, "min_rating": None, "staff_picked": None, "sort": "default", "currency": None, "page": 1}


def test_search_takes_every_filter():
    data = ok(schemas.ProductsSearchSchema, {
        "query": "  notion   template ", "category": "https://gumroad.com/software-development",
        "tags": "Notion Template, productivity,notion template", "file_types": "PDF,zip",
        "attributes": "product_type:script, Product_Type:Script,product_type:cli_tool", "min_price": "5",
        "max_price": "49.5", "min_rating": "4", "staff_picked": "true", "sort": "PRICE_ASC", "currency": "EUR",
        "page": "278"})
    assert data == {
        "query": "notion template", "category": "software-development", "tags": ["notion template", "productivity"],
        "file_types": ["pdf", "zip"], "attributes": ["product_type:script", "product_type:cli_tool"], "min_price": 5.0,
        "max_price": 49.5, "min_rating": 4, "staff_picked": True, "sort": "price_asc", "currency": "eur", "page": 278}


def test_search_empty_values_mean_not_sent():
    data = ok(schemas.ProductsSearchSchema, {"query": "", "sort": "", "currency": "", "tags": " , ", "category": ""})
    assert (data["query"], data["sort"], data["currency"], data["tags"], data["category"]) == (
        None, "default", None, None, None)


@pytest.mark.parametrize("query, word", [
    ({"sort": "cheapest"}, "sort: Must be one of: default, best_sellers"),
    ({"currency": "xxx"}, "currency: Must be one of: usd, gbp"),
    ({"page": "0"}, "page"),
    ({"page": "279"}, "less than or equal to 278"),
    ({"min_rating": "6"}, "min_rating"),
    ({"min_price": "-1"}, "min_price"),
    ({"min_price": "9", "max_price": "2"}, "min_price must not be above max_price"),
    ({"attributes": "product_type:script"}, "send `category` with them"),
    ({"attributes": "script", "category": "design"}, "must be name:value"),
    ({"category": "no such category"}, "/gumroad/categories/list"),
    ({"staff_picked": "maybe"}, "staff_picked"),
    ({"query": "x" * 201}, "query"),
    ({"tags": ",".join(f"t{n}" for n in range(11))}, "At most 10 values"),
    ({"limit": "10"}, "limit: Unknown field"),
])
def test_search_rejects(query, word):
    assert word in bad(schemas.ProductsSearchSchema, query)


# ---- the other routes ------------------------------------------------------------------

def test_details_and_reviews_take_one_product_param():
    assert ok(schemas.ProductsDetailsSchema, {"product": "https://gum.co/cdqkg"}) == {
        "product": "https://gumroad.com/l/cdqkg", "currency": None}
    assert ok(schemas.ProductsDetailsSchema, {"product": STORE_PRODUCT, "currency": "jpy"}) == {
        "product": STORE_PRODUCT, "currency": "jpy"}
    assert ok(schemas.ProductsReviewsSchema, {"product": "cdqkg", "page": "3"}) == {
        "product": "https://gumroad.com/l/cdqkg", "page": 3}
    for schema in (schemas.ProductsDetailsSchema, schemas.ProductsReviewsSchema):
        assert "product: Missing data" in bad(schema, {})
        assert "product link" in bad(schema, {"product": "https://example.com/l/x"})
        assert "Unknown field" in bad(schema, {"product": "cdqkg", "url": STORE_PRODUCT})
    assert "page" in bad(schemas.ProductsReviewsSchema, {"product": "cdqkg", "page": "0"})


def test_suggestions():
    assert ok(schemas.ProductsSuggestionsSchema, {"query": " notion "}) == {"query": "notion"}
    assert "query" in bad(schemas.ProductsSuggestionsSchema, {})
    assert "query" in bad(schemas.ProductsSuggestionsSchema, {"query": "x" * 101})


def test_sellers():
    assert ok(schemas.SellersDetailsSchema, {"seller": "@mrbio"}) == {"seller": "https://mrbio.gumroad.com",
                                                                       "currency": None}
    assert ok(schemas.SellersProductsSchema, {"seller": STORE_PRODUCT, "section": " All  Products ", "sort": "newest",
                                              "query": "crm", "tags": "Notion", "min_rating": "4", "page": "2"}) == {
        "seller": "https://o365itpros.gumroad.com", "section": "All Products", "query": "crm", "tags": ["notion"],
        "file_types": None, "min_price": None, "max_price": None, "min_rating": 4, "sort": "newest",
        "currency": None, "page": 2}
    assert ok(schemas.SellersProductsSchema, {"seller": "mrbio", "sort": ""})["sort"] == "default"
    assert "store link" in bad(schemas.SellersDetailsSchema, {"seller": "https://example.com"})
    assert "seller: Missing data" in bad(schemas.SellersProductsSchema, {})
    assert "sort: Must be one of: default, hot_and_new" in bad(schemas.SellersProductsSchema,
                                                               {"seller": "mrbio", "sort": "best_sellers"})
    assert "min_price must not be above max_price" in bad(schemas.SellersProductsSchema,
                                                          {"seller": "mrbio", "min_price": "5", "max_price": "1"})


def test_categories_list():
    assert ok(schemas.CategoriesListSchema, {}) == {"category": None}
    assert ok(schemas.CategoriesListSchema, {"category": "https://gumroad.com/design"}) == {"category": "design"}
    assert "/gumroad/categories/list" in bad(schemas.CategoriesListSchema, {"category": "a b"})


def test_every_param_is_described():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and name.endswith("Schema") \
                and not name.startswith("_") and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name}"


# ---- empty params (a form or an automation that sends every field) -------------------

from marshmallow import Schema as _Schema  # noqa: E402
from schema_fields import load_query as _load_query  # noqa: E402

_REQUIRED = {"product": "njhyj", "query": "notion", "seller": "theaccountantguy"}
# what a schema needs besides the values above before it loads at all
_ALSO = {}
_EVERY_SCHEMA = [value for value in vars(schemas).values()
                 if isinstance(value, type) and issubclass(value, _Schema) and value.__module__ == schemas.__name__
                 and value is not schemas.BaseSchema and not value.__name__.startswith("_")]


@pytest.mark.parametrize("schema", _EVERY_SCHEMA, ids=lambda s: s.__name__)
def test_an_empty_optional_param_is_the_absent_param(schema):
    # `page=` was refused as not a valid integer, `sort=` lost its default, a text with a length check was a 500
    fields = {field.data_key or name: field for name, field in schema().fields.items()}
    also = _ALSO.get(schema.__name__, {})
    base = {**{key: _REQUIRED[key] for key, field in fields.items() if field.required}, **also}
    expected, error = _load_query(schema, base)
    assert error is None, error
    for key, field in fields.items():
        for empty in ("", "  "):
            data, error = _load_query(schema, dict(base, **{key: empty}))
            if field.required:
                assert data is None and key in error["errors"], key
            elif key not in also:
                assert error is None and data == expected, key
    everything = {key: "" for key in fields if key not in base}
    assert _load_query(schema, dict(base, **everything)) == (expected, None)
