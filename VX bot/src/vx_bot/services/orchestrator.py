from __future__ import annotations

from ..config import get_settings
from ..models import AnalysisResult, Customer, Message, PendingReply
from ..storage import Storage
from .profile_analyzer import ProfileAnalyzer
from .reply_generator import ReplyGenerator

HISTORY_SNIPPET_KEYWORDS: tuple[str, ...] = (
    "价格",
    "优惠",
    "发货",
    "多久",
    "效果",
    "售后",
    "退款",
)


class BotOrchestrator:
    def __init__(
        self,
        storage: Storage,
        analyzer: ProfileAnalyzer,
        reply_generator: ReplyGenerator,
    ) -> None:
        self.storage = storage
        self.analyzer = analyzer
        self.reply_generator = reply_generator
        settings = get_settings()
        self.memory_update_every_messages = max(1, settings.memory_update_every_messages)

    def ingest_customer_message(
        self,
        customer_id: str,
        display_name: str,
        content: str,
        business_context: str = "",
    ) -> tuple[AnalysisResult, str]:
        self.storage.upsert_customer(Customer(customer_id=customer_id, display_name=display_name))
        self.storage.add_message(
            Message(customer_id=customer_id, sender_role="customer", content=content)
        )

        messages = self.storage.list_messages(customer_id)
        analysis = self.analyzer.analyze(messages)
        self.storage.save_analysis(customer_id, analysis)
        memory = self._get_or_refresh_memory(customer_id, messages, analysis)
        related_history_snippets = self._select_related_customer_history(messages)

        reply = self.reply_generator.generate(
            messages,
            analysis,
            business_context=business_context,
            memory_summary=str(memory.get("long_summary", "")),
            memory_facts=list(memory.get("key_facts", [])),
            related_history_snippets=related_history_snippets,
        )
        return analysis, reply

    def save_bot_reply(self, customer_id: str, content: str) -> None:
        self.storage.add_message(
            Message(customer_id=customer_id, sender_role="assistant", content=content)
        )

    def get_customer_snapshot(self, customer_id: str) -> tuple[Customer | None, AnalysisResult, list[Message]]:
        customer = self.storage.get_customer(customer_id)
        analysis = self.storage.get_analysis(customer_id)
        messages = self.storage.list_messages(customer_id, limit=50)
        return customer, analysis, messages

    def list_customers(self) -> list[Customer]:
        return self.storage.list_customers()

    def create_pending_reply(
        self,
        customer_id: str,
        reply: str,
        reason: str,
        unread_count: int = 0,
        last_customer_message: str = "",
    ) -> int:
        return self.storage.create_pending_reply(
            customer_id,
            reply,
            reason,
            unread_count=unread_count,
            last_customer_message=last_customer_message,
        )

    def get_pending_reply(self, pending_id: int) -> PendingReply | None:
        return self.storage.get_pending_reply(pending_id)

    def list_pending_replies(self) -> list[PendingReply]:
        return self.storage.list_pending_replies()

    def mark_pending_reply_sent(self, pending_id: int) -> None:
        self.storage.mark_pending_reply_sent(pending_id)

    def cancel_pending_reply(self, pending_id: int) -> None:
        self.storage.cancel_pending_reply(pending_id)

    def update_pending_reply_text(self, pending_id: int, reply_text: str) -> None:
        self.storage.update_pending_reply_text(pending_id, reply_text)

    def _get_or_refresh_memory(
        self,
        customer_id: str,
        messages: list[Message],
        analysis: AnalysisResult,
    ) -> dict:
        existing = self.storage.get_customer_memory(customer_id)
        current_customer_msg_count = self.storage.count_messages(customer_id, sender_role="customer")
        if existing is None:
            existing = {
                "customer_id": customer_id,
                "long_summary": "",
                "key_facts": [],
                "last_customer_msg_count": 0,
                "updated_at": "",
            }
        should_refresh = (
            existing["last_customer_msg_count"] == 0
            or current_customer_msg_count - int(existing["last_customer_msg_count"])
            >= self.memory_update_every_messages
        )
        if not should_refresh:
            return existing

        try:
            next_summary, next_facts = self._build_memory(messages, analysis, existing)
            summary_to_save = next_summary or str(existing.get("long_summary", ""))
            facts_to_save = next_facts or list(existing.get("key_facts", []))
            self.storage.upsert_customer_memory(
                customer_id=customer_id,
                long_summary=summary_to_save,
                key_facts=facts_to_save,
                last_customer_msg_count=current_customer_msg_count,
            )
            return {
                "customer_id": customer_id,
                "long_summary": summary_to_save,
                "key_facts": facts_to_save,
                "last_customer_msg_count": current_customer_msg_count,
            }
        except Exception:
            # Never block the main flow because of memory refresh.
            return existing

    @staticmethod
    def _build_memory(
        messages: list[Message],
        analysis: AnalysisResult,
        existing_memory: dict,
    ) -> tuple[str, list[str]]:
        customer_messages = [
            m.content.strip()
            for m in messages
            if m.sender_role == "customer" and m.content.strip()
        ]
        if not customer_messages:
            return str(existing_memory.get("long_summary", "")), list(existing_memory.get("key_facts", []))

        latest_focus = "；".join(customer_messages[-3:])
        long_summary = (
            f"{analysis.summary} 近期客户提到：{latest_focus}"
        ).strip()
        if len(long_summary) > 220:
            long_summary = long_summary[:220]

        facts: list[str] = []
        text = " ".join(customer_messages)
        if any(word in text for word in ["价格", "优惠", "便宜", "折扣", "最低"]):
            facts.append("价格敏感")
        if any(word in text for word in ["发货", "物流", "多久", "今天", "尽快", "马上"]):
            facts.append("关注时效")
        if any(word in text for word in ["退款", "售后", "投诉"]):
            facts.append("售后风险话题")
        if len("".join(customer_messages[-3:])) < 40:
            facts.append("偏短句沟通")
        if analysis.stage:
            facts.append(f"当前阶段:{analysis.stage}")

        deduped_facts = list(dict.fromkeys(item.strip() for item in facts if item.strip()))
        return long_summary, deduped_facts

    @staticmethod
    def _select_related_customer_history(messages: list[Message], top_k: int = 3) -> list[str]:
        # Stage 3 minimal retrieval:
        # - candidates must be customer historical messages only
        # - exclude the current latest customer message itself
        # - keep small built-in keyword set
        latest_customer_index = -1
        latest_customer_message = ""
        for idx in range(len(messages) - 1, -1, -1):
            message = messages[idx]
            if message.sender_role == "customer" and message.content.strip():
                latest_customer_index = idx
                latest_customer_message = message.content.strip()
                break
        if latest_customer_index < 0:
            return []

        candidates: list[tuple[int, str]] = []
        for idx, message in enumerate(messages):
            if idx >= latest_customer_index:
                continue
            if message.sender_role != "customer":
                continue
            content = message.content.strip()
            if not content:
                continue
            candidates.append((idx, content))
        if not candidates:
            return []

        latest_hits = {word for word in HISTORY_SNIPPET_KEYWORDS if word in latest_customer_message}

        ranked: list[tuple[float, int, str]] = []
        for idx, content in candidates:
            score = 0.0
            candidate_hits = {word for word in HISTORY_SNIPPET_KEYWORDS if word in content}
            overlap = latest_hits & candidate_hits
            if overlap:
                score += float(len(overlap) * 3)
            if latest_customer_message in content or content in latest_customer_message:
                score += 2.0
            # Slight recency bonus within this customer's own history.
            score += (idx + 1) / (latest_customer_index + 1) * 0.8
            ranked.append((score, idx, content))

        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        selected = [item[2] for item in ranked[: max(1, min(5, top_k))] if item[0] > 0]

        if not selected:
            selected = [content for _, content in candidates[-2:]]

        final_snippets: list[str] = []
        total_chars = 0
        for snippet in selected:
            compact = snippet[:80]
            if total_chars + len(compact) > 260:
                break
            final_snippets.append(compact)
            total_chars += len(compact)
        return final_snippets
