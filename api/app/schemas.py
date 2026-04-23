from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class ChatGenerateRequest(BaseModel):
    chatId: str = Field(min_length=1)
    message: str = Field(min_length=1)
    history: list[HistoryMessage] = Field(default_factory=list)
    language: str | None = Field(default=None)
    postType: str | None = None
    mode: Literal["auto", "chat", "draft", "edit"] = "auto"
    url: HttpUrl | None = None
    k: int | None = Field(default=None, ge=1, le=7)


class PostCard(BaseModel):
    id: str
    content: str


class ChatGenerateResponse(BaseModel):
    mode: Literal["chat", "draft", "edit"]
    content: str
    posts: list[PostCard] | None = None
    traceSteps: list[str] | None = None


class StyleIngestRequest(BaseModel):
    content: str = Field(min_length=20)
    language: str | None = None
    postType: str | None = None
    sourceType: str = "manual"
    sourceRef: str | None = None


class StyleIngestResponse(BaseModel):
    stylePostId: str
    embeddingModel: str


class HealthResponse(BaseModel):
    status: str
    db: str
