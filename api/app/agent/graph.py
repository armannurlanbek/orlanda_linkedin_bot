from __future__ import annotations

import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from openai import OpenAI
from sqlalchemy.orm import Session

from app.agent.prompts import build_system_prompt, build_user_prompt
from app.agent.state import AgentTurnState
from app.agent.tools import build_agent_tools
from app.config import settings
from app.llm import clamp_k
from app.style_engine.loader import load_roman_style_profile
from app.style_engine.prompt_builder import build_style_payload, select_template_id
from app.style_engine.validators import validate_draft_text


URL_REGEX = re.compile(r"https?://[^\s]+", re.IGNORECASE)


@dataclass
class AgentTurnResult:
    mode: str
    content: str
    trace_steps: list[str]
    retrieved_post_ids: list[str]
    tokens_in: int
    tokens_out: int
    llm_calls: int
    tool_calls: int
    prompt_version: str
    prompt_payload: dict[str, Any]


STYLE_PROFILE = load_roman_style_profile(
    instruction_path=settings.style_instruction_path,
    profile_json_path=settings.style_profile_path,
)


def infer_mode(user_message: str) -> str:
    text = user_message.lower()
    if any(key in text for key in ["shorten", "rewrite", "edit", "improve", "change opening", "make it"]):
        return "edit"
    if any(key in text for key in ["write a post", "linkedin post", "draft post", "write post", "פוסט"]):
        return "draft"
    return "chat"


def should_skip_style_on_edit(user_message: str) -> bool:
    text = user_message.lower()
    return any(
        key in text
        for key in [
            "no style",
            "without style",
            "just edit",
            "only grammar",
            "ללא סגנון",
        ]
    )


def choose_style_corpus(user_message: str) -> str:
    text = user_message.lower()
    asks_reference = any(token in text for token in ["reference", "compare", "inspiration", "style of", "סגנון"])
    if not asks_reference:
        return "roman"
    if "metal" in text or "yapi" in text:
        return "metal_yapi"
    if "bm windows" in text or "bm" in text:
        return "bm_windows"
    return "roman"


def infer_language(user_message: str, requested_language: str | None) -> str:
    if requested_language and requested_language.strip() and requested_language.strip().lower() != "auto":
        language = requested_language.strip().lower()
        if language in {"en", "english"}:
            return "en"
        if language in {"he", "hebrew"}:
            return "he"
        return language
    text = user_message.lower()
    if "in english" in text or "write in english" in text:
        return "en"
    if "בעברית" in user_message or "hebrew" in text:
        return "he"
    return "he"


def extract_url(user_message: str) -> str | None:
    match = URL_REGEX.search(user_message)
    if not match:
        return None
    return match.group(0).rstrip(".,)")


def _extract_ai_content(result: dict[str, Any]) -> str:
    messages = result.get("messages", [])
    if not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        text_parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text_parts.append(str(item.get("text", "")))
            elif isinstance(item, dict) and "text" in item:
                text_parts.append(str(item["text"]))
            else:
                text_parts.append(str(item))
        return "\n".join(part for part in text_parts if part).strip()
    return str(content).strip()


def _aggregate_token_usage(result: dict[str, Any]) -> tuple[int, int, int]:
    prompt_tokens = 0
    completion_tokens = 0
    llm_calls = 0
    for message in result.get("messages", []):
        message_type = getattr(message, "type", "")
        if message_type != "ai":
            continue
        response_metadata = getattr(message, "response_metadata", {}) or {}
        token_usage = response_metadata.get("token_usage") or response_metadata.get("usage") or {}
        if token_usage:
            llm_calls += 1
            prompt_tokens += int(token_usage.get("prompt_tokens", 0) or 0)
            completion_tokens += int(token_usage.get("completion_tokens", 0) or 0)
    return prompt_tokens, completion_tokens, llm_calls


def _aggregate_single_message_usage(message: Any) -> tuple[int, int, int]:
    response_metadata = getattr(message, "response_metadata", {}) or {}
    token_usage = response_metadata.get("token_usage") or response_metadata.get("usage") or {}
    if not token_usage:
        return 0, 0, 0
    return (
        int(token_usage.get("prompt_tokens", 0) or 0),
        int(token_usage.get("completion_tokens", 0) or 0),
        1,
    )


def _strip_markdown_for_draft(text: str) -> str:
    stripped = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    stripped = re.sub(r"__(.*?)__", r"\1", stripped)
    stripped = re.sub(r"^#{1,6}\s+", "", stripped, flags=re.MULTILINE)
    return stripped


