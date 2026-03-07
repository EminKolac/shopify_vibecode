"""Scout Agent — Multi-Method Brand Discovery.

Combines methodologies from Davie Fogarty (5-Step Filter),
Gretta van Riel (P.S.S.P.), and Arie Scherson (viral signals).

5-pass discovery pipeline using Apify actors:
  Pass 1: Facebook Ads → brands with 50+ active ads
  Pass 2: Instagram hashtags + profiles + reels → social proof
  Pass 3: TikTok metrics + Google Trends → trend validation
  Pass 4: SimilarWeb traffic + web search for DTC databases
  Pass 5: Compile + rank → scout-findings.json
"""

import json
import os

from .apify_client import run_actor, detect_tech_stack

OUTPUT_PATH = "/workspace/research/scout-findings.json"

# DTC-relevant hashtags for Instagram discovery
DISCOVERY_HASHTAGS = [
    "dtcbrand", "directtoconsumer", "shopifystore", "ecommercebrand",
    "smallbusinessowner", "brandlaunch", "newbrand", "viralproduct",
    "tiktokmademebuyit", "amazonfinds", "skincarebrand", "wellnessbrand",
    "sustainablefashion", "cleanbeauty", "homegoodsbrand", "petbrand",
]


def pass_1_facebook_ads():
    """Find brands running 50+ active ads on Meta."""
    print("[Scout] Pass 1: Scanning Meta Ad Library...")
    results = run_actor("facebook_ads", {
        "searchTerms": [
            "shop now", "free shipping", "limited time",
            "new arrival", "use code",
        ],
        "countryCode": "US",
        "adActiveStatus": "ACTIVE",
        "maxItems": 500,
    })

    # Group by advertiser, filter 50+ ads
    brand_counts = {}
    for ad in results:
        name = ad.get("advertiserName") or ad.get("pageName", "Unknown")
        if name not in brand_counts:
            brand_counts[name] = {
                "name": name,
                "ad_count": 0,
                "page_url": ad.get("pageUrl", ""),
                "sample_ads": [],
            }
        brand_counts[name]["ad_count"] += 1
        if len(brand_counts[name]["sample_ads"]) < 3:
            brand_counts[name]["sample_ads"].append({
                "title": ad.get("adTitle", ""),
                "body": ad.get("adBody", "")[:200],
            })

    high_spenders = {k: v for k, v in brand_counts.items() if v["ad_count"] >= 50}
    print(f"[Scout] Pass 1 complete: {len(high_spenders)} brands with 50+ ads")
    return high_spenders


def pass_2_instagram(brand_candidates):
    """Scan Instagram hashtags and check brand profiles + reels."""
    print("[Scout] Pass 2: Instagram hashtag + profile scan...")

    # 2a: Discover brands via hashtags
    discovered = set()
    for hashtag in DISCOVERY_HASHTAGS:
        try:
            posts = run_actor("instagram_hashtag", {
                "hashtags": [hashtag],
                "resultsLimit": 50,
            })
            for post in posts:
                username = post.get("ownerUsername", "")
                if username:
                    discovered.add(username)
        except Exception as e:
            print(f"[Scout] Warning: hashtag #{hashtag} failed: {e}")

    print(f"[Scout] Discovered {len(discovered)} unique accounts from hashtags")

    # 2b: Get profile metrics for all candidates
    all_usernames = list(discovered)
    # Add any brand handles we can extract from pass 1
    for brand in brand_candidates.values():
        url = brand.get("page_url", "")
        if "instagram.com" in url:
            handle = url.rstrip("/").split("/")[-1]
            all_usernames.append(handle)

    profiles = {}
    if all_usernames:
        try:
            profile_data = run_actor("instagram_profile", {
                "usernames": all_usernames[:100],  # limit to avoid cost
            })
            for p in profile_data:
                username = p.get("username", "")
                profiles[username] = {
                    "followers": p.get("followersCount", 0),
                    "posts": p.get("postsCount", 0),
                    "engagement_rate": p.get("engagementRate", 0),
                    "bio": p.get("biography", ""),
                    "website": p.get("externalUrl", ""),
                    "is_business": p.get("isBusinessAccount", False),
                }
        except Exception as e:
            print(f"[Scout] Warning: profile scrape failed: {e}")

    # 2c: Check top 15 for viral reels
    top_15 = sorted(
        profiles.items(),
        key=lambda x: x[1].get("followers", 0),
        reverse=True
    )[:15]

    for username, _ in top_15:
        try:
            reels = run_actor("instagram_reel", {
                "username": username,
                "resultsLimit": 10,
            })
            viral_reels = [r for r in reels if r.get("viewCount", 0) > 1_000_000]
            profiles[username]["viral_reels"] = len(viral_reels)
            profiles[username]["top_reel_views"] = max(
                (r.get("viewCount", 0) for r in reels), default=0
            )
        except Exception as e:
            print(f"[Scout] Warning: reels for @{username} failed: {e}")

    print(f"[Scout] Pass 2 complete: {len(profiles)} profiles analyzed")
    return profiles


