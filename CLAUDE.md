# Shopify VibCode — DTC Brand Research Agent System

## Overview
3-agent team for discovering, analyzing, and validating DTC (Direct-to-Consumer)
brands for potential Shopify store acquisition or partnership in the Turkey market.

## Agent Team
1. **Scout** — Multi-Method Brand Discovery (Davie Fogarty + Gretta van Riel + Arie Scherson)
2. **Analyst** — Revenue & Unit Economics Estimation
3. **Validator** — Turkey Market Validator

## Apify Configuration
- **MCP Server**: https://mcp.apify.com (already connected)
- **Auth**: `APIFY_TOKEN` env var or `Authorization: Bearer <token>` header
- **Base URL**: https://api.apify.com/v2
- See `config/settings.json` for full actor mapping

### Apify Actors Used
| Actor | Purpose | Agent |
|-------|---------|-------|
| `apify/facebook-ads-scraper` | Meta Ad Library scraping | Scout, Analyst |
| `apify/instagram-hashtag-scraper` | Hashtag discovery | Scout |
| `apify/instagram-profile-scraper` | Profile metrics | Scout |
| `apify/instagram-reel-scraper` | Viral content check | Scout |
| `apify/instagram-post-scraper` | Engagement analysis | Analyst |
| `clockworks/free-tiktok-scraper` | TikTok metrics | Scout |
| `emastra/google-trends-scraper` | Trend validation | Scout |
| `curious_coder/similarweb-scraper` | Traffic estimation | Scout |
| `dtrungtin/shopify-scraper` | Product catalog + pricing | Analyst |
| `tri_angle/crunchbase-scraper` | Funding rounds | Analyst |
| `apify/web-scraper` | General web scraping | Validator |

### Free Methods (No Apify)
- **Tech stack detection**: `curl -sI <url>` — check headers for Shopify/platform
- **LinkedIn employee count**: `web_search` — estimate company size

## Scoring Framework

### Davie Fogarty's 5-Step Filter
1. **Market Size**: TAM > $1B, growing category
2. **Product-Market Fit**: Solves real problem, repeat purchase potential
3. **Unit Economics**: >60% gross margin, <$30 CAC target, >3x LTV/CAC
4. **Scalability**: Not geographically limited, digital marketing friendly
5. **Defensibility**: Brand moat, proprietary formulation, community

### Gretta van Riel's P.S.S.P. Framework
- **P**roblem: Clear pain point solved
- **S**tory: Compelling brand narrative
- **S**ocial Proof: UGC, reviews, influencer presence
- **P**roduct: Instagrammable, shareable, under $50 ideal

### Arie Scherson's Signals
- Viral TikTok/Reels content (>1M views)
- High ad spend (50+ active Meta ads)
- Rising Google Trends (upward trajectory)
- Strong SimilarWeb traffic (>100K monthly)
- Recent funding or press mentions

## Output Files
- `/workspace/research/scout-findings.json` — 15-20 filtered brands
- `/workspace/research/analyst-results.json` — Revenue + unit economics
- `/workspace/research/FINAL-RANKED.json` — Turkey-validated, scored, ranked

## Budget
- Light session: ~$3-5 (covered by free tier)
- Full session: ~$5-10 (Starter plan at $29 covers easily)
