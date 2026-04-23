import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import TypedDict
from urllib.parse import urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ScrapedUrlCache


class ScrapedContent(TypedDict):
    title: str | None
    text: str
    cache_hit: bool


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    path = parsed.path.rstrip("/")
    normalized = urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), path, parsed.query, ""))
    return normalized


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extract_text_from_url(url: str) -> tuple[str | None, str]:
    response = requests.get(
        url,
        timeout=settings.scrape_timeout_seconds,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        },
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    for bad_tag in soup(["script", "style", "noscript"]):
        bad_tag.decompose()

    title = (soup.title.string or "").strip() if soup.title else None
    text = soup.get_text(separator="\n")
    text = re.sub(r"\n{2,}", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()

    if len(text) > settings.max_scrape_chars:
        text = text[: settings.max_scrape_chars] + "\n\n[Content truncated for brevity.]"

    return title, text


def get_cached_or_scrape(db: Session, url: str) -> ScrapedContent:
    normalized_url = _normalize_url(url)
    url_hash = _sha256(normalized_url)
    now = _utc_now()

    cached = (
        db.query(ScrapedUrlCache)
        .filter(
            ScrapedUrlCache.url_hash == url_hash,
            ScrapedUrlCache.expires_at > now,
        )
        .first()
    )
    if cached:
        return {"title": cached.title, "text": cached.extracted_text, "cache_hit": True}

    title, extracted_text = _extract_text_from_url(normalized_url)
    if not extracted_text:
        extracted_text = f"Fetched {normalized_url} but could not extract readable text."

    expires_at = now + timedelta(hours=max(1, settings.scrape_cache_ttl_hours))
    content_hash = _sha256(extracted_text)

    if cached:
        cached.title = title
        cached.extracted_text = extracted_text
        cached.content_hash = content_hash
        cached.expires_at = expires_at
        cached.fetched_at = now
    else:
        db.add(
            ScrapedUrlCache(
                url=normalized_url,
                url_hash=url_hash,
                title=title,
                extracted_text=extracted_text,
                content_hash=content_hash,
                fetched_at=now,
                expires_at=expires_at,
            )
        )
    db.commit()

    return {"title": title, "text": extracted_text, "cache_hit": False}
