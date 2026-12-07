"""Marshmallow request schemas for every /gumroad/* route.

ONE param per input (never a sibling `url` / `id` pair):

    product    a product link (https://o365itpros.gumroad.com/l/O365IT,
               https://gumroad.com/l/cdqkg, https://gum.co/cdqkg) OR a
               permalink (cdqkg)
    seller     a store link (https://o365itpros.gumroad.com), a username
               (o365itpros) OR a seller id (4445564572393)
    category   a category path (design/icons) OR its gumroad.com link;
               /gumroad/categories/list has every one

The site ignores a category, an attribute, a sort or a currency it does not
know and answers as if it was not sent, so each is checked here or by the
endpoint: an unknown sort / currency / attribute is a 400, an unknown
category a 404.

Pages are the site's own: 36 products (what its Discover page loads at a
time), 10 reviews. The site serves the first 10,000 products of a search,
which is page 278.
"""
from marshmallow import ValidationError, fields, pre_load, validates_schema

from gumroad import refs
from schema_fields import BaseSchema as _SharedBaseSchema
from schema_fields import (ChoiceField, CommaListField, Flag, PageField, PositiveInt, Price, QueryField,
                           RefField, StrippedString)
from scraper_utils.schema import max_length as _max_length

MAX_PAGE = refs.MAX_PAGE          # 278: the site's 10,000 products at 36 a page
MAX_REVIEWS_PAGE = 2000           # 10 reviews a page; a page past the last is an empty page
MAX_QUERY_LENGTH = 200
MAX_LIST_ITEMS = 10
MAX_SECTION_LENGTH = 120

