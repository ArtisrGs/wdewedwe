from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Customer:
    customer_id: str
    display_name: str
    note: str = ""
    profile_summary: str = ""
    personality_traits: str = ""
    updated_at: str | None = None


@dataclass
class Message:
    customer_id: str
    sender_role: str
    content: str
    created_at: str | None = None


@dataclass
class AnalysisResult:
    summary: str
    personality_traits: str
    customer_tags: str
    priority_level: str
    stage: str
    recommended_style: str
    risk_flags: str
    updated_at: str

    @classmethod
    def empty(cls) -> "AnalysisResult":
        now = datetime.utcnow().isoformat()
        return cls(
            summary="暂无画像",
            personality_traits="暂无标签",
            customer_tags="待观察",
            priority_level="normal",
            stage="unknown",
            recommended_style="先收集更多信息，再给出保守回复。",
            risk_flags="none",
            updated_at=now,
        )


@dataclass
class ReplyDecision:
    action: str
    reason: str
    should_send: bool


@dataclass
class PendingReply:
    id: int | None
    customer_id: str
    reply_text: str
    status: str
    reason: str
    created_at: str | None = None
    sent_at: str | None = None
    unread_count: int = 0
    last_customer_message: str = ""
