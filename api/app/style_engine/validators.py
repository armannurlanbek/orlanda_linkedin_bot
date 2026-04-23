from __future__ import annotations

import re
from dataclasses import dataclass

from app.style_engine.models import TemplateDefinition


HASHTAG_REGEX = re.compile(r"(#\S+)")


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str]


def _first_line_standalone(text: str) -> bool:
    lines = [line for line in text.splitlines() if line.strip()]
    return len(lines) >= 2 and lines[0].strip() != lines[1].strip()


def _hashtags_at_end(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    if not lines:
        return False
    last_line = lines[-1]
    return bool(HASHTAG_REGEX.search(last_line))


def _contains_markdown_markers(text: str) -> bool:
    if any(marker in text for marker in ["**", "__", "## ", "### "]):
        return True
    return bool(re.search(r"^\s*[-*]\s+", text, flags=re.MULTILINE))


def _has_engagement_ending(text: str) -> bool:
    last_chunk = text.strip().splitlines()[-3:]
    joined = " ".join(last_chunk).lower()
    return "?" in joined or "מה דעתכם" in joined or "what do you think" in joined


def _has_recruitment_cta(text: str) -> bool:
    joined = text.lower()
    tokens = ["אם זה מדבר אליך", "תעשה סימן", "apply", "join", "cv", "resume"]
    return any(token in joined for token in tokens)


def _has_podcast_opener(text: str) -> bool:
    joined = text.lower()
    return "הפרק" in joined or "episode" in joined


def _has_challenge_ending(text: str) -> bool:
    joined = text.lower()
    return "השאלה היא" in joined or "the question is" in joined or "challenge" in joined


def _has_podcast_cta(text: str) -> bool:
    joined = text.lower()
    return any(token in joined for token in ["listen", "spotify", "youtube", "תאזינו", "פרק"])


def validate_draft_text(text: str, template: TemplateDefinition) -> ValidationResult:
    errors: list[str] = []
    if not _first_line_standalone(text):
        errors.append("first line should stand alone")
    if not _hashtags_at_end(text):
        errors.append("hashtags must appear at the end")
    if _contains_markdown_markers(text):
        errors.append("markdown formatting markers are not allowed in draft/edit output")

    required_ending = template.required_ending
    if required_ending == "engagement" and not _has_engagement_ending(text):
        errors.append("template requires engagement-style ending")
    elif required_ending == "recruitment_cta" and not _has_recruitment_cta(text):
        errors.append("template requires recruitment CTA")
    elif required_ending == "challenge" and not _has_challenge_ending(text):
        errors.append("template requires challenge-style ending")
    elif required_ending == "podcast_cta" and not _has_podcast_cta(text):
        errors.append("template requires podcast CTA")

    if template.required_opener == "podcast_opener" and not _has_podcast_opener(text):
        errors.append("template requires podcast opener pattern")

    return ValidationResult(valid=not errors, errors=errors)
