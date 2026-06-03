import sqlite3
import json
import uuid
import os
from typing import List, Dict, Any

class SessionManager:
    def __init__(self, db_path: str = ".agent_sessions.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS threads (
                    id TEXT PRIMARY KEY,
                    title TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    thread_id TEXT,
                    role TEXT,
                    content TEXT,
                    tool_calls TEXT,
                    tool_call_id TEXT,
                    name TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(thread_id) REFERENCES threads(id)
                )
            ''')
            try:
                cursor.execute("ALTER TABLE messages ADD COLUMN attached_files TEXT")
            except sqlite3.OperationalError:
                pass # Column exists
            try:
                cursor.execute("ALTER TABLE messages ADD COLUMN summary TEXT")
            except sqlite3.OperationalError:
                pass # Column exists
            conn.commit()

    def create_thread(self, title: str = "New Chat") -> str:
        thread_id = str(uuid.uuid4())
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO threads (id, title) VALUES (?, ?)", (thread_id, title))
            conn.commit()
        return thread_id

    def add_message(self, thread_id: str, message: Dict[str, Any]):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT OR IGNORE INTO threads (id, title) VALUES (?, ?)", (thread_id, "New Chat"))
            cursor.execute('''
                INSERT INTO messages (thread_id, role, content, tool_calls, tool_call_id, name, attached_files)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                thread_id,
                message.get("role"),
                message.get("content", ""),
                json.dumps(message.get("tool_calls")) if message.get("tool_calls") else None,
                message.get("tool_call_id"),
                message.get("name"),
                json.dumps(message.get("attached_files")) if message.get("attached_files") else None
            ))
            message_id = cursor.lastrowid
            cursor.execute("UPDATE threads SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (thread_id,))
            conn.commit()
            return message_id

    def get_history(self, thread_id: str) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, role, content, tool_calls, tool_call_id, name, attached_files, summary
                FROM messages WHERE thread_id = ? ORDER BY id ASC
            ''', (thread_id,))
            rows = cursor.fetchall()
            history = []
            for row in rows:
                msg = {"id": row[0], "role": row[1]}
                if row[2]:
                    msg["content"] = row[2]
                if row[3]:
                    msg["tool_calls"] = json.loads(row[3])
                if row[4]:
                    msg["tool_call_id"] = row[4]
                if row[5]:
                    msg["name"] = row[5]
                if len(row) > 6 and row[6]:
                    msg["attached_files"] = json.loads(row[6])
                if len(row) > 7 and row[7]:
                    msg["summary"] = row[7]
                history.append(msg)
            return history

    def update_message_summary(self, message_id: int, summary: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE messages SET summary = ? WHERE id = ?", (summary, message_id))
            conn.commit()

    def get_all_threads(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, title, updated_at FROM threads ORDER BY updated_at DESC")
            return [{"id": row[0], "title": row[1], "updated_at": row[2]} for row in cursor.fetchall()]

    def rename_thread(self, thread_id: str, title: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE threads SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (title, thread_id))
            conn.commit()

    def delete_thread(self, thread_id: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM messages WHERE thread_id = ?", (thread_id,))
            cursor.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
            conn.commit()
