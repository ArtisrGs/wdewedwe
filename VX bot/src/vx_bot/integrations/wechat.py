from __future__ import annotations

import subprocess
import uuid


class WechatDesktopAdapter:
    """
    Mac 微信桌面半自动适配器原型。

    当前版本假设用户已经手动选中目标聊天窗口，
    然后由脚本读取当前聊天文本并把回复粘贴发送。
    """

    app_name = "WeChat"
    osascript_timeout_seconds = 5

    def is_running(self) -> bool:
        result = subprocess.run(
            ["pgrep", "-x", self.app_name],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def activate(self) -> None:
        script = f'''
        tell application "{self.app_name}" to activate
        tell application "System Events"
            tell process "{self.app_name}"
                set frontmost to true
            end tell
        end tell
        '''
        self._run_osascript(script)

    def get_front_window_title(self) -> str:
        script = f'''
        tell application "System Events"
            tell process "{self.app_name}"
                if (count of windows) is 0 then
                    return ""
                end if
                return name of front window
            end tell
        end tell
        '''
        output = self._run_osascript(script)
        return output.strip()

    def capture_current_chat_text(self) -> str:
        self.activate()
        sentinel = f"__VX_BOT_SENTINEL__{uuid.uuid4()}__"
        self._write_clipboard(sentinel)
        script = """
        tell application "System Events"
            keystroke "a" using command down
            delay 0.2
            keystroke "c" using command down
        end tell
        """
        self._run_osascript(script)
        copied = self._read_clipboard()
        if sentinel in copied:
            return ""
        return copied

    def send_reply(self, customer_id: str, reply: str) -> None:
        del customer_id
        self.activate()
        self._write_clipboard(reply)
        script = """
        tell application "System Events"
            delay 0.4
            keystroke "v" using command down
            delay 0.2
            key code 36
        end tell
        """
        self._run_osascript(script)

    def poll_new_messages(self) -> list[dict]:
        return []

    @staticmethod
    def _run_osascript(script: str) -> str:
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                text=True,
                timeout=WechatDesktopAdapter.osascript_timeout_seconds,
            )
            return result.stdout
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                "执行微信桌面自动化超时，请检查是否已经授予终端/ Python 辅助功能权限。"
            ) from exc
        except subprocess.CalledProcessError as exc:
            stderr = exc.stderr.strip()
            raise RuntimeError(
                f"执行微信桌面自动化失败：{stderr or '未知错误'}"
            ) from exc

    @staticmethod
    def _read_clipboard() -> str:
        result = subprocess.run(
            ["pbpaste"],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    @staticmethod
    def _write_clipboard(text: str) -> None:
        subprocess.run(
            ["pbcopy"],
            check=True,
            input=text,
            text=True,
            capture_output=True,
        )
