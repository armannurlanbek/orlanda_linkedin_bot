import argparse
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()
    return slug or "unknown_company"


def _extract_text(response: dict[str, Any]) -> str:
    messages = response.get("messages", [])
    if not messages:
        return str(response)

    final_message = messages[-1]
    content = getattr(final_message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                chunks.append(str(item["text"]))
            else:
                chunks.append(str(item))
        return "\n".join(chunks).strip()
    return str(content)


def _split_response(raw_text: str) -> tuple[str, str]:
    marker = "===INSTRUCTIONS==="
    if marker not in raw_text:
        raise ValueError(
            "Model output is missing expected marker '===INSTRUCTIONS==='."
        )
    left, right = raw_text.split(marker, 1)
    profile_json = left.replace("===STYLE_PROFILE_JSON===", "").strip()
    instructions_md = right.strip()
    return profile_json, instructions_md


def _build_corpus(texts: list[str], max_posts: int, max_chars_total: int) -> str:
    selected = texts[:max_posts]
    chunks: list[str] = []
    total = 0
    for idx, text in enumerate(selected, start=1):
        entry = f"--- POST {idx} ---\n{text}\n"
        if total + len(entry) > max_chars_total:
            break
        chunks.append(entry)
        total += len(entry)
    if not chunks:
        raise ValueError("No posts selected for analysis after applying limits.")
    return "\n".join(chunks)


def _run_style_analysis(
    *,
    model_name: str,
    corpus: str,
    style_subject: str,
) -> tuple[dict[str, Any], str]:
    system_prompt = (
        "You are an expert social media ghostwriter and linguistic analyst. "
        "Analyze the corpus and infer the writing style. "
        "Return output in two parts ONLY:\n"
        "1) Start with the exact line: ===STYLE_PROFILE_JSON===\n"
        "Then provide a valid JSON object with keys:\n"
        "- language_profile\n"
        "- tone_profile\n"
        "- structure_patterns\n"
        "- rhetorical_devices\n"
        "- lexical_signals\n"
        "- formatting_habits\n"
        "- cta_patterns\n"
        "- do_rules\n"
        "- dont_rules\n"
        "- reusable_templates\n"
        "2) Then the exact line: ===INSTRUCTIONS===\n"
        "Then provide concise markdown instructions that can be pasted into a "
        "system prompt to write in this style.\n"
        "Be specific and avoid generic advice."
    )

    user_prompt = (
        f"Style subject: {style_subject}\n"
        "Analyze the following corpus and infer style patterns.\n"
        "Output MUST follow the exact 2-part format requested.\n\n"
        f"{corpus}"
    )

    agent = create_agent(
        model=f"openai:{model_name}",
        tools=[],
        system_prompt=system_prompt,
    )
    response = agent.invoke(
        {"messages": [{"role": "user", "content": user_prompt}]}
    )
    raw_output = _extract_text(response)
    profile_text, instructions_md = _split_response(raw_output)
    return json.loads(profile_text), instructions_md


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description=(
            "Analyze company post styles from a LinkedIn dataset and produce style "
            "profiles and instruction guides for each company."
        )
    )
    parser.add_argument(
        "--input-json",
        default="dataset_linkedin-profile-posts_2026-04-23_09-35-42-064.json",
        help="Path to source LinkedIn posts JSON.",
    )
    parser.add_argument(
        "--output-dir",
        default="analysis/company_style_guides",
        help="Directory to write per-company outputs.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "gpt-5.1"),
        help="OpenAI model name, e.g. gpt-5.1.",
    )
    parser.add_argument(
        "--content-key",
        default="content",
        help="Field name for post text in each JSON item.",
    )
    parser.add_argument(
        "--author-name-key",
        default="author.name",
        help="Dotted path for author/company name field.",
    )
    parser.add_argument(
        "--max-posts-per-company",
        type=int,
        default=120,
        help="Maximum posts per company to include.",
    )
    parser.add_argument(
        "--max-chars-total",
        type=int,
        default=120_000,
        help="Max total chars sent to model per company.",
    )
    parser.add_argument(
        "--min-post-chars",
        type=int,
        default=80,
        help="Ignore very short posts below this length.",
    )
    parser.add_argument(
        "--min-posts-per-company",
        type=int,
        default=10,
        help="Only analyze companies with at least this many usable posts.",
    )
    args = parser.parse_args()

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Add it to your environment or .env file."
        )

    input_path = Path(args.input_json).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input JSON file not found: {input_path}")

    data = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Input JSON must be an array.")

    key_parts = args.author_name_key.split(".")

    grouped_texts: dict[str, list[str]] = defaultdict(list)
    for item in data:
        if not isinstance(item, dict):
            continue
        cursor: Any = item
        for part in key_parts:
            if not isinstance(cursor, dict):
                cursor = None
                break
            cursor = cursor.get(part)
        author_name = cursor if isinstance(cursor, str) else "UNKNOWN"
        text = item.get(args.content_key)
        if not isinstance(text, str):
            continue
        cleaned = text.strip()
        if len(cleaned) < max(1, args.min_post_chars):
            continue
        grouped_texts[author_name].append(cleaned)

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {
        "input_json": str(input_path),
        "model": args.model,
        "companies": [],
    }

    for company_name, texts in sorted(
        grouped_texts.items(), key=lambda kv: len(kv[1]), reverse=True
    ):
        if len(texts) < max(1, args.min_posts_per_company):
            continue
        corpus = _build_corpus(
            texts=texts,
            max_posts=max(1, args.max_posts_per_company),
            max_chars_total=max(10_000, args.max_chars_total),
        )
        profile_obj, instructions_md = _run_style_analysis(
            model_name=args.model,
            corpus=corpus,
            style_subject=company_name,
        )

        slug = _slugify(company_name)
        json_path = output_dir / f"{slug}_style_profile.json"
        md_path = output_dir / f"{slug}_style_instructions.md"

        json_path.write_text(
            json.dumps(profile_obj, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        md_path.write_text(instructions_md + "\n", encoding="utf-8")

        summary["companies"].append(
            {
                "company_name": company_name,
                "usable_posts": len(texts),
                "style_profile_path": str(json_path),
                "style_instructions_path": str(md_path),
            }
        )
        print(f"Analyzed {company_name}: {len(texts)} posts")

    if not summary["companies"]:
        raise ValueError("No companies met the minimum post threshold.")

    summary_path = output_dir / "company_style_analysis_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Summary: {summary_path}")


if __name__ == "__main__":
    main()
