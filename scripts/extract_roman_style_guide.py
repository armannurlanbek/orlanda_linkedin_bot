import argparse
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent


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


def _load_posts(json_path: Path) -> list[dict[str, Any]]:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Input JSON must be an array of posts.")
    return [item for item in raw if isinstance(item, dict)]


def _collect_texts(posts: list[dict[str, Any]], min_chars: int) -> list[str]:
    texts: list[str] = []
    for post in posts:
        text = post.get("text")
        if not isinstance(text, str):
            continue
        cleaned = text.strip()
        if len(cleaned) < min_chars:
            continue
        texts.append(cleaned)
    return texts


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


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description=(
            "Analyze Roman's post corpus with an LLM and produce a style profile + "
            "instruction guide for post generation."
        )
    )
    parser.add_argument(
        "--input-json",
        default="roman_linkedin_posts_json.json",
        help="Path to posts JSON file.",
    )
    parser.add_argument(
        "--output-json",
        default="analysis/roman_style_profile.json",
        help="Path for structured style profile JSON output.",
    )
    parser.add_argument(
        "--output-md",
        default="analysis/roman_style_instructions.md",
        help="Path for markdown writing-instructions output.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "gpt-5.1"),
        help="OpenAI model name, e.g. gpt-5.1.",
    )
    parser.add_argument(
        "--max-posts",
        type=int,
        default=100,
        help="Maximum number of posts to include in analysis context.",
    )
    parser.add_argument(
        "--max-chars-total",
        type=int,
        default=110_000,
        help="Max total chars from posts sent to model.",
    )
    parser.add_argument(
        "--min-post-chars",
        type=int,
        default=80,
        help="Ignore very short posts below this length.",
    )
    args = parser.parse_args()

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Add it to your environment or .env file."
        )

    input_path = Path(args.input_json).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input JSON file not found: {input_path}")

    posts = _load_posts(input_path)
    texts = _collect_texts(posts, min_chars=max(1, args.min_post_chars))
    if not texts:
        raise ValueError("No usable post texts were found.")

    corpus = _build_corpus(
        texts=texts,
        max_posts=max(1, args.max_posts),
        max_chars_total=max(10_000, args.max_chars_total),
    )

    system_prompt = (
        "You are an expert social media ghostwriter and linguistic analyst. "
        "Analyze the corpus and infer the author's writing style. "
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
        "Be specific, actionable, and avoid generic advice."
    )

    user_prompt = (
        "Analyze the following author corpus and infer style patterns.\n\n"
        "Output MUST follow the exact 2-part format requested.\n\n"
        f"{corpus}"
    )

    agent = create_agent(
        model=f"openai:{args.model}",
        tools=[],
        system_prompt=system_prompt,
    )
    response = agent.invoke(
        {"messages": [{"role": "user", "content": user_prompt}]}
    )
    raw_output = _extract_text(response)
    profile_text, instructions_md = _split_response(raw_output)

    profile_obj = json.loads(profile_text)

    output_json_path = Path(args.output_json).resolve()
    output_md_path = Path(args.output_md).resolve()
    output_json_path.parent.mkdir(parents=True, exist_ok=True)
    output_md_path.parent.mkdir(parents=True, exist_ok=True)

    output_json_path.write_text(
        json.dumps(profile_obj, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    output_md_path.write_text(instructions_md + "\n", encoding="utf-8")

    print(f"Analyzed posts: {len(texts)}")
    print(f"Style profile JSON: {output_json_path}")
    print(f"Instruction guide MD: {output_md_path}")


if __name__ == "__main__":
    main()
