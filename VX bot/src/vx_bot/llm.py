from __future__ import annotations

import json
import os
from typing import Any

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - optional dependency for quick start
    OpenAI = None


class LLMClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        provider: str | None = None,
        lmstudio_base_url: str | None = None,
        lmstudio_model: str | None = None,
        lmstudio_api_key: str | None = None,
    ) -> None:
        self.provider = (provider or os.getenv("LLM_PROVIDER", "openai")).strip().lower()
        self.openai_api_key = api_key.strip()
        self.openai_model = model.strip()
        self.lmstudio_base_url = (
            lmstudio_base_url or os.getenv("LMSTUDIO_BASE_URL", "http://127.0.0.1:1234/v1")
        ).strip()
        self.lmstudio_model = (
            lmstudio_model or os.getenv("LMSTUDIO_MODEL", "local-model")
        ).strip()
        self.lmstudio_api_key = (
            lmstudio_api_key if lmstudio_api_key is not None else os.getenv("LMSTUDIO_API_KEY", "")
        ).strip()
        if not self.lmstudio_api_key:
            # LM Studio OpenAI-compatible endpoints usually accept any non-empty key.
            self.lmstudio_api_key = "lm-studio"

        self.enabled = OpenAI is not None
        self.model = self._active_model()
        self._client = self._build_client()

    def json_completion(self, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        if not self.enabled or self._client is None:
            return None

        try:
            if self.provider == "lmstudio":
                return self._lmstudio_json_completion(system_prompt, user_prompt)
            return self._openai_json_completion(system_prompt, user_prompt)
        except Exception:
            # Keep behavior conservative: caller can fallback to rules.
            return None

    def _active_model(self) -> str:
        if self.provider == "lmstudio":
            return self.lmstudio_model
        return self.openai_model

    def _build_client(self):
        if OpenAI is None:
            return None
        if self.provider == "lmstudio":
            if not self.lmstudio_base_url or not self.lmstudio_model:
                return None
            return OpenAI(
                api_key=self.lmstudio_api_key,
                base_url=self.lmstudio_base_url,
            )
        if not self.openai_api_key or not self.openai_model:
            return None
        return OpenAI(api_key=self.openai_api_key)

    def _openai_json_completion(self, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        response = self._client.responses.create(
            model=self.openai_model,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            text={"format": {"type": "json_object"}},
        )
        output_text = response.output_text
        return json.loads(output_text) if output_text else None

    def _lmstudio_json_completion(self, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        response = self._client.chat.completions.create(
            model=self.lmstudio_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content if response.choices else ""
        return json.loads(content) if content else None
