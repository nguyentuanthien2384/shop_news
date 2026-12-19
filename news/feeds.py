import json
from pathlib import Path
from urllib.parse import urlsplit

import feedparser
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.core.cache import cache

from .define import APP_VALUE_IMAGE_DEFAULT


def web_url(value):
    try:
        parts = urlsplit(value or "")
        return bool(parts.hostname and parts.scheme in ("https", "http"))
    except ValueError:
        return False


def fetch(link):
    with requests.get(link, timeout=(2, 4), stream=True) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_content(65536):
            body.extend(chunk)
            if len(body) > 2_000_000:
                return []
    result = []
    for entry in feedparser.parse(bytes(body)).entries[:50]:
        if not entry.get("title") or not web_url(entry.get("link")):
            continue
        img = BeautifulSoup(entry.get("summary", ""), "html.parser").find("img")
        src = img.get("src") if img else None
        result.append(
            {
                "title": entry.title,
                "link": entry.link,
                "pub_date": entry.get("published", ""),
                "img": src if web_url(src) else APP_VALUE_IMAGE_DEFAULT,
            }
        )
    return result


def get_entries(feed):
    if settings.LIVE_RSS and web_url(feed.link):
        key = f"rss-{feed.pk}"
        result = cache.get(key)
        if result is None:
            try:
                result = fetch(feed.link)
            except (requests.RequestException, ValueError, TypeError, UnicodeError):
                result = []
            cache.set(key, result, 300 if result else 60)
        if result:
            return result, False
    if feed.slug == "vnexpress":
        sample = json.loads(Path(__file__).with_name("rss_sample.json").read_text(encoding="utf-8"))
        return [
            {
                "title": item["title"],
                "link": item["link"],
                "pub_date": item["published"],
                "img": APP_VALUE_IMAGE_DEFAULT,
            }
            for item in sample
        ], True
    return [], False
