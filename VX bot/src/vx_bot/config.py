from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional dependency for quick start
    def load_dotenv() -> bool:
        return False


load_dotenv()


def _parse_csv_env(name: str, default: str = "") -> tuple[str, ...]:
    raw = os.getenv(name, default)
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    llm_provider: str = os.getenv("LLM_PROVIDER", "openai").strip().lower()
    database_path: Path = Path(os.getenv("DATABASE_PATH", "data/vx_bot.db"))
    business_context_path: Path = Path(
        os.getenv("BUSINESS_CONTEXT_PATH", "data/business_context.txt")
    )
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    lmstudio_base_url: str = os.getenv(
        "LMSTUDIO_BASE_URL",
        "http://127.0.0.1:1234/v1",
    ).strip()
    lmstudio_model: str = os.getenv("LMSTUDIO_MODEL", "local-model").strip()
    lmstudio_api_key: str = os.getenv("LMSTUDIO_API_KEY", "").strip()
    bot_name: str = os.getenv("BOT_NAME", "VX Bot")
    auto_send_mode: str = os.getenv("AUTO_SEND_MODE", "review")
    wechat_data_root: Path = Path(
        os.path.expanduser(
            os.getenv(
                "WECHAT_DATA_ROOT",
                "~/Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files",
            )
        )
    )
    wechat_user_dir: Path | None = (
        Path(os.path.expanduser(os.getenv("WECHAT_USER_DIR", "")))
        if os.getenv("WECHAT_USER_DIR", "").strip()
        else None
    )
    wechat_decrypted_db: Path | None = (
        Path(os.path.expanduser(os.getenv("WECHAT_DECRYPTED_DB", "")))
        if os.getenv("WECHAT_DECRYPTED_DB", "").strip()
        else None
    )
    wechat_thirdparty_keys_file: Path = Path(
        os.path.expanduser(
            os.getenv("WECHAT_THIRDPARTY_KEYS_FILE", "~/.wechat-mcp/all_keys.json")
        )
    )
    wechat_thirdparty_python: Path = Path(
        os.path.expanduser(
            os.getenv(
                "WECHAT_THIRDPARTY_PYTHON",
                str(Path.cwd() / ".venv/bin/python"),
            )
        )
    )
    wechat_sync_state_path: Path = Path(
        os.getenv("WECHAT_SYNC_STATE_PATH", "data/wechat_sync_state.json")
    )
    wechat_sync_interval_seconds: int = int(
        os.getenv("WECHAT_SYNC_INTERVAL_SECONDS", "5")
    )
    memory_update_every_messages: int = int(
        os.getenv("MEMORY_UPDATE_EVERY_MESSAGES", "6")
    )
    ignored_wechat_names: tuple[str, ...] = _parse_csv_env(
        "IGNORED_WECHAT_NAMES",
        "腾讯新闻,newsapp",
    )
    allowed_wechat_names: tuple[str, ...] = _parse_csv_env(
        "ALLOWED_WECHAT_NAMES",
        "",
    )


def get_settings() -> Settings:
    return Settings()
