"""Analyst Agent — Revenue & Unit Economics Estimation.

Reads scout's Apify-collected data, then runs two tiers:
  Tier 1: Quick scan ALL brands (scout data + curl tech stack + LinkedIn web search)
  Tier 2: Deep dive TOP 10 with additional Apify calls:
    - facebook-ads-scraper → detailed ad analysis per brand
    - shopify-scraper → full product catalog + pricing
    - instagram-post-scraper → 30-post engagement analysis
    - crunchbase-scraper → funding rounds

Calculates: multi-signal revenue + Davie's unit economics + Gretta's moat score.
"""

import json
import math
import os
import subprocess

from .apify_client import run_actor, detect_tech_stack

SCOUT_INPUT = "/workspace/research/scout-findings.json"
OUTPUT_PATH = "/workspace/research/analyst-results.json"


def load_scout_data():
    with open(SCOUT_INPUT) as f:
        return json.load(f)


def _estimate_linkedin_employees(brand_name):
    """Use web search to estimate employee count (free, no Apify)."""
    # This would use web_search in the MCP context
    # Returning a placeholder structure for the pipeline
    return {"estimated_employees": None, "source": "web_search"}


def tier_1_quick_scan(brands):
    """Quick scan all brands using existing scout data + free methods."""
    print(f"[Analyst] Tier 1: Quick scanning {len(brands)} brands...")

    scanned = []
    for brand in brands:
        data = brand.get("data", {})
        ig = data.get("instagram", {})
        traffic = data.get("traffic", {})
        fb = data.get("facebook_ads", {})

        # Tech stack detection (free)
        website = data.get("website", "")
        platform = "unknown"
        if website:
            try:
                platform = detect_tech_stack(website)
            except Exception:
                pass

        # Multi-signal revenue estimation
        monthly_visits = traffic.get("monthly_visits", 0)
        followers = ig.get("followers", 0)
        ad_count = fb.get("ad_count", 0)

        # Revenue heuristic: traffic * conversion * AOV
        est_conversion = 0.025  # 2.5% avg Shopify
        est_aov = 45  # $45 avg DTC
        traffic_revenue = monthly_visits * est_conversion * est_aov * 12

        # Cross-validate with social signals
        social_multiplier = 1.0
        if followers > 100000:
            social_multiplier = 1.3
        elif followers > 50000:
            social_multiplier = 1.15
        if ad_count > 100:
            social_multiplier *= 1.2

        est_annual_revenue = traffic_revenue * social_multiplier

        # LinkedIn employee count (free)
        employee_data = _estimate_linkedin_employees(brand["name"])

        scan_result = {
            "name": brand["name"],
            "scores": brand.get("scores", {}),
            "platform": platform,
            "website": website,
            "est_annual_revenue": round(est_annual_revenue),
            "monthly_visits": monthly_visits,
            "followers": followers,
            "ad_count": ad_count,
            "employees": employee_data.get("estimated_employees"),
            "tier_1_pass": est_annual_revenue > 500_000 or ad_count > 30,
        }
        scanned.append(scan_result)

    passing = [s for s in scanned if s["tier_1_pass"]]
    print(f"[Analyst] Tier 1 complete: {len(passing)}/{len(scanned)} passed threshold")
    return scanned


