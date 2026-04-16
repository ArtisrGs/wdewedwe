from __future__ import annotations

from ..llm import LLMClient
from ..models import AnalysisResult, Message


class ReplyGenerator:
    def __init__(self, llm: LLMClient, bot_name: str) -> None:
        self.llm = llm
        self.bot_name = bot_name

    def generate(
        self,
        messages: list[Message],
        analysis: AnalysisResult,
        business_context: str = "",
        memory_summary: str = "",
        memory_facts: list[str] | None = None,
        related_history_snippets: list[str] | None = None,
    ) -> str:
        latest_customer_message = next(
            (message.content for message in reversed(messages) if message.sender_role == "customer"),
            "",
        )
        if not latest_customer_message:
            return "暂时没有客户新问题。"

        llm_reply = self._generate_with_llm(
            messages,
            analysis,
            business_context,
            memory_summary=memory_summary,
            memory_facts=memory_facts or [],
            related_history_snippets=related_history_snippets or [],
        )
        if llm_reply:
            return llm_reply
        return self._fallback_reply(latest_customer_message, analysis)

    def _generate_with_llm(
        self,
        messages: list[Message],
        analysis: AnalysisResult,
        business_context: str,
        memory_summary: str,
        memory_facts: list[str],
        related_history_snippets: list[str],
    ) -> str | None:
        memory_summary_text = memory_summary.strip() or "暂无长期记忆"
        memory_facts_text = "；".join(item.strip() for item in memory_facts if item.strip()) or "暂无关键事实"
        history_snippets_text = (
            "\n".join(f"- {item.strip()}" for item in related_history_snippets if item.strip()) or "暂无相关历史片段"
        )
        payload = self.llm.json_completion(
            system_prompt=(
                "你是私域电商销售客服助理。"
                "你的目标是基于客户状态给出自然、克制、可执行的回复。"
                "输出 JSON，字段必须包含 reply。"
                "不要编造发货、功效、库存、优惠权限。"
            ),
            user_prompt=(
                f"业务资料：{business_context or '暂无，先保守回复'}\n"
                f"长期记忆摘要：{memory_summary_text}\n"
                f"长期关键事实：{memory_facts_text}\n"
                f"客户历史相关片段：\n{history_snippets_text}\n"
                f"客户画像：{analysis.summary}\n"
                f"性格倾向：{analysis.personality_traits}\n"
                f"沟通建议：{analysis.recommended_style}\n"
                f"最近消息：\n{self._build_transcript(messages)}\n"
                "请生成一条适合直接发送给客户的中文回复。"
            ),
        )
        if payload is None:
            return None
        return str(payload.get("reply", "")).strip() or None

    def _fallback_reply(self, latest_customer_message: str, analysis: AnalysisResult) -> str:
        if "价格" in latest_customer_message or "优惠" in latest_customer_message:
            return "这边可以先帮你把适合的方案和当前活动说明清楚，你更看重价格还是效果，我按你的重点给你推荐。"
        if "发货" in latest_customer_message or "多久" in latest_customer_message:
            return "我先帮你确认时效，通常会尽快安排，你这边更在意今天能不能出，还是几天内收到？"
        if analysis.risk_flags != "none":
            return "这个问题我认真帮你确认一下，避免给你错误信息，稍等我马上回复你。"
        return "明白，我先根据你的情况给你说重点，你现在最关心的是效果、价格，还是发货安排？"

    @staticmethod
    def _build_transcript(messages: list[Message]) -> str:
        return "\n".join(f"{message.sender_role}: {message.content}" for message in messages[-12:])
