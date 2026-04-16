from __future__ import annotations

import importlib.util
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class WechatThirdPartyStatus:
    package_installed: bool
    package_location: str
    wechat_running: bool
    wechat_runtime_enabled: bool
    keys_file: Path
    keys_file_exists: bool
    ready_for_extract: bool
    detail: str


class WechatThirdPartyBridge:
    def __init__(self, keys_file: Path, python_bin: Path) -> None:
        self.keys_file = keys_file
        self.python_bin = python_bin

    def detect_status(self) -> WechatThirdPartyStatus:
        spec = importlib.util.find_spec("wechat_mcp_macos")
        package_installed = spec is not None
        package_location = spec.origin if spec and spec.origin else "[未安装]"
        if not package_installed and self.python_bin.exists():
            probe = subprocess.run(
                [
                    str(self.python_bin),
                    "-c",
                    "import wechat_mcp_macos; print(wechat_mcp_macos.__file__)",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            if probe.returncode == 0:
                package_installed = True
                package_location = probe.stdout.strip() or "[虚拟环境已安装]"

        wechat_running = self._is_wechat_running()
        wechat_runtime_enabled = self._wechat_runtime_enabled()
        keys_file_exists = self.keys_file.exists()

        problems: list[str] = []
        if not package_installed:
            problems.append("未安装 wechat-mcp-macos")
        if wechat_runtime_enabled:
            problems.append("当前 WeChat 仍带 hardened runtime，不能直接提取密钥")
        if not wechat_running:
            problems.append("当前 WeChat 没在运行，无法做内存取钥")

        ready_for_extract = package_installed and not wechat_runtime_enabled and wechat_running
        detail = "；".join(problems) if problems else "已满足第三方取钥前置条件。"

        return WechatThirdPartyStatus(
            package_installed=package_installed,
            package_location=package_location,
            wechat_running=wechat_running,
            wechat_runtime_enabled=wechat_runtime_enabled,
            keys_file=self.keys_file,
            keys_file_exists=keys_file_exists,
            ready_for_extract=ready_for_extract,
            detail=detail,
        )

    def read_recent_sessions(self, limit: int = 10) -> list[dict]:
        if not self.python_bin.exists():
            raise RuntimeError(f"未找到第三方桥接 Python: {self.python_bin}")
        script = f"""
import json
from wechat_mcp_macos.config import load_config
from wechat_mcp_macos.db import WeChatDB
from wechat_mcp_macos.key_extractor import get_cached_keys

cfg = load_config()
keys = get_cached_keys()
if not keys:
    raise SystemExit("NO_KEYS")
db = WeChatDB(cfg["db_dir"], keys)
print(json.dumps(db.get_recent_sessions(limit={limit}), ensure_ascii=False))
"""
        result = subprocess.run(
            [str(self.python_bin), "-c", script],
            check=False,
            capture_output=True,
            text=True,
        )
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        if result.returncode != 0:
            if stdout == "NO_KEYS":
                raise RuntimeError("第三方解密 keys 还不可用。")
            raise RuntimeError(stderr or stdout or "读取最近会话失败。")
        return json.loads(stdout) if stdout else []

    def read_messages(self, username: str, limit: int = 20, since_ts: int = 0) -> list[dict]:
        if not self.python_bin.exists():
            raise RuntimeError(f"未找到第三方桥接 Python: {self.python_bin}")
        script = f"""
import json
from wechat_mcp_macos.config import load_config
from wechat_mcp_macos.db import WeChatDB
from wechat_mcp_macos.key_extractor import get_cached_keys

cfg = load_config()
keys = get_cached_keys()
if not keys:
    raise SystemExit("NO_KEYS")
db = WeChatDB(cfg["db_dir"], keys)
print(json.dumps(db.get_messages(username={username!r}, since_ts={since_ts}, limit={limit}), ensure_ascii=False))
"""
        result = subprocess.run(
            [str(self.python_bin), "-c", script],
            check=False,
            capture_output=True,
            text=True,
        )
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        if result.returncode != 0:
            if stdout == "NO_KEYS":
                raise RuntimeError("第三方解密 keys 还不可用。")
            raise RuntimeError(stderr or stdout or "读取会话消息失败。")
        return json.loads(stdout) if stdout else []

    @staticmethod
    def _is_wechat_running() -> bool:
        result = subprocess.run(
            ["pgrep", "-x", "WeChat"],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    @staticmethod
    def _wechat_runtime_enabled() -> bool:
        result = subprocess.run(
            ["codesign", "-dvv", "/Applications/WeChat.app"],
            check=False,
            capture_output=True,
            text=True,
        )
        stderr = result.stderr or result.stdout
        return "flags=0x10000(runtime)" in stderr or "Runtime Version" in stderr
