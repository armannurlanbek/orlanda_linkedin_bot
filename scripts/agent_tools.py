import re

import requests
from bs4 import BeautifulSoup
from langchain.tools import tool


def _tool_log(tool_name: str, message: str) -> None:
    print(f"[TOOL:{tool_name}] {message}", flush=True)


@tool
def scrape_webpage(url: str) -> str:
    """Fetch a web page URL and return readable extracted text."""
    _tool_log("scrape_webpage", f"start url={url}")
    if not url.startswith(("http://", "https://")):
        _tool_log("scrape_webpage", "invalid URL format")
        return "Invalid URL. Please provide a full URL starting with http:// or https://"

    try:
        response = requests.get(
            url,
            timeout=20,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                )
            },
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        _tool_log("scrape_webpage", f"request failed: {exc}")
        return f"Failed to fetch URL: {exc}"

    soup = BeautifulSoup(response.text, "html.parser")

    for bad_tag in soup(["script", "style", "noscript"]):
        bad_tag.decompose()

    title = (soup.title.string or "").strip() if soup.title else ""
    text = soup.get_text(separator="\n")
    text = re.sub(r"\n{2,}", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()

    if not text:
        _tool_log("scrape_webpage", "no readable text extracted")
        return f"Fetched {url} but could not extract readable text."

    max_chars = 8000
    if len(text) > max_chars:
        text = text[:max_chars] + "\n\n[Content truncated for brevity.]"
        _tool_log("scrape_webpage", f"content truncated to {max_chars} chars")

    _tool_log("scrape_webpage", f"done title={'yes' if title else 'no'} chars={len(text)}")
    if title:
        return f"URL: {url}\nTitle: {title}\n\nExtracted content:\n{text}"
    return f"URL: {url}\n\nExtracted content:\n{text}"

