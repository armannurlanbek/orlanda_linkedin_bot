import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parents[2]
DATASET_PATH = ROOT / "roman_linkedin_posts_json.json"


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _run_sql(sql: str) -> str:
    command = [
        "docker",
        "exec",
        "-e",
        "PGPASSWORD=rag_password",
        "roman_rag_postgres",
        "psql",
        "-U",
        "rag_user",
        "-d",
        "rag_db",
        "-At",
        "-c",
        sql,
    ]
    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (result.stdout or "").strip()


def _load_posts(limit: int = 7) -> list[dict[str, Any]]:
    raw = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    posts: list[dict[str, Any]] = []
    for item in raw:
        text = str(item.get("text", "")).strip()
        if len(text) < 20:
            continue
        posts.append(
            {
                "content": text,
                "language": "he",
                "postType": str(item.get("post_type", "general")),
                "sourceType": "linkedin",
                "sourceRef": str(item.get("url", ""))[:1024] or None,
            }
        )
        if len(posts) >= limit:
            break
    return posts


def main() -> None:
    base_url = os.getenv("E2E_BASE_URL", "http://localhost:8000")
    token = os.getenv("E2E_API_TOKEN", "dev-token")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    print("1) Health check")
    health_resp = requests.get(f"{base_url}/health", timeout=15)
    _assert(health_resp.status_code == 200, f"health status={health_resp.status_code}")
    print("   OK:", health_resp.json())

    print("2) Auth check (missing token should be 401)")
    auth_resp = requests.post(
        f"{base_url}/chat/generate",
        json={
            "chatId": "auth-check",
            "message": "test",
            "history": [],
            "language": "he",
            "postType": "general",
        },
        timeout=20,
    )
    _assert(auth_resp.status_code == 401, f"expected 401, got {auth_resp.status_code}")
    print("   OK: 401 returned")

    print("3) Ingest style posts")
    posts = _load_posts(limit=7)
    _assert(posts, "No ingestable posts found in roman_linkedin_posts_json.json")
    ingested_ids: list[str] = []
    for idx, payload in enumerate(posts, start=1):
        resp = requests.post(
            f"{base_url}/style/ingest",
            headers=headers,
            json=payload,
            timeout=60,
        )
        _assert(resp.status_code == 200, f"ingest[{idx}] failed status={resp.status_code} body={resp.text}")
        body = resp.json()
        ingested_ids.append(body["stylePostId"])
    print(f"   OK: ingested {len(ingested_ids)} posts")

    print("4) Generate draft (k=5 input, style budget applies)")
    gen_payload = {
        "chatId": "e2e-chat-1",
        "message": "כתוב פוסט דעה בלינקדאין על שימוש ב-AI לשיפור תהליכי מכירה.",
        "history": [],
        "language": None,
        "postType": "opinion",
        "k": 5,
        "mode": "auto",
    }
    gen_resp = requests.post(
        f"{base_url}/chat/generate",
        headers=headers,
        json=gen_payload,
        timeout=120,
    )
    _assert(gen_resp.status_code == 200, f"generate failed status={gen_resp.status_code} body={gen_resp.text}")
    gen_body = gen_resp.json()
    _assert(gen_body.get("posts"), "generate response missing post")
    _assert(gen_body.get("mode") == "draft", f"expected draft mode, got {gen_body.get('mode')}")
    trace = gen_body.get("traceSteps") or []
    trace_joined = "\n".join(trace)
    _assert("selected_template_id=" in trace_joined, "template selection missing in trace")
    _assert("tool style_rag used" in trace_joined, "style_rag trace missing on draft flow")
    draft_text = gen_body["posts"][0]["content"]
    _assert("**" not in draft_text and "__" not in draft_text, "draft contains markdown markers")
    _assert("#" in draft_text.splitlines()[-1], "draft should end with hashtag line")
    print("   OK: draft mode + template trace + validator shape checks")

    print("5) URL + draft flow should use scraper and style_rag")
    url_payload = {
        "chatId": "e2e-chat-cache",
        "message": "כתוב פוסט קצר על פי הכתבה הזו: https://example.com",
        "history": [],
        "language": None,
        "postType": "educational",
        "url": "https://example.com/",
        "k": 5,
        "mode": "draft",
    }
    first = requests.post(f"{base_url}/chat/generate", headers=headers, json=url_payload, timeout=120)
    _assert(first.status_code == 200, f"cache gen first failed: {first.status_code}")
    second = requests.post(f"{base_url}/chat/generate", headers=headers, json=url_payload, timeout=120)
    _assert(second.status_code == 200, f"cache gen second failed: {second.status_code}")
    url_trace = "\n".join(second.json().get("traceSteps") or [])
    _assert("tool web_scraper used" in url_trace, "web_scraper trace missing in URL draft")
    _assert("tool style_rag used" in url_trace, "style_rag trace missing in URL draft")
    print("   OK: repeated URL generation completed with both tools")

    print("6) Chat mode should stay lightweight")
    chat_payload = {
        "chatId": "e2e-chat-light",
        "message": "What do you think about AI in sales enablement?",
        "history": [],
        "language": None,
        "mode": "chat",
    }
    chat_resp = requests.post(f"{base_url}/chat/generate", headers=headers, json=chat_payload, timeout=90)
    _assert(chat_resp.status_code == 200, f"chat mode request failed: {chat_resp.status_code}")
    chat_body = chat_resp.json()
    _assert(chat_body.get("mode") == "chat", "chat request did not remain chat mode")
    _assert(not chat_body.get("posts"), "chat mode should not return draft post cards")

    print("7) Follow-up edit should use prior draft context")
    edit_payload = {
        "chatId": "e2e-chat-1",
        "message": "Shorten the previous draft and keep the same message.",
        "history": [],
        "language": None,
        "mode": "edit",
    }
    edit_resp = requests.post(f"{base_url}/chat/generate", headers=headers, json=edit_payload, timeout=120)
    _assert(edit_resp.status_code == 200, f"edit request failed: {edit_resp.status_code}")
    edit_body = edit_resp.json()
    _assert(edit_body.get("mode") == "edit", "expected edit mode")
    _assert(edit_body.get("posts"), "edit mode should return post")
    _assert("#" in edit_body["posts"][0]["content"], "edited draft should still include hashtags")

    print("8) DB assertions (cache + usage + prompt policy)")
    cache_count = int(
        _run_sql("SELECT COUNT(*) FROM scraped_url_cache WHERE url LIKE 'https://example.com%';")
    )
    _assert(cache_count >= 1, "scraped_url_cache missing expected row")

    usage_row = _run_sql(
        """
        SELECT tokens_in || ',' || tokens_out || ',' || cost_usd || ',' || json_array_length(retrieved_post_ids) || ',' || coalesce(prompt_json->>'user_prompt', '')
        FROM generation_runs
        ORDER BY created_at DESC
        LIMIT 1
        """
    )
    _assert(bool(usage_row), "No generation_runs row found")
    tokens_in_str, tokens_out_str, cost_usd_str, retrieved_count_str, user_prompt = usage_row.split(",", 4)
    tokens_in = int(tokens_in_str)
    tokens_out = int(tokens_out_str)
    cost_usd = float(cost_usd_str)
    retrieved_count = int(retrieved_count_str)
    _assert(tokens_in >= 0 and tokens_out >= 0, "Token fields are invalid")
    _assert(retrieved_count <= 3, f"retrieved_post_ids length {retrieved_count} exceeds style budget k=3")
    _assert("Condensed style constraints:" in user_prompt, "draft prompt missing static style constraints")
    _assert(len(user_prompt) < 16000, f"Prompt budget exceeded: user prompt len={len(user_prompt)}")
    print(
        f"   OK: usage tokens_in={tokens_in} tokens_out={tokens_out} cost_usd={cost_usd} retrieved={retrieved_count}"
    )

    print("9) Rate limit check (per-token burst on protected endpoint)")
    rate_limited = False
    for _ in range(30):
        burst = requests.post(
            f"{base_url}/style/ingest",
            headers=headers,
            json={
                "content": "Rate limit validation payload with enough length for ingestion.",
                "language": "he",
                "postType": "general",
                "sourceType": "manual",
            },
            timeout=30,
        )
        if burst.status_code == 429:
            rate_limited = True
            break
        time.sleep(0.05)
    _assert(rate_limited, "Did not observe 429 rate limit response in burst test")
    print("   OK: rate limiting observed")

    print("\nAll Docker E2E checks passed.")


if __name__ == "__main__":
    main()
