"""Shared Apify client for all agents. Wraps the Apify REST API."""

import json
import os
import time
import urllib.request
import urllib.error


APIFY_BASE_URL = "https://api.apify.com/v2"

# Actor name mapping
ACTORS = {
    "facebook_ads": "apify/facebook-ads-scraper",
    "instagram_hashtag": "apify/instagram-hashtag-scraper",
    "instagram_profile": "apify/instagram-profile-scraper",
    "instagram_reel": "apify/instagram-reel-scraper",
    "instagram_post": "apify/instagram-post-scraper",
    "tiktok": "clockworks/free-tiktok-scraper",
    "google_trends": "emastra/google-trends-scraper",
    "similarweb": "curious_coder/similarweb-scraper",
    "shopify_scraper": "dtrungtin/shopify-scraper",
    "crunchbase": "tri_angle/crunchbase-scraper",
    "web_scraper": "apify/web-scraper",
}


def get_token():
    token = os.environ.get("APIFY_TOKEN")
    if not token:
        # Fallback: read from .env file
        env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    if line.startswith("APIFY_TOKEN="):
                        token = line.split("=", 1)[1].strip()
                        break
    if not token:
        # Fallback: read from config/settings.json
        settings_path = os.path.join(os.path.dirname(__file__), "..", "config", "settings.json")
        if os.path.exists(settings_path):
            import json as _json
            with open(settings_path) as f:
                settings = _json.load(f)
            token = settings.get("apify", {}).get("env", {}).get("APIFY_TOKEN")
    if not token:
        raise RuntimeError(
            "APIFY_TOKEN not set. Get one at https://console.apify.com/sign-up"
        )
    return token


def _request(method, url, data=None):
    """Make an authenticated request to the Apify API."""
    token = get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode())


def run_actor(actor_key, input_data, wait_secs=300):
    """Run an Apify actor synchronously and return dataset items.

    Args:
        actor_key: Key from ACTORS dict or full actor name (e.g. "apify/web-scraper")
        input_data: Dict of actor input parameters
        wait_secs: Max seconds to wait for completion
    """
    actor_name = ACTORS.get(actor_key, actor_key)
    encoded_name = actor_name.replace("/", "~")
    url = f"{APIFY_BASE_URL}/acts/{encoded_name}/runs?waitForFinish={wait_secs}"
    result = _request("POST", url, input_data)

    run_id = result["data"]["id"]
    status = result["data"]["status"]

    if status != "SUCCEEDED":
        # Poll until done
        for _ in range(wait_secs // 5):
            time.sleep(5)
            run_info = _request("GET", f"{APIFY_BASE_URL}/actor-runs/{run_id}")
            status = run_info["data"]["status"]
            if status in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"):
                break

    if status != "SUCCEEDED":
        raise RuntimeError(f"Actor {actor_name} run {run_id} ended with status: {status}")

    dataset_id = result["data"]["defaultDatasetId"]
    return get_dataset_items(dataset_id)


def get_dataset_items(dataset_id, limit=1000, offset=0):
    """Fetch items from an Apify dataset."""
    url = f"{APIFY_BASE_URL}/datasets/{dataset_id}/items?limit={limit}&offset={offset}"
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def detect_tech_stack(url):
    """Detect e-commerce platform via HTTP headers (free, no Apify)."""
    import subprocess

    result = subprocess.run(
        ["curl", "-sI", "-L", "--max-time", "10", url],
        capture_output=True, text=True
    )
    headers = result.stdout.lower()
    platforms = {
        "shopify": "x-shopid" in headers or "shopify" in headers,
        "woocommerce": "woocommerce" in headers or "x-wc" in headers,
        "bigcommerce": "bigcommerce" in headers or "x-bc" in headers,
        "magento": "magento" in headers or "x-magento" in headers,
    }
    detected = [p for p, found in platforms.items() if found]
    return detected[0] if detected else "unknown"
