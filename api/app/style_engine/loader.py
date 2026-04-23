from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.style_engine.models import CompanyReferenceGuide, RomanStyleProfile, TemplateDefinition


def _default_templates() -> dict[str, TemplateDefinition]:
    return {
        "principles_or_lessons": TemplateDefinition(
            template_id="principles_or_lessons",
            description="General principles-based post with audience engagement ending.",
            template="Hook line\n\nMain idea and story\n\nPractical principles\n\nAudience engagement ending\n\n#hashtags",
            required_ending="engagement",
        ),
        "recruitment": TemplateDefinition(
            template_id="recruitment",
            description="Recruitment announcement with fit-focused CTA.",
            template="Hook line\n\nRole context and expectations\n\nWho this is for\n\nRecruitment CTA\n\n#hashtags",
            required_ending="recruitment_cta",
        ),
        "podcast_announcement": TemplateDefinition(
            template_id="podcast_announcement",
            description="Podcast episode announcement with opener and listening CTA.",
            template="Episode opener\n\nKey value from episode\n\nListening CTA\n\n#hashtags",
            required_ending="podcast_cta",
            required_opener="podcast_opener",
        ),
        "criticism_or_warning": TemplateDefinition(
            template_id="criticism_or_warning",
            description="Constructive critique ending with challenge prompt.",
            template="Hook line\n\nWhat is broken\n\nWhat should change\n\nChallenge ending\n\n#hashtags",
            required_ending="challenge",
        ),
    }