def _rewrite_with_validation(
    model: ChatOpenAI,
    state: AgentTurnState,
    draft_text: str,
) -> tuple[str, int, int, int]:
    payload = state.style_payload
    if payload is None:
        return draft_text, 0, 0, 0

    attempts = 0
    total_in = 0
    total_out = 0
    total_calls = 0
    best_text = _strip_markdown_for_draft(draft_text)
    validation = validate_draft_text(best_text, payload.selected_template)
    if validation.valid:
        return best_text, 0, 0, 0

    while attempts < 2:
        attempts += 1
        rewrite_prompt = (
            "Rewrite the LinkedIn draft to pass strict validation.\n"
            f"Template id: {payload.selected_template_id}\n"
            f"Validation errors:\n- " + "\n- ".join(validation.errors) + "\n\n"
            "Rules:\n"
            "- Keep the same core idea.\n"
            "- First line must stand alone.\n"
            "- Draft must end with hashtags.\n"
            "- No markdown markers (** __ headings).\n"
            "- Keep output in plain publish-ready text.\n\n"
            f"Draft:\n{best_text}"
        )
        message = model.invoke(rewrite_prompt)
        rewritten = message.content if isinstance(message.content, str) else str(message.content)
        best_text = _strip_markdown_for_draft(rewritten).strip()
        in_tokens, out_tokens, calls = _aggregate_single_message_usage(message)
        total_in += in_tokens
        total_out += out_tokens
        total_calls += calls
        validation = validate_draft_text(best_text, payload.selected_template)
        state.trace_steps.append(f"validator rewrite attempt {attempts}: valid={validation.valid}")
        if validation.valid:
            return best_text, total_in, total_out, total_calls

    state.trace_steps.append(
        "validator warning: returning best attempt after max rewrite attempts (2)"
    )
    return best_text, total_in, total_out, total_calls


def run_agent_turn(
    db: Session,
    session_id: str,
    user_message: str,
    history: list[dict[str, str]],
    memory_summary: str | None,
    requested_language: str | None,
    requested_post_type: str | None,
    requested_k: int | None,
    requested_mode: str = "auto",
) -> AgentTurnResult:
    mode = infer_mode(user_message) if requested_mode == "auto" else requested_mode
    language = infer_language(user_message, requested_language)
    detected_url = extract_url(user_message)
    retrieval_k = clamp_k(requested_k)
    style_k = max(1, min(settings.style_rag_default_k, retrieval_k))
    if mode in {"draft", "edit"}:
        retrieval_k = style_k

    state = AgentTurnState(
        session_id=session_id,
        user_message=user_message,
        history=history,
        memory_summary=memory_summary,
        language=language,
        mode=mode,
        post_type=requested_post_type,
        url=detected_url,
        retrieval_k=retrieval_k,
    )
    state.trace_steps.append(f"inferred mode={mode}, language={language}, retrieval_k={retrieval_k}")
    if detected_url:
        state.trace_steps.append(f"detected URL in message: {detected_url}")

    openai_client = OpenAI(api_key=settings.openai_api_key)
    model = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key, temperature=0.6)

    selected_template_id = select_template_id(
        model=model,
        profile=STYLE_PROFILE,
        user_message=user_message,
        mode=mode,
    )
    state.selected_template_id = selected_template_id
    state.trace_steps.append(f"selected_template_id={selected_template_id}")

    style_payload = build_style_payload(
        profile=STYLE_PROFILE,
        selected_template_id=selected_template_id,
        user_message=user_message,
        mode=mode,
    )
    state.style_payload = style_payload

    tools = build_agent_tools(db=db, openai_client=openai_client, state=state)
    style_rag_tool = tools[0]
    scraper_tool = tools[1]

    corpus = choose_style_corpus(user_message)
    if mode in {"draft", "edit"} and not (mode == "edit" and should_skip_style_on_edit(user_message)):
        style_result = style_rag_tool.invoke(
            {"query": user_message, "k": retrieval_k, "post_type": requested_post_type, "corpus": corpus}
        )
        if isinstance(style_result, str) and style_result.strip():
            if corpus == "roman":
                style_payload.style_examples = [chunk for chunk in style_result.split("\n\n") if chunk.strip()][:3]
            else:
                state.company_reference_excerpt = style_result

    if detected_url:
        scraper_tool.invoke({"url": detected_url})

    system_prompt = build_system_prompt(state)
    user_prompt = build_user_prompt(state)

    started = perf_counter()
    graph = create_react_agent(model=model, tools=tools, prompt=system_prompt)
    result = graph.invoke({"messages": [{"role": "user", "content": user_prompt}]})
    total_ms = int((perf_counter() - started) * 1000)
    state.trace_steps.append(f"agent graph completed in {total_ms}ms")

    output_text = _extract_ai_content(result)
    prompt_tokens, completion_tokens, llm_calls = _aggregate_token_usage(result)
    state.tokens_in = prompt_tokens
    state.tokens_out = completion_tokens
    state.llm_calls = llm_calls
    final_output = output_text

    if mode in {"draft", "edit"}:
        final_output, rewrite_in, rewrite_out, rewrite_calls = _rewrite_with_validation(
            model=model,
            state=state,
            draft_text=output_text,
        )
        state.tokens_in += rewrite_in
        state.tokens_out += rewrite_out
        state.llm_calls += rewrite_calls

    state.output_text = final_output
    state.trace_steps.append(
        f"llm usage: calls={state.llm_calls}, tokens_in={state.tokens_in}, tokens_out={state.tokens_out}"
    )

    return AgentTurnResult(
        mode=mode,
        content=state.output_text,
        trace_steps=state.trace_steps,
        retrieved_post_ids=[item.id for item in state.style_examples],
        tokens_in=state.tokens_in,
        tokens_out=state.tokens_out,
        llm_calls=state.llm_calls,
        tool_calls=state.tool_calls,
        prompt_version=state.prompt_version,
        prompt_payload={"system_prompt": system_prompt, "user_prompt": user_prompt},
    )
