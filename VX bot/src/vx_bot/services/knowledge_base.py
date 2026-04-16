from __future__ import annotations

from pathlib import Path


class KnowledgeBase:
    def __init__(self, context_path: Path) -> None:
        self.context_path = context_path
        self._ensure_file()

    def _ensure_file(self) -> None:
        self.context_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.context_path.exists():
            self.context_path.write_text("", encoding="utf-8")

    def load_business_context(self) -> str:
        content = self.context_path.read_text(encoding="utf-8").strip()
        if content:
            return content
        return "暂无业务资料，先保守回复，不承诺未确认的信息。"
