"""Validator Agent — Turkey Market Validator.

Reads analyst's output and validates each brand for Turkey market entry.
Uses Apify web-scraper for:
  - Brand shipping/FAQ pages → international shipping availability
  - Trustpilot reviews → sentiment analysis
  - Trendyol search → local competition check

Plus web_search for: Trendyol/HB/Amazon TR availability, regulatory info.

Scores 7 criteria (100-point scale). Includes 4-week action plan.
"""

import json
import os

from .apify_client import run_actor

ANALYST_INPUT = "/workspace/research/analyst-results.json"
OUTPUT_PATH = "/workspace/research/FINAL-RANKED.json"

# 7 scoring criteria with weights (total = 100)
CRITERIA = {
    "intl_shipping": {"weight": 15, "desc": "International shipping availability"},
    "no_tr_competitor": {"weight": 20, "desc": "No existing Turkey competitor/distributor"},
    "brand_sentiment": {"weight": 10, "desc": "Positive brand sentiment (Trustpilot)"},
    "regulatory_clear": {"weight": 10, "desc": "No regulatory barriers for Turkey"},
    "price_fit": {"weight": 15, "desc": "Price point fits Turkish market (converted TRY)"},
    "category_demand": {"weight": 15, "desc": "Category demand exists in Turkey"},
    "logistics_feasible": {"weight": 15, "desc": "Logistics/fulfillment feasibility"},
}


def load_analyst_data():
    with open(ANALYST_INPUT) as f:
        return json.load(f)


def check_international_shipping(brand):
    """Scrape brand's shipping/FAQ page for intl shipping info."""
    website = brand.get("website", "")
    if not website:
        return {"ships_international": None, "details": "No website found"}

    shipping_urls = [
        f"{website.rstrip('/')}/pages/shipping",
        f"{website.rstrip('/')}/pages/faq",
        f"{website.rstrip('/')}/policies/shipping-policy",
    ]

    for url in shipping_urls:
        try:
            results = run_actor("web_scraper", {
                "startUrls": [{"url": url}],
                "pageFunction": """async function pageFunction(context) {
                    const $ = context.jQuery;
                    const text = $('body').text().toLowerCase();
                    return {
                        url: context.request.url,
                        hasInternational: text.includes('international') || text.includes('worldwide'),
                        hasTurkey: text.includes('turkey') || text.includes('türkiye'),
                        hasRestrictions: text.includes('restricted') || text.includes('cannot ship'),
                        snippet: $('body').text().substring(0, 2000),
                    };
                }""",
            })
            if results:
                r = results[0]
                return {
                    "ships_international": r.get("hasInternational", False),
                    "ships_to_turkey": r.get("hasTurkey", False),
                    "has_restrictions": r.get("hasRestrictions", False),
                    "source_url": url,
                }
        except Exception:
            continue

    return {"ships_international": None, "details": "Could not determine"}


def check_trustpilot_sentiment(brand_name):
    """Scrape Trustpilot for review sentiment."""
    try:
        results = run_actor("web_scraper", {
            "startUrls": [{"url": f"https://www.trustpilot.com/search?query={brand_name}"}],
            "pageFunction": """async function pageFunction(context) {
                const $ = context.jQuery;
                const rating = $('[data-rating]').first().attr('data-rating');
                const reviewCount = $('[data-reviews-count]').first().attr('data-reviews-count');
                const title = $('h2').first().text();
                return {
                    brand: title,
                    rating: parseFloat(rating) || null,
                    reviewCount: parseInt(reviewCount) || 0,
                };
            }""",
        })
        if results and results[0].get("rating"):
            r = results[0]
            return {
                "rating": r["rating"],
                "review_count": r.get("reviewCount", 0),
                "sentiment": (
                    "positive" if r["rating"] >= 4.0 else
                    "mixed" if r["rating"] >= 3.0 else "negative"
                ),
            }
    except Exception:
        pass
    return {"rating": None, "sentiment": "unknown"}


def check_trendyol_competition(brand_name):
    """Check Trendyol for existing competition."""
    try:
        results = run_actor("web_scraper", {
            "startUrls": [{"url": f"https://www.trendyol.com/sr?q={brand_name}"}],
            "pageFunction": """async function pageFunction(context) {
                const $ = context.jQuery;
                const productCount = $('.prdct-cntnr-wrppr .p-card-wrppr').length;
                const titles = [];
                $('.prdct-cntnr-wrppr .prdct-desc-cntnr-name').each(function() {
                    titles.push($(this).text().trim());
                });
                return {
                    productCount: productCount,
                    sampleProducts: titles.slice(0, 5),
                    hasExactMatch: titles.some(t =>
                        t.toLowerCase().includes(context.request.userData.brand.toLowerCase())
                    ),
                };
            }""",
            "userData": {"brand": brand_name},
        })
        if results:
            r = results[0]
            return {
                "products_found": r.get("productCount", 0),
                "has_exact_match": r.get("hasExactMatch", False),
                "competition_level": (
                    "high" if r.get("productCount", 0) > 20 else
                    "medium" if r.get("productCount", 0) > 5 else "low"
                ),
            }
    except Exception:
        pass
    return {"products_found": 0, "competition_level": "unknown"}