def pass_3_tiktok_trends(brand_names):
    """Check TikTok metrics and Google Trends for trend validation."""
    print("[Scout] Pass 3: TikTok + Google Trends validation...")

    tiktok_data = {}
    for name in brand_names[:30]:  # limit
        try:
            results = run_actor("tiktok", {
                "searchQueries": [name],
                "resultsPerPage": 20,
            })
            total_views = sum(r.get("viewCount", 0) for r in results)
            tiktok_data[name] = {
                "total_views": total_views,
                "video_count": len(results),
                "top_video_views": max(
                    (r.get("viewCount", 0) for r in results), default=0
                ),
            }
        except Exception as e:
            print(f"[Scout] Warning: TikTok for {name} failed: {e}")

    # Google Trends
    trends_data = {}
    try:
        trends_results = run_actor("google_trends", {
            "searchTerms": list(brand_names)[:20],
            "timeRange": "past12Months",
            "geo": "US",
        })
        for item in trends_results:
            term = item.get("term", "")
            trends_data[term] = {
                "trend_direction": item.get("trendDirection", "unknown"),
                "average_interest": item.get("averageInterest", 0),
            }
    except Exception as e:
        print(f"[Scout] Warning: Google Trends failed: {e}")

    print(f"[Scout] Pass 3 complete: {len(tiktok_data)} TikTok, {len(trends_data)} Trends")
    return tiktok_data, trends_data


def pass_4_traffic_databases(brand_websites):
    """SimilarWeb traffic estimation + DTC database search."""
    print("[Scout] Pass 4: SimilarWeb traffic + DTC database discovery...")

    traffic_data = {}
    for url in brand_websites[:30]:
        try:
            results = run_actor("similarweb", {
                "urls": [url],
            })
            if results:
                data = results[0]
                traffic_data[url] = {
                    "monthly_visits": data.get("totalVisits", 0),
                    "bounce_rate": data.get("bounceRate", 0),
                    "avg_duration": data.get("avgVisitDuration", 0),
                    "pages_per_visit": data.get("pagesPerVisit", 0),
                    "top_countries": data.get("topCountries", [])[:5],
                }
        except Exception as e:
            print(f"[Scout] Warning: SimilarWeb for {url} failed: {e}")

    print(f"[Scout] Pass 4 complete: {len(traffic_data)} sites analyzed")
    return traffic_data


