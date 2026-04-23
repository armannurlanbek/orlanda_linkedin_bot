def get_post_playbook(post_type: str | None) -> str:
    normalized = (post_type or "general").strip().lower()

    playbooks: dict[str, str] = {
        "opinion": (
            "- Open with a clear stance.\n"
            "- Explain why this matters now.\n"
            "- Support with one concrete example.\n"
            "- Close with a concise takeaway and CTA question."
        ),
        "educational": (
            "- Start with the key lesson in one line.\n"
            "- Break down 3 practical points.\n"
            "- Keep each point action-oriented.\n"
            "- Close with a summary and CTA."
        ),
        "story": (
            "- Use a short personal hook.\n"
            "- Describe the turning point.\n"
            "- Share the lesson learned.\n"
            "- Close with a reflective CTA."
        ),
        "announcement": (
            "- Lead with what was launched/achieved.\n"
            "- Explain impact in plain terms.\n"
            "- Add one brief behind-the-scenes insight.\n"
            "- Close with next steps and CTA."
        ),
        "general": (
            "- Strong hook in the first line.\n"
            "- 2-4 short paragraphs with clear flow.\n"
            "- Practical takeaway.\n"
            "- End with a CTA question."
        ),
    }

    return playbooks.get(normalized, playbooks["general"])
