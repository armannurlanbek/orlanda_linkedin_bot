import argparse
import os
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


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Run a LangChain agent powered by OpenAI GPT."
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        default="Give me a concise answer to this request.",
        help="User prompt to send to the agent.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "gpt-5.1"),
        help=(
            "OpenAI model name, e.g. gpt-5.1. "
            "Can also be set via OPENAI_MODEL."
        ),
    )
    args = parser.parse_args()

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Add it to your environment or .env file."
        )

    agent = create_agent(
        model=f"openai:{args.model}",
        tools=[],
        system_prompt=(
            "You are a helpful assistant. "
            "Keep answers concise and practical."
        ),
    )

    response = agent.invoke(
        {"messages": [{"role": "user", "content": args.prompt}]}
    )
    print(_extract_text(response))



if __name__ == "__main__":
    main()