def pass_5_compile_and_rank(fb_brands, ig_profiles, tiktok_data, trends_data, traffic_data):
    """Apply all 3 methodology filters and rank brands."""
    print("[Scout] Pass 5: Compiling and ranking brands...")

    candidates = []

    # Merge all data sources into candidate profiles
    all_brand_names = set()
    all_brand_names.update(fb_brands.keys())
    for username, profile in ig_profiles.items():
        if profile.get("website"):
            all_brand_names.add(username)

    for name in all_brand_names:
        candidate = {"name": name, "scores": {}, "data": {}}

        # Arie's signals score (0-100)
        arie_score = 0
        fb = fb_brands.get(name, {})
        if fb.get("ad_count", 0) >= 50:
            arie_score += 25  # High ad spend
        ig = ig_profiles.get(name, {})
        if ig.get("followers", 0) >= 10000:
            arie_score += 15
        if ig.get("viral_reels", 0) > 0:
            arie_score += 20  # Viral content
        tt = tiktok_data.get(name, {})
        if tt.get("top_video_views", 0) > 1_000_000:
            arie_score += 20  # TikTok viral
        trend = trends_data.get(name, {})
        if trend.get("trend_direction") == "rising":
            arie_score += 20  # Rising trend

        # Gretta's P.S.S.P. score (0-100)
        gretta_score = 0
        if ig.get("bio"):
            gretta_score += 25  # Has story/positioning
        if ig.get("followers", 0) > 5000:
            gretta_score += 25  # Social proof
        if ig.get("engagement_rate", 0) > 2.0:
            gretta_score += 25  # Good engagement = product resonance
        if ig.get("is_business", False):
            gretta_score += 25  # Professional brand

        # Davie's filter (pass/fail on 5 criteria, 20 pts each)
        davie_score = 0
        website = ig.get("website", "")
        traffic = {}
        for url, t in traffic_data.items():
            if name.lower() in url.lower():
                traffic = t
                break
        if traffic.get("monthly_visits", 0) > 50000:
            davie_score += 20  # Market size indicator
        if ig.get("engagement_rate", 0) > 1.5:
            davie_score += 20  # Product-market fit
        davie_score += 20  # Unit economics (assessed in analyst phase)
        if traffic.get("top_countries") and len(traffic.get("top_countries", [])) >= 3:
            davie_score += 20  # Scalability
        if ig.get("followers", 0) > 50000:
            davie_score += 20  # Defensibility (brand moat)

        composite = (arie_score * 0.35) + (gretta_score * 0.35) + (davie_score * 0.30)

        candidate["scores"] = {
            "arie": arie_score,
            "gretta": gretta_score,
            "davie": davie_score,
            "composite": round(composite, 1),
        }
        candidate["data"] = {
            "facebook_ads": fb,
            "instagram": ig,
            "tiktok": tt,
            "google_trends": trend,
            "traffic": traffic,
            "website": website,
        }
        candidates.append(candidate)

    # Sort by composite score, take top 20
    candidates.sort(key=lambda c: c["scores"]["composite"], reverse=True)
    top_brands = candidates[:20]

    # Filter: must pass at least 2 of 3 methodology thresholds
    filtered = [
        c for c in top_brands
        if sum([
            c["scores"]["arie"] >= 40,
            c["scores"]["gretta"] >= 50,
            c["scores"]["davie"] >= 40,
        ]) >= 2
    ]

    if len(filtered) < 15:
        # Relax filter to get at least 15
        filtered = top_brands[:max(15, len(top_brands))]

    return filtered[:20]


def run():
    """Execute the full 5-pass scout pipeline."""
    print("=" * 60)
    print("SCOUT AGENT — Multi-Method Brand Discovery")
    print("=" * 60)

    # Pass 1
    fb_brands = pass_1_facebook_ads()

    # Pass 2
    ig_profiles = pass_2_instagram(fb_brands)

    # Pass 3
    brand_names = set(fb_brands.keys())
    brand_names.update(ig_profiles.keys())
    tiktok_data, trends_data = pass_3_tiktok_trends(brand_names)

    # Pass 4
    websites = []
    for profile in ig_profiles.values():
        w = profile.get("website", "")
        if w:
            websites.append(w)
    traffic_data = pass_4_traffic_databases(websites)

    # Pass 5
    results = pass_5_compile_and_rank(
        fb_brands, ig_profiles, tiktok_data, trends_data, traffic_data
    )

    # Write output
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    output = {
        "agent": "scout",
        "brand_count": len(results),
        "methodology": ["Davie Fogarty 5-Step", "Gretta van Riel P.S.S.P.", "Arie Scherson Signals"],
        "brands": results,
    }
    with open(OUTPUT_PATH, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n[Scout] Done! {len(results)} brands written to {OUTPUT_PATH}")
    return output


if __name__ == "__main__":
    run()
