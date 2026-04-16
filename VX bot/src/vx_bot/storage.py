from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import AnalysisResult, Customer, Message, PendingReply


class Storage:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    customer_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    profile_summary TEXT NOT NULL DEFAULT '',
                    personality_traits TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id TEXT NOT NULL,
                    sender_role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
                );

                CREATE TABLE IF NOT EXISTS analyses (
                    customer_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    personality_traits TEXT NOT NULL,
                    customer_tags TEXT NOT NULL DEFAULT '',
                    priority_level TEXT NOT NULL DEFAULT 'normal',
                    stage TEXT NOT NULL,
                    recommended_style TEXT NOT NULL,
                    risk_flags TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
                );

                CREATE TABLE IF NOT EXISTS pending_replies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id TEXT NOT NULL,
                    reply_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    reason TEXT NOT NULL DEFAULT '',
                    unread_count INTEGER NOT NULL DEFAULT 0,
                    last_customer_message TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    sent_at TEXT,
                    FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS customer_memory (
                    customer_id TEXT PRIMARY KEY,
                    long_summary TEXT NOT NULL DEFAULT '',
                    key_facts TEXT NOT NULL DEFAULT '[]',
                    last_customer_msg_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
                );
                """
            )
            analysis_columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(analyses)").fetchall()
            }
            if "customer_tags" not in analysis_columns:
                try:
                    conn.execute(
                        "ALTER TABLE analyses ADD COLUMN customer_tags TEXT NOT NULL DEFAULT ''"
                    )
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc):
                        raise
            if "priority_level" not in analysis_columns:
                try:
                    conn.execute(
                        "ALTER TABLE analyses ADD COLUMN priority_level TEXT NOT NULL DEFAULT 'normal'"
                    )
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc):
                        raise
            pending_columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(pending_replies)").fetchall()
            }
            if "unread_count" not in pending_columns:
                try:
                    conn.execute(
                        "ALTER TABLE pending_replies ADD COLUMN unread_count INTEGER NOT NULL DEFAULT 0"
                    )
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc):
                        raise
            if "last_customer_message" not in pending_columns:
                try:
                    conn.execute(
                        "ALTER TABLE pending_replies ADD COLUMN last_customer_message TEXT NOT NULL DEFAULT ''"
                    )
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc):
                        raise

    def upsert_customer(self, customer: Customer) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO customers (
                    customer_id, display_name, note, profile_summary,
                    personality_traits, updated_at
                ) VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(customer_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    note = excluded.note,
                    profile_summary = excluded.profile_summary,
                    personality_traits = excluded.personality_traits,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    customer.customer_id,
                    customer.display_name,
                    customer.note,
                    customer.profile_summary,
                    customer.personality_traits,
                ),
            )

    def add_message(self, message: Message) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (customer_id, sender_role, content)
                VALUES (?, ?, ?)
                """,
                (message.customer_id, message.sender_role, message.content),
            )

    def list_messages(self, customer_id: str, limit: int = 30) -> list[Message]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT customer_id, sender_role, content, created_at
                FROM messages
                WHERE customer_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (customer_id, limit),
            ).fetchall()
        return [Message(**dict(row)) for row in reversed(rows)]

    def count_messages(self, customer_id: str, sender_role: str | None = None) -> int:
        with self._connect() as conn:
            if sender_role is None:
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM messages
                    WHERE customer_id = ?
                    """,
                    (customer_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM messages
                    WHERE customer_id = ? AND sender_role = ?
                    """,
                    (customer_id, sender_role),
                ).fetchone()
        return int(row["cnt"] if row else 0)

    def save_analysis(self, customer_id: str, analysis: AnalysisResult) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO analyses (
                    customer_id, summary, personality_traits, customer_tags, priority_level, stage,
                    recommended_style, risk_flags, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(customer_id) DO UPDATE SET
                    summary = excluded.summary,
                    personality_traits = excluded.personality_traits,
                    customer_tags = excluded.customer_tags,
                    priority_level = excluded.priority_level,
                    stage = excluded.stage,
                    recommended_style = excluded.recommended_style,
                    risk_flags = excluded.risk_flags,
                    updated_at = excluded.updated_at
                """,
                (
                    customer_id,
                    analysis.summary,
                    analysis.personality_traits,
                    analysis.customer_tags,
                    analysis.priority_level,
                    analysis.stage,
                    analysis.recommended_style,
                    analysis.risk_flags,
                    analysis.updated_at,
                ),
            )

    def get_analysis(self, customer_id: str) -> AnalysisResult:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT summary, personality_traits, customer_tags, priority_level, stage,
                       recommended_style, risk_flags, updated_at
                FROM analyses
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()
        if row is None:
            return AnalysisResult.empty()
        return AnalysisResult(**dict(row))

    def get_customer(self, customer_id: str) -> Customer | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT customer_id, display_name, note, profile_summary,
                       personality_traits, updated_at
                FROM customers
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()
        if row is None:
            return None
        return Customer(**dict(row))

    def list_customers(self, limit: int = 200) -> list[Customer]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT customer_id, display_name, note, profile_summary,
                       personality_traits, updated_at
                FROM customers
                WHERE EXISTS (
                    SELECT 1 FROM messages WHERE messages.customer_id = customers.customer_id
                )
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [Customer(**dict(row)) for row in rows]

    def create_pending_reply(
        self,
        customer_id: str,
        reply_text: str,
        reason: str,
        unread_count: int = 0,
        last_customer_message: str = "",
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO pending_replies (
                    customer_id, reply_text, reason, unread_count, last_customer_message
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (customer_id, reply_text, reason, unread_count, last_customer_message),
            )
            return int(cursor.lastrowid)

    def get_pending_reply(self, pending_id: int) -> PendingReply | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, customer_id, reply_text, status, reason, created_at, sent_at,
                       unread_count, last_customer_message
                FROM pending_replies
                WHERE id = ?
                """,
                (pending_id,),
            ).fetchone()
        if row is None:
            return None
        return PendingReply(**dict(row))

    def list_pending_replies(
        self,
        status: str | None = "pending",
        limit: int = 20,
    ) -> list[PendingReply]:
        with self._connect() as conn:
            if status is None:
                rows = conn.execute(
                    """
                    SELECT id, customer_id, reply_text, status, reason, created_at, sent_at,
                           unread_count, last_customer_message
                    FROM pending_replies
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, customer_id, reply_text, status, reason, created_at, sent_at,
                           unread_count, last_customer_message
                    FROM pending_replies
                    WHERE status = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (status, limit),
                ).fetchall()
        return [PendingReply(**dict(row)) for row in rows]

    def mark_pending_reply_sent(self, pending_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_replies
                SET status = 'sent', sent_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (pending_id,),
            )

    def cancel_pending_reply(self, pending_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_replies
                SET status = 'cancelled'
                WHERE id = ?
                """,
                (pending_id,),
            )

    def update_pending_reply_text(self, pending_id: int, reply_text: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_replies
                SET reply_text = ?
                WHERE id = ?
                """,
                (reply_text, pending_id),
            )

    def get_customer_memory(self, customer_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT customer_id, long_summary, key_facts, last_customer_msg_count, updated_at
                FROM customer_memory
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()
        if row is None:
            return None
        raw_facts = str(row["key_facts"] or "[]")
        try:
            facts = json.loads(raw_facts)
            if not isinstance(facts, list):
                facts = []
        except json.JSONDecodeError:
            facts = []
        return {
            "customer_id": str(row["customer_id"]),
            "long_summary": str(row["long_summary"] or ""),
            "key_facts": [str(item) for item in facts if str(item).strip()],
            "last_customer_msg_count": int(row["last_customer_msg_count"] or 0),
            "updated_at": str(row["updated_at"] or ""),
        }

    def upsert_customer_memory(
        self,
        customer_id: str,
        long_summary: str,
        key_facts: list[str],
        last_customer_msg_count: int,
    ) -> None:
        serialized_facts = json.dumps(key_facts, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO customer_memory (
                    customer_id, long_summary, key_facts, last_customer_msg_count, updated_at
                ) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(customer_id) DO UPDATE SET
                    long_summary = excluded.long_summary,
                    key_facts = excluded.key_facts,
                    last_customer_msg_count = excluded.last_customer_msg_count,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    customer_id,
                    long_summary,
                    serialized_facts,
                    last_customer_msg_count,
                ),
            )

    def ensure_default_name_filters(
        self,
        blacklist: tuple[str, ...] = (),
        whitelist: tuple[str, ...] = (),
    ) -> None:
        existing_blacklist, existing_whitelist = self.get_name_filters()
        if not existing_blacklist and blacklist:
            self.set_text_setting("blacklist_names", ",".join(blacklist))
        if not existing_whitelist and whitelist:
            self.set_text_setting("whitelist_names", ",".join(whitelist))

    def get_name_filters(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        blacklist = self.get_text_setting("blacklist_names", "")
        whitelist = self.get_text_setting("whitelist_names", "")
        return self._parse_name_list(blacklist), self._parse_name_list(whitelist)

    def save_name_filters(self, blacklist_text: str, whitelist_text: str) -> None:
        self.set_text_setting("blacklist_names", blacklist_text)
        self.set_text_setting("whitelist_names", whitelist_text)

    def get_text_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT value
                FROM app_settings
                WHERE key = ?
                """,
                (key,),
            ).fetchone()
        if row is None:
            return default
        return str(row["value"])

    def set_text_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value
                """,
                (key, value),
            )

    @staticmethod
    def _parse_name_list(raw: str) -> tuple[str, ...]:
        pieces = []
        for line in raw.replace(",", "\n").splitlines():
            name = line.strip()
            if name and name not in pieces:
                pieces.append(name)
        return tuple(pieces)
