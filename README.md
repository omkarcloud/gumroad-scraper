# 🚀 Gumroad Scraper

Gumroad Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Gumroad data for free.

## ✨ What Can I Get?

- 🛍️ **Full details of 750K+ products** — price & sale price, license tiers, rating breakdown, description, covers, files, refund policy, seller and dates
- 🔍 **365 categories, from 62K+ design products to 19K+ Notion templates** — search by keyword, tags, file types, price and stars, staff picks only, 8 sorts including best sellers
- 💸 **Prices in 32 currencies, 167K+ free products** — list & sale price, pay-what-you-want, subscriptions, installments, and every price converted to the currency you pick
- 🏪 **Every seller's store and every review** — bio, website, email & socials when the store names them, store rating, sections, posts, every product and its written reviews

## 🛍️ Example: A Full Gumroad Product

```json
{
  "id": "-hpnxwc3Shpf28R634jwjw==",
  "permalink": "NHefI",
  "name": "Untitled UI Figma – Figma UI kit and design system",
  "link": "https://untitledui.gumroad.com/l/untitled-ui",
  "type": "digital",
  "description": "The ultimate Figma UI kit and design system\n\nUntitled UI Figma is the world's largest and most popular Figma UI kit and design system. Kickstart any project, save thousands of hours, and level up as a designer.…",
  "thumbnail": "https://public-files.gumroad.com/0rbs9v8ox90cdm3vy15g3wp33k9c",
  "covers": [{ "type": "image", "file_type": "jpg", "link": "https://public-files.gumroad.com/a87l8ohlz3zuwt5cf99zw91zy96d", "original_width": 1600, "original_height": 900 }],
  "price": 129,
  "currency": "USD",
  "rating": {
    "average": 5.0,
    "count": 1558,
    "distribution": [{ "stars": 5, "percent": 100 }, { "stars": 4, "percent": 0 }]
  },
  "attributes": [{ "name": "Components and variants", "value": "10k+" }, { "name": "Page and dashboard examples", "value": "420+" }],
  "options": [
    { "name": "PRO SOLO", "description": "A single license for solo designers, developers, and freelancers.", "price": 129 },
    { "name": "PRO STUDIO", "description": "Up to 8 users. Perfect for small teams, agencies, and startups.", "price": 399 }
  ],
  "is_eligible_for_installments": true,
  "seller": { "username": "untitledui", "name": "Untitled UI", "link": "https://untitledui.gumroad.com", "is_verified": true, "social": { "x": "https://x.com/jordanphughes" } },
  "created_at": "2021-09-11T22:00:37Z",
  "updated_at": "2026-06-19T01:22:26Z"
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Gumroad Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/gumroad-scraper
cd gumroad-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Gumroad sits behind Cloudflare, and your own connection reaches every page: no browser, no proxy.

Gumroad lets one IP open about 20 product pages a minute. Need more? Set `GUMROAD_PROXY=http://user:pass@host:port` to a datacenter proxy that gives each connection a new IP, and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?product=https://untitledui.gumroad.com/l/untitled-ui"
```

```json
{
  "id": "-hpnxwc3Shpf28R634jwjw==",
  "permalink": "NHefI",
  "name": "Untitled UI Figma – Figma UI kit and design system",
  "link": "https://untitledui.gumroad.com/l/untitled-ui",
  "type": "digital",
  "price": 129,
  "currency": "USD",
  "rating": { "average": 5.0, "count": 1558 },
  "options": [
    { "name": "PRO SOLO", "price": 129 },
    { "name": "PRO STUDIO", "price": 399 },
    { "name": "PRO BUSINESS", "price": 999 },
    { "name": "PRO ENTERPRISE", "price": 2499 }
  ],
  "seller": { "username": "untitledui", "name": "Untitled UI", "is_verified": true },
  "created_at": "2021-09-11T22:00:37Z",
  "updated_at": "2026-06-19T01:22:26Z"
}
```

All 7 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

7 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | Price, license tiers, ratings, covers, files, seller and dates in one call |
| Search Suggestions | `/products/suggestions` | What Gumroad's search box suggests as a buyer types |
| Search Products | `/products/search` | 750K+ products by keyword, category, tag, price and stars, 36 per page |
| Product Reviews | `/products/reviews` | Written reviews with stars, date, reviewer and the seller's reply |
| Seller Details | `/sellers/details` | A store's bio, website, email, socials, rating, sections and posts (website contacts: hosted API only) |
| Seller Products | `/sellers/products` | Every product in a store, filtered and sorted your way |
| Categories | `/categories/list` | All 365 categories, with the paths a search filters by |


## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/gumroad-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=gumroad-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/gumroad-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=gumroad-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://gumroad-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/search",
    params={"query": "notion template", "sort": "best_sellers"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Gumroad Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/gumroad-scraper-github-whatsapp)

[![Ask Us by Email about Gumroad Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Gumroad%20Scraper%20API&body=I%20need%20help%20using%20the%20Gumroad%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/gumroad-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/gumroad-scraper)
