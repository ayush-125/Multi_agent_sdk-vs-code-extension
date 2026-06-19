import inspect
import logging
from typing import Callable, Dict, Any, List

logger = logging.getLogger(__name__)

class Tool:
    def __init__(self, func: Callable):
        self.func = func
        self.name = func.__name__
        self.description = func.__doc__ or "No description provided."

    def execute(self, **kwargs) -> Any:
        try:
            return self.func(**kwargs)
        except Exception as e:
            logger.error(f"Error executing tool {self.name}: {e}")
            return f"Error executing tool: {e}"
        
    def to_schema(self) -> Dict[str, Any]:
        sig = inspect.signature(self.func)
        properties = {}
        for param_name, param in sig.parameters.items():
            if param_name == "self":
                continue
            properties[param_name] = {"type": "string"}
            
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": list(properties.keys())
                }
            }
        }

def search_web(query: str) -> str:
    """Search the web for information using DuckDuckGo."""
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=3))
            if not results:
                return "No results found."
            
            output = ""
            for r in results:
                output += f"Title: {r.get('title')}\nBody: {r.get('body')}\nLink: {r.get('href')}\n\n"
            return output
    except ImportError:
        return "duckduckgo_search library is not installed."
    except Exception as e:
        return f"Search failed: {e}"

import subprocess
import uuid
import os
import json

_LOG_CACHE = {}
_TURN_BACKUPS = {}
_ACTIVE_PROCESSES = []
JOURNAL_FILE = ".rollback_journal.json"

def _save_journal():
    try:
        with open(JOURNAL_FILE, 'w', encoding='utf-8') as f:
            json.dump(_TURN_BACKUPS, f)
    except Exception as e:
        logger.error(f"Failed to save rollback journal: {e}")

def _clear_journal():
    try:
        if os.path.exists(JOURNAL_FILE):
            os.remove(JOURNAL_FILE)
    except Exception as e:
        logger.error(f"Failed to clear rollback journal: {e}")

def rollback_turn_backups(thread_id: str = None, recover: bool = False):
    """Restores all file backups made during the current turn, undoing partial LLM edits."""
    global _TURN_BACKUPS, _ACTIVE_PROCESSES, _LOG_CACHE
    
    if recover:
        try:
            if os.path.exists(JOURNAL_FILE):
                with open(JOURNAL_FILE, 'r', encoding='utf-8') as f:
                    _TURN_BACKUPS = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load journal for recovery: {e}")
            
    for file_path, original_content in _TURN_BACKUPS.items():
        try:
            if original_content is None:
                if os.path.exists(file_path):
                    os.remove(file_path)
            else:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(original_content)
        except Exception as e:
            logger.error(f"Failed to rollback {file_path}: {e}")
            
    for proc in _ACTIVE_PROCESSES:
        try:
            proc.kill()
        except:
            pass
            
    # Clear backups after rollback
    _TURN_BACKUPS.clear()
    _ACTIVE_PROCESSES.clear()
    _LOG_CACHE.clear()
    _clear_journal()

def clear_turn_backups(thread_id: str = None):
    """Clears the backup cache at the end of a successful turn."""
    global _TURN_BACKUPS, _ACTIVE_PROCESSES, _LOG_CACHE
    _TURN_BACKUPS.clear()
    _ACTIVE_PROCESSES.clear()
    _LOG_CACHE.clear()
    _clear_journal()

def run_terminal_command(command: str) -> str:
    """Executes a bash command and intercepts massive outputs to prevent token explosion. Returns a Log ID if output is huge."""
    global _ACTIVE_PROCESSES
    try:
        proc = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace')
        _ACTIVE_PROCESSES.append(proc)
        
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            return f"Command timed out after 30 seconds. Partial output:\n{stdout}"
            
        if proc in _ACTIVE_PROCESSES:
            _ACTIVE_PROCESSES.remove(proc)
            
        output = stdout
        if stderr:
            output += f"\n[STDERR]:\n{stderr}"
            
        if not output.strip():
            return "Command executed successfully with no output."
            
        lines = output.split('\n')
        if len(lines) <= 100:
            return f"--- COMMAND OUTPUT ---\n{output}"
            
        log_id = str(uuid.uuid4())[:8]
        chunks = [lines[i:i + 100] for i in range(0, len(lines), 100)]
        _LOG_CACHE[log_id] = chunks
        
        toc = [f"Chunk {i}: Lines {i*100} to {(i+1)*100}" for i in range(len(chunks))]
        index_str = "\n".join(toc)
        
        return (f"Output is massive ({len(lines)} lines). It has been chunked.\n"
                f"View Log ID: {log_id} using the `read_log_section` tool.\n"
                f"--- LOG INDEX ---\n{index_str}")
                
    except subprocess.TimeoutExpired:
        return "Command timed out after 30 seconds."
    except Exception as e:
        return f"Error executing command: {e}"

def read_log_section(log_id: str, chunk_id: str) -> str:
    """Reads a specific 100-line chunk of a massive terminal command output. Provide the log_id and chunk_id."""
    if log_id not in _LOG_CACHE:
        return f"Error: Log ID {log_id} not found or expired."
        
    chunks = _LOG_CACHE[log_id]
    try:
        idx = int(chunk_id)
        if idx < 0 or idx >= len(chunks):
            return f"Error: Chunk index {idx} out of bounds (0 to {len(chunks)-1})."
            
        return f"--- LOG {log_id} (Chunk {idx}) ---\n" + "\n".join(chunks[idx])
    except Exception as e:
        return f"Error reading log chunk: {e}"

