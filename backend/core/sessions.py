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
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS task_bus (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT,
                    package_name TEXT,
                    instruction TEXT,
                    status TEXT DEFAULT 'pending',
                    response TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(thread_id) REFERENCES threads(id)
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS context_nodes (
                    key TEXT PRIMARY KEY,
                    thread_id TEXT,
                    data TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(thread_id) REFERENCES threads(id)
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_name TEXT,
                    task_type TEXT,
                    latency_ms INTEGER,
                    success BOOLEAN,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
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
                    try:
                        msg["tool_calls"] = json.loads(row[3])
                    except json.JSONDecodeError:
                        msg["tool_calls"] = []
                if row[4]:
                    msg["tool_call_id"] = row[4]
                if row[5]:
                    msg["name"] = row[5]
                if len(row) > 6 and row[6]:
                    try:
                        msg["attached_files"] = json.loads(row[6])
                    except json.JSONDecodeError:
                        msg["attached_files"] = []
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
            cursor.execute("DELETE FROM task_bus WHERE thread_id = ?", (thread_id,))
            cursor.execute("DELETE FROM context_nodes WHERE thread_id = ?", (thread_id,))
            cursor.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
            conn.commit()

    def create_task_bus_entry(self, thread_id: str, package_name: str, instruction: str) -> str:
        task_id = str(uuid.uuid4())
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO task_bus (id, thread_id, package_name, instruction, status)
                VALUES (?, ?, ?, ?, ?)
            ''', (task_id, thread_id, package_name, instruction, 'pending'))
            conn.commit()
        return task_id

    def update_task_bus_status(self, task_id: str, status: str, response: str = None):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            if response is not None:
                cursor.execute('''
                    UPDATE task_bus 
                    SET status = ?, response = ?, updated_at = CURRENT_TIMESTAMP 
                    WHERE id = ?
                ''', (status, response, task_id))
            else:
                cursor.execute('''
                    UPDATE task_bus 
                    SET status = ?, updated_at = CURRENT_TIMESTAMP 
                    WHERE id = ?
                ''', (status, task_id))
            conn.commit()

    def get_task_bus_entries(self, thread_id: str) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, package_name, instruction, status, response, updated_at
                FROM task_bus WHERE thread_id = ? ORDER BY updated_at ASC
            ''', (thread_id,))
            rows = cursor.fetchall()
            return [{
                "id": row[0],
                "package_name": row[1],
                "instruction": row[2],
                "status": row[3],
                "response": row[4],
                "updated_at": row[5]
            } for row in rows]

    def store_context_node(self, thread_id: str, key: str, data: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT OR REPLACE INTO context_nodes (key, thread_id, data) VALUES (?, ?, ?)", (key, thread_id, data))
            conn.commit()

    def retrieve_context_node(self, key: str) -> str:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT data FROM context_nodes WHERE key = ?", (key,))
            row = cursor.fetchone()
            return row[0] if row else "Error: Context node not found."

    def cleanup_thread_bloat(self, thread_id: str):
        """Removes massive tool responses from the task_bus to prevent SQLite bloat."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE task_bus 
                SET response = '[CLEARED TO PREVENT DB BLOAT]' 
                WHERE thread_id = ? AND status = 'completed' AND response IS NOT NULL AND response != '[CLEARED TO PREVENT DB BLOAT]'
            ''', (thread_id,))
            conn.commit()
            
        self.cleanup_telemetry_garbage()

    def log_telemetry(self, model_name: str, task_type: str, latency_ms: int, success: bool):
        import logging
        logger = logging.getLogger(__name__)
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO telemetry (model_name, task_type, latency_ms, success)
                    VALUES (?, ?, ?, ?)
                ''', (model_name, task_type, latency_ms, success))
                conn.commit()
        except Exception as e:
            logger.error(f"Error logging telemetry: {e}")

    def get_model_success_rate(self, model_name: str) -> float:
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*), SUM(CASE WHEN success THEN 1 ELSE 0 END) FROM telemetry WHERE model_name = ?', (model_name,))
                row = cursor.fetchone()
                if not row or row[0] == 0:
                    return 1.0
                return (row[1] or 0) / row[0]
        except Exception:
            return 1.0

    def cleanup_telemetry_garbage(self):
        import logging
        logger = logging.getLogger(__name__)
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM telemetry WHERE timestamp < datetime('now', '-7 days')")
                conn.commit()
        except Exception as e:
            logger.error(f"Error cleaning telemetry garbage: {e}")
