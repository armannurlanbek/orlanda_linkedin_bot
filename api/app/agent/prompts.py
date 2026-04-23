from app.agent.state import AgentTurnState
from app.config import settings


def _history_text(state: AgentTurnState) -> str:
    history = state.history[-settings.max_history_messages :]
    return "\n".join(
        f"{item.get('role', 'user')}: {item.get('content', '')}" for item in history
    ) or "No prior history."


def _style_section(state: AgentTurnState) -> str:
    payload = state.style_payload
    if payload is None:
        return "No additional style payload."

    examples_text = "\n\n".join(payload.style_examples[:3]) if payload.style_examples else "No RAG examples."
    rules_text = "\n".join(f"- {rule}" for rule in payload.condensed_rules[:15]) or "- Keep tone practical."
    do_text = "\n".join(f"- {rule}" for rule in payload.do_rules[:8]) or "- Keep concise."
    dont_text = "\n".join(f"- {rule}" for rule in payload.dont_rules[:8]) or "- Avoid fluff."
    company_reference = (
        f"\nCompany reference excerpt (reference-only):\n{state.company_reference_excerpt}"
        if state.company_reference_excerpt
        else ""
    )

    return (
        f"Selected template id: {payload.selected_template_id}\n"
        f"Template description: {payload.selected_template.description}\n"
        f"Template text:\n{payload.selected_template.template}\n\n"
        f"Condensed style constraints:\n{rules_text}\n\n"
        f"Do rules:\n{do_text}\n\n"
        f"Don't rules:\n{dont_text}\n\n"
        f"RAG style examples:\n{examples_text}{company_reference}"
    )


def build_system_prompt(state: AgentTurnState) -> str:
    return (
        "You are Roman's LinkedIn ghostwriter and conversation assistant.\n"
        "You can answer normally, draft posts, or edit prior drafts.\n"
        "Use native tool-calling when needed.\n\n"
        "Mode policy:\n"
        "- If user asks to write a post, produce draft mode output.\n"
        "- If user asks what you think, explain or discuss in chat mode.\n"
        "- If user asks to shorten/change/rewrite previous output, use edit mode behavior.\n\n"
        "Tool policy:\n"
        "- style_rag: use for draft and edit mode.\n"
        "- style_rag corpus defaults to roman.\n"
        "- Use non-roman corpus only for explicit comparison/reference requests.\n"
        "- web_scraper: use when URL/source context is needed.\n"
        "- If web scraping fails, ask user to paste source text and continue gracefully.\n\n"
        "Language policy:\n"
        "- Default output language is Hebrew.\n"
        "- Honor explicit request like 'write in English'.\n"
        "- Source language never overrides requested output language.\n\n"
        "Formatting policy:\n"
        "- In chat mode, markdown emphasis like **bold** is allowed.\n"
        "- In draft/edit mode, output plain LinkedIn-ready text only.\n"
        "- For draft/edit outputs do not use markdown markers like **, __, headings, or markdown bullets.\n\n"
        "Template policy:\n"
        "- Always follow the selected template for draft/edit.\n"
        "- Keep first line as a standalone hook.\n"
        "- End draft/edit with hashtags.\n\n"
        "Never claim memory loss when recent chat context is provided.\n"
        "Keep responses practical and concise."
    )


def build_user_prompt(state: AgentTurnState) -> str:
    history_text = _history_text(state)
    memory_summary = state.memory_summary or "No prior summary."
    style_text = _style_section(state) if state.mode in {"draft", "edit"} else "Light persona only."
    scraped_context = (
        (state.scraped_text or "")[: settings.max_scraped_context_chars] if state.scraped_text else "none"
    )
    return (
        f"Session mode: {state.mode}\n"
        f"Output language: {state.language}\n"
        f"Post type hint: {state.post_type or 'general'}\n"
        f"Detected URL: {state.url or 'none'}\n\n"
        f"Conversation summary (older context):\n{memory_summary}\n\n"
        f"Recent chat context:\n{history_text}\n\n"
        f"Selected template id: {state.selected_template_id or 'n/a'}\n"
        f"Style payload:\n{style_text}\n\n"
        f"Scraped source context:\n{scraped_context}\n\n"
        f"User message:\n{state.user_message}\n\n"
        "Decide whether to call tools. Then produce final answer."
    )