def tier_2_deep_dive(top_brands):
    """Deep dive top 10 with additional Apify calls."""
    print(f"[Analyst] Tier 2: Deep diving {len(top_brands)} brands...")

    results = []
    for brand in top_brands[:10]:
        name = brand["name"]
        website = brand.get("website", "")
        deep = {"name": name, **brand}

        # 1. Detailed Facebook ad analysis
        try:
            ads = run_actor("facebook_ads", {
                "searchTerms": [name],
                "countryCode": "US",
                "adActiveStatus": "ACTIVE",
                "maxItems": 100,
            })
            ad_types = {}
            for ad in ads:
                ad_type = ad.get("adType", "unknown")
                ad_types[ad_type] = ad_types.get(ad_type, 0) + 1
            deep["ad_analysis"] = {
                "total_active_ads": len(ads),
                "ad_type_breakdown": ad_types,
                "estimated_monthly_spend": _estimate_ad_spend(len(ads)),
            }
        except Exception as e:
            print(f"[Analyst] Warning: ad analysis for {name} failed: {e}")
            deep["ad_analysis"] = None

        # 2. Shopify product catalog
        if website:
            try:
                products = run_actor("shopify_scraper", {
                    "startUrls": [{"url": website}],
                    "maxItems": 100,
                })
                prices = [p.get("price", 0) for p in products if p.get("price")]
                deep["product_catalog"] = {
                    "total_products": len(products),
                    "avg_price": round(sum(prices) / len(prices), 2) if prices else 0,
                    "min_price": min(prices) if prices else 0,
                    "max_price": max(prices) if prices else 0,
                    "price_range": f"${min(prices, default=0)}-${max(prices, default=0)}",
                }
            except Exception as e:
                print(f"[Analyst] Warning: Shopify scrape for {name} failed: {e}")
                deep["product_catalog"] = None

        # 3. Instagram 30-post engagement analysis
        try:
            posts = run_actor("instagram_post", {
                "username": name,
                "resultsLimit": 30,
            })
            likes = [p.get("likesCount", 0) for p in posts]
            comments = [p.get("commentsCount", 0) for p in posts]
            deep["engagement_analysis"] = {
                "posts_analyzed": len(posts),
                "avg_likes": round(sum(likes) / len(likes)) if likes else 0,
                "avg_comments": round(sum(comments) / len(comments)) if comments else 0,
                "engagement_trend": _calc_engagement_trend(posts),
            }
        except Exception as e:
            print(f"[Analyst] Warning: IG posts for {name} failed: {e}")
            deep["engagement_analysis"] = None

        # 4. Crunchbase funding
        try:
            funding = run_actor("crunchbase", {
                "searchTerms": [name],
                "maxItems": 5,
            })
            if funding:
                f = funding[0]
                deep["funding"] = {
                    "total_raised": f.get("totalFundingAmount", 0),
                    "last_round": f.get("lastFundingType", ""),
                    "last_round_amount": f.get("lastFundingAmount", 0),
                    "investors": f.get("investors", [])[:5],
                }
            else:
                deep["funding"] = None
        except Exception as e:
            print(f"[Analyst] Warning: Crunchbase for {name} failed: {e}")
            deep["funding"] = None

        # Calculate unit economics (Davie's framework)
        deep["unit_economics"] = _calc_unit_economics(deep)
        # Calculate moat score (Gretta's framework)
        deep["moat_score"] = _calc_moat_score(deep)

        results.append(deep)

    print(f"[Analyst] Tier 2 complete: {len(results)} brands fully analyzed")
    return results


def _estimate_ad_spend(active_ad_count):
    """Rough monthly ad spend estimate based on active ad count."""
    if active_ad_count > 200:
        return "$100K+"
    elif active_ad_count > 100:
        return "$50K-$100K"
    elif active_ad_count > 50:
        return "$20K-$50K"
    elif active_ad_count > 20:
        return "$5K-$20K"
    return "<$5K"


