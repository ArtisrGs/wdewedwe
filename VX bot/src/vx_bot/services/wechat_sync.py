from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..services.orchestrator import BotOrchestrator
from .knowledge_base import KnowledgeBase


@dataclass
class SyncResult:
    username: str
    display_name: str
    unread: int
    latest_text: str
    pending_id: int


class WechatSyncService:
    def __init__(
        self,
        orchestrator: BotOrchestrator,
        knowledge_base: KnowledgeBase,
        state_path: Path,
    ) -> None:
        self.orchestrator = orchestrator
        self.knowledge_base = knowledge_base
        self.state_path = state_path
        self.state_path.parent.mkdir(parents=True, exist_ok=True)

    def sync_unread_sessions(self, bridge, limit: int = 20) -> list[SyncResult]:
        sessions = bridge.read_recent_sessions(limit=limit)
        state = self._load_state()
        blacklist, whitelist = self.orchestrator.storage.get_name_filters()
        results: list[SyncResult] = []

        for session in sessions:
            if session.get("is_group"):
                continue

            username = str(session.get("username", "")).strip()
            display_name = str(session.get("name") or username).strip()
            unread = int(session.get("unread") or 0)
            timestamp = int(session.get("timestamp") or 0)
            summary = str(session.get("summary") or "").strip()

            if not username or unread <= 0 or self._is_filtered(username, display_name, blacklist, whitelist):
                continue

            previous_ts = int(state.get(username, 0))
            if timestamp <= previous_ts:
                continue

            messages = bridge.read_messages(username=username, limit=max(unread + 4, 8))
            latest_text = self._pick_latest_customer_text(messages) or summary
            if not latest_text:
                continue

            analysis, reply = self.orchestrator.ingest_customer_message(
                customer_id=username,
                display_name=display_name,
                content=latest_text,
                business_context=self.knowledge_base.load_business_context(),
            )
            pending_id = self.orchestrator.create_pending_reply(
                username,
                reply,
                f"微信未读会话自动同步，当前未读 {unread} 条，优先级 {analysis.priority_level}",
                unread_count=unread,
                last_customer_message=latest_text,
            )
            state[username] = timestamp
            results.append(
                SyncResult(
                    username=username,
                    display_name=display_name,
                    unread=unread,
                    latest_text=latest_text,
                    pending_id=pending_id,
                )
            )

        self._save_state(state)
        return results

    def _load_state(self) -> dict[str, int]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_state(self, state: dict[str, int]) -> None:
        self.state_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _pick_latest_customer_text(messages: list[dict]) -> str:
        for item in reversed(messages):
            text = str(item.get("text") or "").strip()
            sender = str(item.get("sender") or "").strip()
            if not text:
                continue
            # In direct chats, sender is usually empty for self messages in this bridge.
            # Prefer explicit non-empty sender; otherwise keep the latest readable text.
            if sender:
                return text
        for item in reversed(messages):
            text = str(item.get("text") or "").strip()
            if text:
                return text
        return ""

    def _is_filtered(
        self,
        username: str,
        display_name: str,
        blacklist: tuple[str, ...],
        whitelist: tuple[str, ...],
    ) -> bool:
        candidates = {username.strip(), display_name.strip()}
        if any(candidate and candidate in blacklist for candidate in candidates):
            return True
        if whitelist:
            return not any(candidate and candidate in whitelist for candidate in candidates)
        return False
