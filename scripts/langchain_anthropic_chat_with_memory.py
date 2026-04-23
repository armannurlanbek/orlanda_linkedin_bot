import argparse
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import chromadb
from dotenv import load_dotenv
from langchain.agents import create_agent
from agent_tools import scrape_webpage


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


def _format_memories(memories: list[str]) -> str:
    if not memories:
        return ""
    joined = "\n".join(f"- {memory}" for memory in memories if memory.strip())
    if not joined:
        return ""
    return (
        "Relevant past chat memories (for reference; do not hallucinate details):\n"
        f"{joined}\n\n"
    )


def _save_turn(
    collection: Any,
    session_id: str,
    role: str,
    turn_index: int,
    text: str,
) -> None:
    turn_id = f"{session_id}:{turn_index}:{role}:{uuid4()}"
    collection.add(
        ids=[turn_id],
        documents=[text],
        metadatas=[
            {
                "session_id": session_id,
                "role": role,
                "turn_index": turn_index,
                "saved_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        ],
    )


def _retrieve_memories(
    collection: Any,
    query_text: str,
    top_k: int,
    session_id: str,
    all_sessions: bool,
) -> list[str]:
    where_filter = None if all_sessions else {"session_id": session_id}
    results = collection.query(
        query_texts=[query_text],
        n_results=top_k,
        where=where_filter,
    )
    documents = results.get("documents", [[]])
    if not documents:
        return []
    return [str(doc) for doc in documents[0] if doc]


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Interactive LangChain GPT chat with local vector memory."
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "gpt-5"),
        help="OpenAI model name, e.g. gpt-5.",
    )
    parser.add_argument(
        "--session-id",
        default=datetime.now(timezone.utc).strftime("session-%Y%m%d-%H%M%S"),
        help="Unique session ID used to tag memories in the vector DB.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Number of relevant memories to retrieve per user turn.",
    )
    parser.add_argument(
        "--db-path",
        default="local_vector_db",
        help="Directory for the local persistent Chroma database.",
    )
    parser.add_argument(
        "--collection",
        default="chat_memory",
        help="Chroma collection name for stored chat context.",
    )
    parser.add_argument(
        "--all-sessions",
        action="store_true",
        help="Retrieve memories from all sessions (not only current session).",
    )
    args = parser.parse_args()

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Add it to your environment or .env file."
        )

    db_path = Path(args.db_path).resolve()
    db_path.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(path=str(db_path))
    collection = client.get_or_create_collection(name=args.collection)

    agent = create_agent(
        model=f"openai:{args.model}",
        tools=[scrape_webpage],
        system_prompt=(
            "You are a helpful assistant. Keep answers concise and practical. "
            "When memory context is provided, use it only if relevant and reliable. "
            "If the user shares a URL and asks for website info, use the scrape_webpage tool."
        ),
    )

    print(f"Session: {args.session_id}")
    print(f"Model: openai:{args.model}")
    print(f"Vector DB: {db_path}")
    print("Type /exit to quit.\n")

    messages: list[dict[str, str]] = []
    turn_index = 0

    while True:
        user_text = input("You: ").strip()
        if not user_text:
            continue
        if user_text.lower() in {"/exit", "exit", "quit"}:
            print("Bye.")
            break

        memories = _retrieve_memories(
            collection=collection,
            query_text=user_text,
            top_k=max(1, args.top_k),
            session_id=args.session_id,
            all_sessions=args.all_sessions,
        )
        memory_prefix = _format_memories(memories)
        augmented_user_prompt = f"{memory_prefix}Current user message:\n{user_text}"

        messages.append({"role": "user", "content": augmented_user_prompt})
        response = agent.invoke({"messages": messages})
        assistant_text = _extract_text(response)
        print(f"\nAssistant: {assistant_text}\n")

        messages.append({"role": "assistant", "content": assistant_text})
        _save_turn(collection, args.session_id, "user", turn_index, user_text)
        _save_turn(collection, args.session_id, "assistant", turn_index, assistant_text)
        turn_index += 1


if __name__ == "__main__":
    main()
