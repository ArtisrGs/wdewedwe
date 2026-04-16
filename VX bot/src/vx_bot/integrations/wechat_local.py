from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass
class WechatLocalStatus:
    data_root: Path
    user_dir: Path | None
    key_info_db: Path | None
    message_db: Path | None
    session_db: Path | None
    contact_db: Path | None
    decrypted_db: Path | None
    encrypted: bool
    available: bool
    detail: str


class WechatLocalStore:
    def __init__(
        self,
        data_root: Path,
        user_dir: Path | None = None,
        decrypted_db: Path | None = None,
    ) -> None:
        self.data_root = data_root
        self.user_dir = user_dir
        self.decrypted_db = decrypted_db

    def detect_status(self) -> WechatLocalStatus:
        user_dir = self.user_dir or self._find_user_dir()
        key_info_db = self._find_key_info_db()
        message_db = user_dir / "db_storage/message/message_0.db" if user_dir else None
        session_db = user_dir / "db_storage/session/session.db" if user_dir else None
        contact_db = user_dir / "db_storage/contact/contact.db" if user_dir else None

        if not self.data_root.exists():
            return WechatLocalStatus(
                data_root=self.data_root,
                user_dir=None,
                key_info_db=None,
                message_db=None,
                session_db=None,
                contact_db=None,
                decrypted_db=self.decrypted_db,
                encrypted=True,
                available=False,
                detail="没有找到微信本地数据目录。",
            )

        if user_dir is None:
            return WechatLocalStatus(
                data_root=self.data_root,
                user_dir=None,
                key_info_db=key_info_db,
                message_db=None,
                session_db=None,
                contact_db=None,
                decrypted_db=self.decrypted_db,
                encrypted=True,
                available=False,
                detail="找到了微信数据根目录，但还没定位到当前登录用户目录。",
            )

        decrypted_db = self.decrypted_db
        if decrypted_db and decrypted_db.exists():
            table_names = self._list_tables(decrypted_db)
            return WechatLocalStatus(
                data_root=self.data_root,
                user_dir=user_dir,
                key_info_db=key_info_db,
                message_db=message_db,
                session_db=session_db,
                contact_db=contact_db,
                decrypted_db=decrypted_db,
                encrypted=False,
                available=bool(table_names),
                detail=f"已找到可读数据库，当前表数量：{len(table_names)}。",
            )

        return WechatLocalStatus(
            data_root=self.data_root,
            user_dir=user_dir,
            key_info_db=key_info_db,
            message_db=message_db if message_db and message_db.exists() else None,
            session_db=session_db if session_db and session_db.exists() else None,
            contact_db=contact_db if contact_db and contact_db.exists() else None,
            decrypted_db=decrypted_db,
            encrypted=True,
            available=False,
            detail=(
                "已检测到微信本地消息库，但它是加密格式。"
                "要实现自动识别新消息，还需要一份可读的解密数据库。"
            ),
        )

    def _find_user_dir(self) -> Path | None:
        if not self.data_root.exists():
            return None
        candidates = sorted(self.data_root.glob("wxid_*"))
        for candidate in candidates:
            if candidate.is_dir() and (candidate / "db_storage").exists():
                return candidate
        return None

    def _find_key_info_db(self) -> Path | None:
        if not self.data_root.exists():
            return None
        login_root = self.data_root / "all_users/login"
        if not login_root.exists():
            return None
        matches = list(login_root.glob("*/key_info.db"))
        return matches[0] if matches else None

    @staticmethod
    def _list_tables(db_path: Path) -> list[str]:
        try:
            with sqlite3.connect(db_path) as conn:
                rows = conn.execute(
                    "select name from sqlite_master where type = 'table' order by name"
                ).fetchall()
            return [row[0] for row in rows]
        except sqlite3.DatabaseError:
            return []
