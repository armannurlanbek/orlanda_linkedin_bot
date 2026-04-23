from __future__ import annotations

import json
import re
from typing import Iterable

from langchain_openai import ChatOpenAI

from app.style_engine.models import RomanStyleProfile, StylePromptPayload, TemplateDefinition


def _score_rule(rule: str, message: str) -> int:
    score = 0
    lowered_rule = rule.lower()
    lowered_message = message.lower()
    for token in re.findall(r"[a-zA-Z\u0590-\u05FF_]{3,}", lowered_rule):
        if token in lowered_message:
            score += 1
    return score


def _top_relevant(items: Iterable[str], message: str, limit: int) -> list[str]:
    scored = [(item, _score_rule(item, message)) for item in items]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    top = [item for item, _ in scored[:limit]]
    # Keep original order among selected items for readability
    selected_set = set(top)
    ordered = [item for item in items if item in selected_set]
    return ordered[:limit]


def build_template_catalog(profile: RomanStyleProfile) -> str:
    lines: list[str] = []
    for template_id, template in profile.templates.items():
        lines.append(f"- {template_id}: {template.description}")
    return "\n".join(lines)


def select_template_id(
    model: ChatOpenAI,
    profile: RomanStyleProfile,
    user_message: str,
    mode: str,
) -> str:
    if mode == "chat":
        return "principles_or_lessons"

    if not profile.templates:
        return "principles_or_lessons"

    catalog = build_template_catalog(profile)
    prompt = (
        "You select the best LinkedIn template id for Roman.\n"
        f"Available templates:\n{catalog}\n\n"
        f"User request:\n{user_message}\n\n"
        "Return JSON only in format: {\"template_id\":\"...\"}.\n"
        "Pick exactly one existing template id."
    )
    try:
        response = model.invoke(prompt)
        text = response.content if isinstance(response.content, str) else str(response.content)
        parsed = json.loads(text)
        template_id = str(parsed.get("template_id", "")).strip()
        if template_id in profile.templates:
            return template_id
    except Exception:
        pass
    return "principles_or_lessons" if "principles_or_lessons" in profile.templates else next(
        iter(profile.templates.keys())
    )


def build_style_payload(
    profile: RomanStyleProfile,
    selected_template_id: str,
    user_message: str,
    mode: str,
) -> StylePromptPayload:
    template = profile.templates.get(selected_template_id)
    if template is None:
        template = next(iter(profile.templates.values()))
        selected_template_id = template.template_id

    if mode in {"draft", "edit"}:
        condensed_rules = _top_relevant(profile.compact_instruction_rules, user_message, limit=15)
        do_rules = _top_relevant(profile.do_rules, user_message, limit=8)
        dont_rules = _top_relevant(profile.dont_rules, user_message, limit=8)
    else:
        condensed_rules = _top_relevant(profile.compact_instruction_rules, user_message, limit=5)
        do_rules = _top_relevant(profile.do_rules, user_message, limit=3)
        dont_rules = _top_relevant(profile.dont_rules, user_message, limit=3)

    return StylePromptPayload(
        selected_template_id=selected_template_id,
        selected_template=template,
        condensed_rules=condensed_rules,
        do_rules=do_rules,
        dont_rules=dont_rules,
    )