CURRENCY_HELP = ("currency of `converted_price`: " + ", ".join(refs.CURRENCIES) + " (default usd). The site converts "
                 "some products only; `price` is always the seller's own price")


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class SellerRefField(RefField):
    resolver = staticmethod(refs.resolve_seller)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class DefaultedChoice(ChoiceField):
    """A choice whose empty value means its default, as a missing one does
    (StrippedString hands back None for `?sort=`)."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None and isinstance(self.load_default, str):
            return self.load_default
        return value


class LowerListField(CommaListField):
    """'PDF, Zip' -> ['pdf', 'zip']: the site matches tags and file types
    whatever their case, and names them in lower case."""

    def __init__(self, **kwargs):
        super().__init__(upper=False, max_items=MAX_LIST_ITEMS, **kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        items = super()._deserialize(value, attr, data, **kwargs)
        if not items:
            return None
        out = []
        for item in (" ".join(i.lower().split()) for i in items):
            if len(item) > 100:
                raise ValidationError("A value is at most 100 characters.")
            if item not in out:
                out.append(item)
        return out


class AttributesField(fields.Field):
    """'product_type:script, product_type:plugin_extension' -> the keys,
    in order, repeats dropped."""

    def __init__(self, **kwargs):
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        keys = []
        for raw in str(value).split(","):
            if not raw.strip():
                continue
            try:
                key = refs.resolve_attribute(raw)
            except ValueError as e:
                raise ValidationError(str(e))
            if key not in keys:
                keys.append(key)
        if len(keys) > MAX_LIST_ITEMS:
            raise ValidationError(f"At most {MAX_LIST_ITEMS} values.")
        return keys or None


def _currency_field():
    return ChoiceField(list(refs.CURRENCIES), metadata={"description": CURRENCY_HELP})


def _page_field():
    return PageField(max_page=MAX_PAGE, metadata={"description": f"page number, from 1 ({refs.PAGE_SIZE} products a "
                                                                 f"page; the site serves {refs.MAX_RESULTS:,} "
                                                                 "products of one search, page 278)"})


def _tags_field():
    return LowerListField(metadata={"description": "comma-separated tags (notion template, productivity): products "
                                                   "carrying any of them; an answer's `facets.tags` names the tags "
                                                   "of its products"})


def _file_types_field():
    return LowerListField(metadata={"description": "comma-separated file types (pdf, zip, mp4): products with a file "
                                                   "of any of them; an answer's `facets.file_types` names them"})


def _min_price_field():
    return Price(metadata={"description": "lowest price, as a number of the product's own currency (5 or 4.99)"})


def _max_price_field():
    return Price(metadata={"description": "highest price, as a number of the product's own currency; 0 = free "
                                          "products"})


def _min_rating_field():
    return PositiveInt(max_value=5, metadata={"description": "only products rated this many stars or more (1-5)"})


class BaseSchema(_SharedBaseSchema):
    """The base of every /gumroad/* schema."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`page=`, `sort=`: a form or an
        automation that sends every field) is the absent param. Left in, it
        lost its default, a number or a flag was refused as not valid, and a
        text with a length check was a 500 (the check got None). A required
        param sent empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


class _PriceRangeSchema(BaseSchema):
    @validates_schema
    def _price_range(self, data, **kwargs):
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and low > high:
            raise ValidationError("min_price must not be above max_price.", "min_price")
        if data.get("attributes") and not data.get("category"):
            raise ValidationError("Attributes belong to a category: send `category` with them.", "attributes")


# ---- products --------------------------------------------------------------------------

class ProductsSearchSchema(_PriceRangeSchema):
    query = QueryField(required=False, load_default=None, validate=_max_length(MAX_QUERY_LENGTH),
                       metadata={"description": "search keywords (notion template); without it, every product "
                                                "the filters leave"})
    category = CategoryRefField(required=False, load_default=None,
                                metadata={"description": "category path (design, design/icons) or its gumroad.com "
                                                         "link; /gumroad/categories/list has every one"})
    tags = _tags_field()
    file_types = _file_types_field()
    attributes = AttributesField(metadata={"description": "comma-separated attribute keys of the category "
                                                          "(product_type:script), as its answer's "
                                                          "`facets.attributes` names them; needs `category`"})
    min_price = _min_price_field()
    max_price = _max_price_field()
    min_rating = _min_rating_field()
    staff_picked = Flag(metadata={"description": "true = only the products the site's staff picked"})
    sort = DefaultedChoice(dict(refs.SORTS), load_default=refs.SORTS["default"],
                           metadata={"description": "default, best_sellers, hot_and_new (new products only), "
                                                    "newest, highest_rated, most_reviewed, price_asc or price_desc"})
    currency = _currency_field()
    page = _page_field()


class ProductsDetailsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "product link (https://o365itpros.gumroad.com/l/O365IT, "
                                                       "https://gumroad.com/l/cdqkg) or permalink (cdqkg)"})
    currency = _currency_field()


class ProductsReviewsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "product link (https://o365itpros.gumroad.com/l/O365IT, "
                                                       "https://gumroad.com/l/cdqkg) or permalink (cdqkg)"})
    page = PageField(max_page=MAX_REVIEWS_PAGE,
                     metadata={"description": f"page number, from 1 ({refs.REVIEWS_PAGE_SIZE} reviews a page, "
                                              "newest first)"})


class ProductsSuggestionsSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the start of a search (notion)"})


# ---- sellers ---------------------------------------------------------------------------

class SellersDetailsSchema(BaseSchema):
    seller = SellerRefField(metadata={"description": "store link (https://o365itpros.gumroad.com), username "
                                                     "(o365itpros) or seller id (4445564572393)"})
    currency = _currency_field()


class SellersProductsSchema(_PriceRangeSchema):
    seller = SellerRefField(metadata={"description": "store link (https://o365itpros.gumroad.com), username "
                                                     "(o365itpros) or seller id (4445564572393)"})
    section = StrippedString(load_default=None, validate=_max_length(MAX_SECTION_LENGTH),
                             metadata={"description": "one product section of the store, by its id or its title, "
                                                      "as /gumroad/sellers/details lists them; without it, the "
                                                      "section with the most products"})
    query = QueryField(required=False, load_default=None, validate=_max_length(MAX_QUERY_LENGTH),
                       metadata={"description": "keywords within the store"})
    tags = _tags_field()
    file_types = _file_types_field()
    min_price = _min_price_field()
    max_price = _max_price_field()
    min_rating = _min_rating_field()
    sort = DefaultedChoice(list(refs.STORE_SORTS), load_default="default",
                           metadata={"description": "default (the order the seller set for the section), "
                                                    "hot_and_new, newest, highest_rated, most_reviewed, price_asc "
                                                    "or price_desc"})
    currency = _currency_field()
    page = _page_field()


# ---- categories ------------------------------------------------------------------------

class CategoriesListSchema(BaseSchema):
    category = CategoryRefField(required=False, load_default=None,
                                metadata={"description": "a category path or link: answers that category with "
                                                         "everything under it; without it, every category"})