from .parsing import read_section, view_file_lines

def read_chat_section(start_id: int, end_id: int) -> str:
    """Loads raw archived chat history from the SQLite database. Use this to read the exact conversation text of a specific section from the CHAT HISTORY INDEX."""
    import sqlite3
    try:
        start = int(start_id)
        end = int(end_id)
        with sqlite3.connect(".agent_sessions.db") as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT role, content, attached_files FROM messages 
                WHERE id >= ? AND id <= ? AND role IN ('user', 'assistant')
                ORDER BY id ASC
            ''', (start, end))
            rows = cursor.fetchall()
            output = []
            for row in rows:
                msg_text = f"[{row[0].upper()}]: {row[1]}"
                if row[2]: # If attached_files exists
                    msg_text += f"\n[ATTACHED FILES]: {row[2]}"
                output.append(msg_text)
            return "\n\n".join(output) if output else "No messages found in that range."
    except Exception as e:
        return f"Error reading chat section: {e}"

def read_file_section(file_path: str, start_line: int, end_line: int) -> str:
    """Loads a specific range of raw code lines from a file. Use this to read the raw body of a Semantic Chunk."""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
        
        start = max(1, int(start_line))
        end = min(len(lines), int(end_line))
        
        chunk = "".join(lines[start-1:end])
        return f"--- FILE: {file_path} (Lines {start}-{end}) ---\n{chunk}"
    except Exception as e:
        return f"Error reading file section: {e}"

def _verify_syntax(file_path: str) -> str:
    """Verifies syntax using language-specific tools if available."""
    import ast
    ext = os.path.splitext(file_path)[1].lower()
    
    try:
        if ext == '.py':
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            ast.parse(content)
            return None
        elif ext == '.js':
            res = subprocess.run(["node", "--check", file_path], capture_output=True, text=True)
            if res.returncode != 0:
                return res.stderr
        elif ext in ['.ts', '.tsx']:
            res = subprocess.run(["tsc", "--noEmit", file_path], capture_output=True, text=True)
            if res.returncode != 0:
                return res.stdout
        elif ext in ['.cpp', '.c']:
            res = subprocess.run(["g++", "-fsyntax-only", file_path], capture_output=True, text=True)
            if res.returncode != 0:
                return res.stderr
        elif ext == '.java':
            res = subprocess.run(["javac", file_path], capture_output=True, text=True)
            if res.returncode != 0:
                return res.stderr
        elif ext == '.sh':
            res = subprocess.run(["bash", "-n", file_path], capture_output=True, text=True)
            if res.returncode != 0:
                return res.stderr
    except SyntaxError as e:
        return str(e)
    except Exception:
        # If compiler isn't installed or file missing, ignore
        pass
        
    return None

def write_to_file(file_path: str, content: str) -> str:
    """Creates a new file or overwrites an existing file with the given content."""
    try:
        # Backup before overwriting
        if file_path not in _TURN_BACKUPS:
            if os.path.exists(file_path):
                with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                    _TURN_BACKUPS[file_path] = f.read()
            else:
                _TURN_BACKUPS[file_path] = None # Mark for deletion on rollback
            _save_journal()
                
        # Create directories if they don't exist
        os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
            
        syntax_error = _verify_syntax(file_path)
        if syntax_error:
            # Revert the file immediately and throw the error
            if _TURN_BACKUPS[file_path] is None:
                os.remove(file_path)
            else:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(_TURN_BACKUPS[file_path])
            return f"Syntax Error caught during write. You must fix this:\n{syntax_error}"
            
        return f"Successfully wrote to {file_path}"
    except Exception as e:
        return f"Error writing to file: {e}"

def replace_file_content(file_path: str, target_content: str, replacement_content: str) -> str:
    """Replaces the exact target_content string in a file with replacement_content."""
    try:
        if not os.path.exists(file_path):
            return f"Error: File {file_path} does not exist."
            
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
            
        if target_content not in content:
            return "Error: target_content not found in file. Ensure exact matching including whitespace."
            
        if file_path not in _TURN_BACKUPS:
            _TURN_BACKUPS[file_path] = content
            _save_journal()
            
        new_content = content.replace(target_content, replacement_content)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(new_content)
            
        syntax_error = _verify_syntax(file_path)
        if syntax_error:
            # Revert the file immediately and throw the error
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(_TURN_BACKUPS[file_path])
            return f"Syntax Error caught during replacement. You must fix this:\n{syntax_error}"
            
        return f"Successfully replaced content in {file_path}"
    except Exception as e:
        return f"Error replacing content: {e}"

def get_default_tools() -> List[Tool]:
    return [
        Tool(search_web), 
        Tool(read_section), 
        Tool(view_file_lines), 
        Tool(read_chat_section), 
        Tool(read_file_section),
        Tool(run_terminal_command),
        Tool(read_log_section),
        Tool(write_to_file),
        Tool(replace_file_content)
    ]
