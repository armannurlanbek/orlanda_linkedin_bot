from datetime import datetime, timezone
import re

from sqlalchemy.orm import Session

from app.config import settings
from app.models import ChatMessage, ChatSession


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ChatMemoryRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_or_create_session(self, session_id: str) -> ChatSession:
        session = self.db.get(ChatSession, session_id)
        if session:
            return session
        session = ChatSession(id=session_id, title="New chat")
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def load_recent_history(self, session_id: str, limit: int = 12) -> list[dict[str, str]]:
        rows = (
            self.db.query(ChatMessage)
            .filter(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
            .all()
        )
        rows.reverse()
        return [{"role": row.role, "content": row.content} for row in rows]

    def get_memory_summary(self, session_id: str) -> str | None:
        session = self.db.get(ChatSession, session_id)
        if not session:
            return None
        value = (session.memory_summary or "").strip()
        return value or None

    def refresh_memory_summary(self, session_id: str, recent_limit: int = 8) -> str | None:
        rows = (
            self.db.query(ChatMessage)
            .filter(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.asc())
            .all()
        )
        if len(rows) <= recent_limit:
            session = self.db.get(ChatSession, session_id)
            if session and session.memory_summary:
                session.memory_summary = None
                self.db.commit()
            return None

        older = rows[:-recent_limit]
        source = older[-settings.memory_summary_source_messages :]
        summary_lines: list[str] = []
        for row in source:
            role = "User" if row.role == "user" else "Assistant"
            compact = re.sub(r"\s+", " ", row.content).strip()
            if len(compact) > 180:
                compact = f"{compact[:177]}..."
            summary_lines.append(f"- {role}: {compact}")
        summary = "\n".join(summary_lines).strip()
        if len(summary) > settings.memory_summary_max_chars:
            summary = summary[: settings.memory_summary_max_chars].rsplit("\n", 1)[0].strip()

        session = self.db.get(ChatSession, session_id)
        if not session:
            return None
        session.memory_summary = summary or None
        self.db.commit()
        return session.memory_summary

    def save_user_message(self, session_id: str, content: str) -> None:
        self.db.add(ChatMessage(session_id=session_id, role="user", content=content))
        self.db.commit()

    def save_assistant_message(self, session_id: str, content: str) -> None:
        self.db.add(ChatMessage(session_id=session_id, role="assistant", content=content))
        session = self.db.get(ChatSession, session_id)
        if session:
            session.updated_at = utc_now()
        self.db.commit()