def _resolve_path(path_value: str | Path) -> Path:
    raw = Path(path_value)
    if raw.exists():
        return raw
    if raw.is_absolute():
        return raw
    candidates = [
        Path.cwd() / raw,
        Path.cwd().parent / raw,
        Path(__file__).resolve().parents[2] / raw,
        Path(__file__).resolve().parents[3] / raw,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return raw


def _normalize_lines(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines()]
    return [line for line in lines if line]


def _extract_bullet_rules(markdown_text: str) -> list[str]:
    rules: list[str] = []
    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("-"):
            candidate = line.lstrip("-").strip()
            if candidate:
                rules.append(candidate)
    return rules


def _compact_rules(rules: list[str], max_rules: int = 20) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in rules:
        normalized = re.sub(r"\s+", " ", item).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        cleaned.append(normalized)
        if len(cleaned) >= max_rules:
            break
    return cleaned


def _extract_templates(profile_data: dict[str, Any]) -> dict[str, TemplateDefinition]:
    templates_raw = profile_data.get("reusable_templates", {})
    templates: dict[str, TemplateDefinition] = {}
    for template_id, value in templates_raw.items():
        if not isinstance(value, dict):
            continue
        description = str(value.get("description", "")).strip()
        template_text = str(value.get("template", "")).strip()
        if not template_text:
            continue

        required_ending = "engagement"
        required_opener = None
        lowered = template_id.lower()
        if "podcast" in lowered:
            required_ending = "podcast_cta"
            required_opener = "podcast_opener"
        elif "hiring" in lowered or "recruit" in lowered:
            required_ending = "recruitment_cta"
        elif "warning" in lowered or "critique" in lowered:
            required_ending = "challenge"
        elif "project" in lowered:
            required_ending = "engagement"

        templates[template_id] = TemplateDefinition(
            template_id=template_id,
            description=description,
            template=template_text,
            required_ending=required_ending,
            required_opener=required_opener,
        )
    return templates


def load_roman_style_profile(
    instruction_path: str | Path,
    profile_json_path: str | Path,
) -> RomanStyleProfile:
    instruction_resolved = _resolve_path(instruction_path)
    profile_resolved = _resolve_path(profile_json_path)

    if not instruction_resolved.exists() or not profile_resolved.exists():
        return RomanStyleProfile(
            compact_instruction_rules=[
                "Start with a standalone hook line.",
                "Write practical, direct paragraphs.",
                "End with hashtags and an audience prompt.",
            ],
            do_rules=["Be specific.", "Use concrete examples.", "Keep paragraphs short."],
            dont_rules=["Avoid markdown markers.", "Avoid generic cliches."],
            templates=_default_templates(),
            opinion_markers=[],
            domain_keywords=[],
        )

    instruction_text = instruction_resolved.read_text(encoding="utf-8")
    profile_data = json.loads(profile_resolved.read_text(encoding="utf-8"))

    instruction_rules = _extract_bullet_rules(instruction_text)
    compact_instruction_rules = _compact_rules(instruction_rules, max_rules=24)

    do_rules = [str(item).strip() for item in profile_data.get("do_rules", {}).get("content_focus", [])]
    do_rules += [str(item).strip() for item in profile_data.get("do_rules", {}).get("tone_and_voice", [])]
    do_rules += [str(item).strip() for item in profile_data.get("do_rules", {}).get("structure", [])]
    do_rules = _compact_rules(do_rules, max_rules=24)

    dont_rules = [str(item).strip() for item in profile_data.get("dont_rules", {}).get("content", [])]
    dont_rules += [str(item).strip() for item in profile_data.get("dont_rules", {}).get("tone", [])]
    dont_rules += [str(item).strip() for item in profile_data.get("dont_rules", {}).get("formatting", [])]
    dont_rules = _compact_rules(dont_rules, max_rules=24)

    opinion_markers = [
        str(item).strip()
        for item in profile_data.get("lexical_signals", {}).get("opinion_markers", [])
        if str(item).strip()
    ]
    domain_keywords = [
        str(item).strip()
        for item in profile_data.get("lexical_signals", {}).get("domain_keywords", [])
        if str(item).strip()
    ]

    templates = _extract_templates(profile_data) or _default_templates()

    return RomanStyleProfile(
        compact_instruction_rules=compact_instruction_rules,
        do_rules=do_rules,
        dont_rules=dont_rules,
        templates=templates,
        opinion_markers=opinion_markers,
        domain_keywords=domain_keywords,
    )


def load_company_reference_guides(folder_path: str | Path) -> dict[str, CompanyReferenceGuide]:
    folder = _resolve_path(folder_path)
    if not folder.exists():
        return {}

    guides: dict[str, CompanyReferenceGuide] = {}
    for profile_file in folder.glob("*_style_profile.json"):
        corpus_id = profile_file.name.replace("_style_profile.json", "")
        instruction_file = folder / f"{corpus_id}_style_instructions.md"
        if not instruction_file.exists():
            continue

        profile_data = json.loads(profile_file.read_text(encoding="utf-8"))
        instruction_text = instruction_file.read_text(encoding="utf-8")

        tone = profile_data.get("tone_profile", {}).get("overall_tone", [])
        phrasing = profile_data.get("tone_profile", {}).get("typical_phrasing", [])
        profile_excerpt_lines: list[str] = []
        if isinstance(tone, list):
            profile_excerpt_lines.extend([str(x) for x in tone[:5]])
        if isinstance(phrasing, list):
            profile_excerpt_lines.extend([str(x) for x in phrasing[:5]])

        instruction_excerpt = "\n".join(_normalize_lines(instruction_text)[:12])
        profile_excerpt = "\n".join(_normalize_lines("\n".join(profile_excerpt_lines))[:12])

        guides[corpus_id] = CompanyReferenceGuide(
            corpus_id=corpus_id,
            name=corpus_id.replace("_", " ").title(),
            instruction_excerpt=instruction_excerpt,
            profile_excerpt=profile_excerpt,
        )

    if "metal_yapi" not in guides:
        for key, guide in list(guides.items()):
            if "metal_yapi" in key:
                guides["metal_yapi"] = guide
                break
    if "bm_windows" not in guides:
        for key, guide in list(guides.items()):
            if "bm_windows" in key:
                guides["bm_windows"] = guide
                break

    return guides
