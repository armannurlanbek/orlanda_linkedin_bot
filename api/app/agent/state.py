from dataclasses import dataclass, field

from app.retrieval import RetrievedStylePost
from app.style_engine.models import StylePromptPayload


@dataclass
class AgentTurnState:
    session_id: str
    user_message: str
    history: list[dict[str, str]]
    memory_summary: str | None
    language: str
    mode: str
    post_type: str | None
    url: str | None
    retrieval_k: int
    trace_steps: list[str] = field(default_factory=list)
    style_examples: list[RetrievedStylePost] = field(default_factory=list)
    scraped_text: str | None = None
    output_text: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    prompt_version: str = "style-engine-v1"
    selected_template_id: str | None = None
    style_payload: StylePromptPayload | None = None
    company_reference_excerpt: str | None = None
    style_corpus: str = "roman"