def _calc_engagement_trend(posts):
    """Calculate if engagement is rising, stable, or declining."""
    if len(posts) < 6:
        return "insufficient_data"
    recent = posts[:len(posts) // 2]
    older = posts[len(posts) // 2:]
    recent_avg = sum(p.get("likesCount", 0) for p in recent) / len(recent)
    older_avg = sum(p.get("likesCount", 0) for p in older) / len(older)
    if older_avg == 0:
        return "insufficient_data"
    ratio = recent_avg / older_avg
    if ratio > 1.15:
        return "rising"
    elif ratio < 0.85:
        return "declining"
    return "stable"


def _calc_unit_economics(brand_data):
    """Davie Fogarty's unit economics assessment."""
    catalog = brand_data.get("product_catalog") or {}
    avg_price = catalog.get("avg_price", 0)
    ad_analysis = brand_data.get("ad_analysis") or {}

    # Estimate COGS at 35% for DTC
    est_cogs = avg_price * 0.35
    est_gross_margin = avg_price - est_cogs
    est_gross_margin_pct = (est_gross_margin / avg_price * 100) if avg_price else 0

    # Estimate CAC from ad spend / estimated conversions
    spend_label = ad_analysis.get("estimated_monthly_spend", "<$5K")
    spend_map = {"<$5K": 2500, "$5K-$20K": 12500, "$20K-$50K": 35000,
                 "$50K-$100K": 75000, "$100K+": 150000}
    est_monthly_spend = spend_map.get(spend_label, 2500)
    monthly_visits = brand_data.get("monthly_visits", 1)
    est_monthly_conversions = monthly_visits * 0.025
    est_cac = (est_monthly_spend / est_monthly_conversions) if est_monthly_conversions else 0

    # LTV estimate (assuming 2.5 purchases/year avg for DTC)
    est_ltv = avg_price * 2.5

    return {
        "avg_price": avg_price,
        "est_cogs": round(est_cogs, 2),
        "est_gross_margin": round(est_gross_margin, 2),
        "est_gross_margin_pct": round(est_gross_margin_pct, 1),
        "est_cac": round(est_cac, 2),
        "est_ltv": round(est_ltv, 2),
        "ltv_cac_ratio": round(est_ltv / est_cac, 2) if est_cac > 0 else 0,
        "unit_economics_grade": (
            "A" if est_gross_margin_pct > 65 and (est_ltv / est_cac if est_cac else 0) > 3 else
            "B" if est_gross_margin_pct > 50 and (est_ltv / est_cac if est_cac else 0) > 2 else
            "C" if est_gross_margin_pct > 40 else "D"
        ),
    }


def _calc_moat_score(brand_data):
    """Gretta van Riel's brand moat assessment (0-100)."""
    score = 0
    ig = brand_data.get("engagement_analysis") or {}
    funding = brand_data.get("funding") or {}
    catalog = brand_data.get("product_catalog") or {}

    # Social proof strength (0-30)
    if ig.get("avg_likes", 0) > 1000:
        score += 20
    elif ig.get("avg_likes", 0) > 300:
        score += 10
    if ig.get("engagement_trend") == "rising":
        score += 10

    # Product differentiation (0-25)
    if catalog.get("total_products", 0) > 5:
        score += 15  # Product range
    avg_price = catalog.get("avg_price", 0)
    if 20 <= avg_price <= 80:
        score += 10  # Sweet spot pricing

    # Financial backing (0-20)
    if funding:
        raised = funding.get("total_raised", 0)
        if raised > 10_000_000:
            score += 20
        elif raised > 1_000_000:
            score += 15
        elif raised > 0:
            score += 10

    # Brand maturity (0-25)
    ad_analysis = brand_data.get("ad_analysis") or {}
    if ad_analysis.get("total_active_ads", 0) > 50:
        score += 15  # Sustained ad investment
    followers = brand_data.get("followers", 0)
    if followers > 100000:
        score += 10

    return {"score": score, "grade": "A" if score >= 70 else "B" if score >= 50 else "C" if score >= 30 else "D"}


def run():
    """Execute the analyst pipeline."""
    print("=" * 60)
    print("ANALYST AGENT — Revenue & Unit Economics Estimation")
    print("=" * 60)

    scout_data = load_scout_data()
    brands = scout_data.get("brands", [])

    # Tier 1: Quick scan all
    scanned = tier_1_quick_scan(brands)

    # Sort by estimated revenue, take top 10 for deep dive
    scanned.sort(key=lambda x: x.get("est_annual_revenue", 0), reverse=True)
    top_10 = [s for s in scanned if s["tier_1_pass"]][:10]

    # Tier 2: Deep dive
    deep_results = tier_2_deep_dive(top_10)

    # Write output
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    output = {
        "agent": "analyst",
        "tier_1_scanned": len(scanned),
        "tier_2_deep_dived": len(deep_results),
        "all_brands": scanned,
        "top_brands": deep_results,
    }
    with open(OUTPUT_PATH, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n[Analyst] Done! Results written to {OUTPUT_PATH}")
    return output


if __name__ == "__main__":
    run()