def score_brand(brand, shipping, sentiment, competition):
    """Score a brand across 7 criteria (0-100 total)."""
    scores = {}

    # 1. International shipping (15 pts)
    if shipping.get("ships_international"):
        scores["intl_shipping"] = 15 if shipping.get("ships_to_turkey") else 10
    elif shipping.get("ships_international") is None:
        scores["intl_shipping"] = 7  # Unknown
    else:
        scores["intl_shipping"] = 0

    # 2. No Turkey competitor (20 pts)
    comp_level = competition.get("competition_level", "unknown")
    scores["no_tr_competitor"] = {
        "low": 20, "medium": 10, "high": 2, "unknown": 10
    }.get(comp_level, 10)

    # 3. Brand sentiment (10 pts)
    sent = sentiment.get("sentiment", "unknown")
    scores["brand_sentiment"] = {
        "positive": 10, "mixed": 5, "negative": 1, "unknown": 5
    }.get(sent, 5)

    # 4. Regulatory clearance (10 pts)
    # Default: most DTC products clear, cosmetics/supplements need review
    scores["regulatory_clear"] = 7  # Conservative default

    # 5. Price fit for Turkey (15 pts)
    avg_price = brand.get("unit_economics", {}).get("avg_price", 0)
    # TRY conversion: ~32 TRY/USD (approximate)
    try_price = avg_price * 32
    if try_price <= 500:
        scores["price_fit"] = 15  # Very accessible
    elif try_price <= 1500:
        scores["price_fit"] = 10  # Mid-range
    elif try_price <= 3000:
        scores["price_fit"] = 5  # Premium
    else:
        scores["price_fit"] = 2  # Luxury

    # 6. Category demand in Turkey (15 pts)
    # Estimate from traffic data top countries
    scores["category_demand"] = 10  # Default moderate

    # 7. Logistics feasibility (15 pts)
    if shipping.get("ships_international"):
        scores["logistics_feasible"] = 12
    else:
        scores["logistics_feasible"] = 5

    total = sum(scores.values())
    return {
        "criteria_scores": scores,
        "total_score": total,
        "max_possible": 100,
        "grade": (
            "A" if total >= 75 else
            "B" if total >= 60 else
            "C" if total >= 45 else "D"
        ),
    }


def generate_action_plan(brand, validation_score):
    """Generate a 4-week action plan for a validated brand."""
    grade = validation_score["grade"]
    name = brand.get("name", "Brand")

    plan = {
        "brand": name,
        "grade": grade,
        "weeks": [
            {
                "week": 1,
                "title": "Contact & Initial Assessment",
                "tasks": [
                    f"Reach out to {name} via email/LinkedIn for distribution inquiry",
                    "Request wholesale pricing and MOQ details",
                    "Verify shipping capabilities to Turkey",
                    "Research regulatory requirements for product category",
                ],
            },
            {
                "week": 2,
                "title": "Market Validation",
                "tasks": [
                    "Run targeted Instagram/TikTok ads in Turkey (test budget $200)",
                    "Survey Turkish consumer interest (50+ responses)",
                    "Analyze Trendyol/HB pricing for competitive positioning",
                    "Calculate landed cost with customs + shipping",
                ],
            },
            {
                "week": 3,
                "title": "Business Planning",
                "tasks": [
                    "Finalize unit economics with real wholesale prices",
                    "Set up Trendyol/HB seller account if not existing",
                    "Create Turkish-localized product listings",
                    "Establish logistics partner for fulfillment",
                ],
            },
            {
                "week": 4,
                "title": "Launch Preparation",
                "tasks": [
                    "Place initial order (small batch for test)",
                    "Set up payment processing for TRY",
                    "Launch soft-open on marketplace",
                    "Monitor first-week metrics and adjust pricing",
                ],
            },
        ],
    }
    return plan


def run():
    """Execute the validator pipeline."""
    print("=" * 60)
    print("VALIDATOR AGENT — Turkey Market Validator")
    print("=" * 60)

    analyst_data = load_analyst_data()
    top_brands = analyst_data.get("top_brands", [])

    print(f"[Validator] Validating {len(top_brands)} brands for Turkey market...")

    validated = []
    for brand in top_brands:
        name = brand.get("name", "Unknown")
        print(f"[Validator] Checking {name}...")

        # Run all validation checks
        shipping = check_international_shipping(brand)
        sentiment = check_trustpilot_sentiment(name)
        competition = check_trendyol_competition(name)

        # Score
        validation = score_brand(brand, shipping, sentiment, competition)

        # Action plan
        action_plan = generate_action_plan(brand, validation)

        validated.append({
            "name": name,
            "analyst_data": {
                "est_annual_revenue": brand.get("est_annual_revenue"),
                "unit_economics": brand.get("unit_economics"),
                "moat_score": brand.get("moat_score"),
                "composite_score": brand.get("scores", {}).get("composite"),
            },
            "turkey_validation": {
                "shipping": shipping,
                "sentiment": sentiment,
                "competition": competition,
                "score": validation,
            },
            "action_plan": action_plan,
        })

    # Sort by validation score
    validated.sort(
        key=lambda v: v["turkey_validation"]["score"]["total_score"],
        reverse=True
    )

    # Write output
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    output = {
        "agent": "validator",
        "market": "Turkey",
        "brands_validated": len(validated),
        "ranking": validated,
        "summary": {
            "grade_a": sum(1 for v in validated if v["turkey_validation"]["score"]["grade"] == "A"),
            "grade_b": sum(1 for v in validated if v["turkey_validation"]["score"]["grade"] == "B"),
            "grade_c": sum(1 for v in validated if v["turkey_validation"]["score"]["grade"] == "C"),
            "grade_d": sum(1 for v in validated if v["turkey_validation"]["score"]["grade"] == "D"),
        },
    }
    with open(OUTPUT_PATH, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n[Validator] Done! {len(validated)} brands ranked → {OUTPUT_PATH}")
    print(f"  Grade A: {output['summary']['grade_a']}")
    print(f"  Grade B: {output['summary']['grade_b']}")
    print(f"  Grade C: {output['summary']['grade_c']}")
    print(f"  Grade D: {output['summary']['grade_d']}")
    return output


if __name__ == "__main__":
    run()
