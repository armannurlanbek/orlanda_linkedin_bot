from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "postgresql+psycopg://rag_user:rag_password@localhost:5432/rag_db"
    openai_api_key: str = ""
    openai_model: str = "gpt-5"
    embedding_model: str = "text-embedding-3-small"

    api_bearer_tokens: str = "dev-token"
    rate_limit_per_minute: int = 20
    cors_allowed_origins: str = "*"

    default_retrieval_k: int = 5
    max_retrieval_k: int = 7
    retrieval_candidate_pool: int = 25
    post_type_boost: float = 0.05

    scrape_timeout_seconds: int = 20
    max_scrape_chars: int = 12000
    scrape_cache_ttl_hours: int = 24

    embedding_dimensions: int = 1536
    input_token_price_per_1m: float = Field(default=0.0)
    output_token_price_per_1m: float = Field(default=0.0)
    style_instruction_path: str = "analysis/roman_style_instructions.md"
    style_profile_path: str = "analysis/roman_style_profile.json"
    company_guides_path: str = "analysis/company_style_guides"
    enable_company_reference: bool = False
    style_rag_default_k: int = 3
    max_history_messages: int = 8
    max_scraped_context_chars: int = 4000
    memory_summary_max_chars: int = 2500
    memory_summary_source_messages: int = 24

    @property
    def bearer_tokens(self) -> set[str]:
        return {token.strip() for token in self.api_bearer_tokens.split(",") if token.strip()}

    @property
    def cors_origins(self) -> list[str]:
        values = [value.strip() for value in self.cors_allowed_origins.split(",") if value.strip()]
        return values or ["*"]


settings = Settings()
