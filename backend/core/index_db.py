import sqlite3
import os
from typing import Dict, Optional, List, Any

class FileIndexManager:
    def __init__(self, db_path: str = ".agent_index.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS files (
                    path TEXT PRIMARY KEY,
                    summary TEXT,
                    mtime REAL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS file_chunks (
                    path TEXT,
                    chunk_id INTEGER,
                    start_line INTEGER,
                    end_line INTEGER,
                    summary TEXT,
                    PRIMARY KEY (path, chunk_id)
                )
            ''')
            conn.commit()

    def update_summary(self, path: str, summary: str, mtime: float):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO files (path, summary, mtime, updated_at) 
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(path) DO UPDATE SET 
                summary=excluded.summary, 
                mtime=excluded.mtime,
                updated_at=CURRENT_TIMESTAMP
            ''', (path, summary, mtime))
            conn.commit()

    def delete_summary(self, path: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM files WHERE path = ?", (path,))
            cursor.execute("DELETE FROM file_chunks WHERE path = ?", (path,))
            conn.commit()

    def rename_summary(self, old_path: str, new_path: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE files SET path = ?, updated_at = CURRENT_TIMESTAMP WHERE path = ?", (new_path, old_path))
            cursor.execute("UPDATE file_chunks SET path = ? WHERE path = ?", (new_path, old_path))
            conn.commit()

    def get_summary(self, path: str) -> Optional[str]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT summary FROM files WHERE path = ?", (path,))
            row = cursor.fetchone()
            return row[0] if row else None

    def get_all_summaries(self) -> Dict[str, str]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT path, summary FROM files")
            return {row[0]: row[1] for row in cursor.fetchall()}

    def clear_chunks(self, path: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM file_chunks WHERE path = ?", (path,))
            conn.commit()

    def insert_chunk(self, path: str, chunk_id: int, start_line: int, end_line: int, summary: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO file_chunks (path, chunk_id, start_line, end_line, summary) 
                VALUES (?, ?, ?, ?, ?)
            ''', (path, chunk_id, start_line, end_line, summary))
            conn.commit()

    def get_chunks(self, path: str) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT chunk_id, start_line, end_line, summary FROM file_chunks WHERE path = ? ORDER BY chunk_id ASC", (path,))
            return [{"chunk_id": r[0], "start_line": r[1], "end_line": r[2], "summary": r[3]} for r in cursor.fetchall()]
