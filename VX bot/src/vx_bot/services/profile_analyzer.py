from __future__ import annotations

from datetime import datetime

from ..llm import LLMClient
from ..models import AnalysisResult, Message


class ProfileAnalyzer:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    def analyze(self, messages: list[Message]) -> AnalysisResult:
        if not messages:
            return AnalysisResult.empty()

        llm_result = self._analyze_with_llm(messages)
        if llm_result is not None:
            return llm_result
        return self._fallback_analysis(messages)

    def _analyze_with_llm(self, messages: list[Message]) -> AnalysisResult | None:
        transcript = self._build_transcript(messages)
        payload = self.llm.json_completion(
            system_prompt=(
                "你是私域电商客服分析助手。"
                "请根据聊天记录输出 JSON，字段必须包含："
                "summary, personality_traits, customer_tags, priority_level, stage, recommended_style, risk_flags。"
                "性格分析要务实，避免心理学术语堆砌，更关注沟通风格、决策速度、价格敏感度、信任程度。"
                "customer_tags 使用中文短标签。priority_level 只能是 high、normal、low。"
            ),
            user_prompt=(
                "请分析这个客户的当前状态和性格倾向，给出后续沟通建议。\n\n"
                f"{transcript}"
            ),
        )
        if payload is None:
            return None

        return AnalysisResult(
            summary=payload.get("summary", "暂无画像"),
            personality_traits=payload.get("personality_traits", "暂无标签"),
            customer_tags=payload.get("customer_tags", "待观察"),
            priority_level=payload.get("priority_level", "normal"),
            stage=payload.get("stage", "unknown"),
            recommended_style=payload.get("recommended_style", "先保守沟通"),
            risk_flags=payload.get("risk_flags", "none"),
            updated_at=datetime.utcnow().isoformat(),
        )

    def _fallback_analysis(self, messages: list[Message]) -> AnalysisResult:
        customer_text = " ".join(
            message.content for message in messages if message.sender_role == "customer"
        )
        text_len = len(customer_text)
        question_marks = customer_text.count("?") + customer_text.count("？")
        mentions_price = any(word in customer_text for word in ["价格", "优惠", "便宜", "最低", "折扣"])
        urgency = any(word in customer_text for word in ["今天", "马上", "现在", "尽快", "急"])

        stage = "new_lead"
        if mentions_price:
            stage = "considering_purchase"
        if any(word in customer_text for word in ["发货", "售后", "退款", "物流"]):
            stage = "post_sales_or_delivery"

        traits: list[str] = []
        tags: list[str] = []
        if question_marks >= 2:
            traits.append("问题较多，偏理性确认型")
            tags.append("理性确认")
        if mentions_price:
            traits.append("价格敏感")
            tags.append("价格敏感")
        if urgency:
            traits.append("决策节奏快")
            tags.append("急单倾向")
        if text_len < 20:
            traits.append("表达简短，适合短句回复")
            tags.append("短句沟通")
        if not traits:
            traits.append("信息不足，先继续探需求")
            tags.append("待观察")

        recommended_style = "简短直接，先回答核心问题，再顺势推进成交。"
        if mentions_price:
            recommended_style = "先解释价值，再给优惠边界，避免直接裸降价。"
        if urgency:
            recommended_style = "先回应时效和可执行动作，降低客户等待焦虑。"

        risk_flags = "none"
        if any(word in customer_text for word in ["退款", "投诉", "骗人", "假"]):
            risk_flags = "manual_review"
            tags.append("售后风险")

        priority_level = "normal"
        if risk_flags != "none" or urgency:
            priority_level = "high"
        elif "待观察" in tags:
            priority_level = "low"

        return AnalysisResult(
            summary=f"最近共分析 {len(messages)} 条消息，当前阶段判断为 {stage}。",
            personality_traits="；".join(traits),
            customer_tags="、".join(dict.fromkeys(tags)),
            priority_level=priority_level,
            stage=stage,
            recommended_style=recommended_style,
            risk_flags=risk_flags,
            updated_at=datetime.utcnow().isoformat(),
        )

    @staticmethod
    def _build_transcript(messages: list[Message]) -> str:
        return "\n".join(
            f"[{message.created_at or 'unknown'}] {message.sender_role}: {message.content}"
            for message in messages
        )
