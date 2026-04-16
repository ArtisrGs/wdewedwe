from __future__ import annotations

from ..models import AnalysisResult, ReplyDecision


class ReplyPolicy:
    def __init__(self, auto_send_mode: str = "review") -> None:
        self.auto_send_mode = auto_send_mode.strip().lower() or "review"

    def decide(self, analysis: AnalysisResult, reply: str) -> ReplyDecision:
        if not reply.strip():
            return ReplyDecision(
                action="blocked",
                reason="没有生成有效回复。",
                should_send=False,
            )

        if analysis.risk_flags != "none":
            return ReplyDecision(
                action="manual_review",
                reason="客户涉及风险场景，必须人工审核。",
                should_send=False,
            )

        if self.auto_send_mode != "auto":
            return ReplyDecision(
                action="review_only",
                reason="当前为人工审核模式，默认只展示建议回复。",
                should_send=False,
            )

        if analysis.stage in {"post_sales_or_delivery", "unknown"}:
            return ReplyDecision(
                action="manual_review",
                reason="当前客户阶段不适合自动发送，需要人工确认。",
                should_send=False,
            )

        return ReplyDecision(
            action="send",
            reason="低风险场景，允许自动发送。",
            should_send=True,
        )
