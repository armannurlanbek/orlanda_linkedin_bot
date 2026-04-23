from __future__ import annotations

from langchain_core.tools import tool
from openai import OpenAI
from sqlalchemy.orm import Session

from app.agent.state import AgentTurnState
from app.config import settings
from app.retrieval import retrieve_style_posts
from app.scraper import get_cached_or_scrape
from app.style_engine.loader import load_company_reference_guides


def build_agent_tools(
    db: Session,
    openai_client: OpenAI,
    state: AgentTurnState,
) -> list:
    company_guides = load_company_reference_guides(settings.company_guides_path)

    @tool
    def style_rag(
        query: str,
        k: int | None = None,
        post_type: str | None = None,
        corpus: str = "roman",
    ) -> str:
        """Retrieve style examples. Use corpus=roman by default; company corpora are reference-only."""
        selected_corpus = (corpus or "roman").strip().lower()
        state.style_corpus = selected_corpus
        limit = max(1, min(k or settings.style_rag_default_k, state.retrieval_k))

        if selected_corpus != "roman":
            if not settings.enable_company_reference:
                state.trace_steps.append(
                    f"tool style_rag requested corpus={selected_corpus} but company reference is disabled"
                )
                return "Company reference corpus is disabled."
            guide = company_guides.get(selected_corpus)
            state.tool_calls += 1
            if not guide:
                state.trace_steps.append(f"tool style_rag corpus={selected_corpus} not found")
                return f"No reference guide for corpus '{selected_corpus}'."
            state.company_reference_excerpt = (
                f"{guide.name}\n\nInstructions:\n{guide.instruction_excerpt}\n\nProfile:\n{guide.profile_excerpt}"
            )
            state.trace_steps.append(f"tool style_rag used: corpus={selected_corpus} reference excerpt loaded")
            return state.company_reference_excerpt

        results = retrieve_style_posts(
            db=db,
            openai_client=openai_client,
            query_text=query,
            requested_post_type=post_type or state.post_type,
            k=limit,
        )
        state.style_examples = results
        state.tool_calls += 1
        state.trace_steps.append(f"tool style_rag used: corpus=roman examples={len(results)}")
        if not results:
            return "No style examples found."
        chunks: list[str] = []
        for idx, item in enumerate(results, start=1):
            chunks.append(
                f"[{idx}] language={item.language or 'unknown'} post_type={item.post_type or 'unknown'}\n{item.content}"
            )
        return "\n\n".join(chunks)

    @tool
    def web_scraper(url: str) -> str:
        """Fetch and extract readable text from URL using cache when available."""
        if state.scraped_text and state.url and state.url == url:
            state.trace_steps.append("tool web_scraper skipped (already loaded this URL)")
            return f"URL: {url}\n\nExtracted content:\n{state.scraped_text}"
        try:
            scraped = get_cached_or_scrape(db=db, url=url)
            state.scraped_text = scraped["text"]
            state.tool_calls += 1
            cache_status = "hit" if scraped.get("cache_hit") else "miss"
            state.trace_steps.append(f"tool web_scraper used ({cache_status})")
            title = scraped.get("title")
            title_line = f"Title: {title}\n" if title else ""
            return f"URL: {url}\n{title_line}\nExtracted content:\n{scraped['text']}"
        except Exception as exc:
            state.trace_steps.append("tool web_scraper failed; fallback requested user pasted text")
            return (
                f"Unable to scrape URL ({exc}). "
                "Ask user to paste the relevant source text and continue."
            )

    return [style_rag, web_scraper]
