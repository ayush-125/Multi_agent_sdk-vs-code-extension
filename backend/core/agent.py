import httpx
import os
import json
import logging
import asyncio
from typing import List, Dict, Any, Optional
from .tools import Tool
from .parsing import get_workspace_context, create_book_index
from .index_db import FileIndexManager
from dotenv import load_dotenv

# This automatically looks for a local .env file and loads it
load_dotenv()  

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
_index_manager = FileIndexManager()

class Agent:
    def __init__(
        self,
        name: str,
        instructions: str,
        model: str = "openrouter/free",
        tools: Optional[List[Tool]] = None,
    ):
        self.name = name
        self.instructions = instructions
        self.model = model
        self.tools = tools or []
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "")

    async def run(self, messages: List[Dict[str, Any]], priority_targets: List[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        system_msg = {"role": "system", "content": self.instructions}
        
        # 1. Dynamically build SOTA Context from history
        context_string = ""
        
        # Aggregate all attached files across the conversation to maintain context
        all_attached_files = set()
        for msg in messages:
            if msg.get("attached_files"):
                for f in msg["attached_files"]:
                    all_attached_files.add(f)
        
        if priority_targets:
            context_string += "\n\n--- HIGH PRIORITY FOCUS AREA ---\n"
            for target in priority_targets:
                if target["type"] == "file":
                    path = target["value"]
                    # Try to get chunks first
                    chunks = _index_manager.get_chunks(path)
                    if chunks:
                        index_str = "\n".join([f"Chunk {c['chunk_id']} (Lines {c['start_line']}-{c['end_line']}): {c['summary']}" for c in chunks])
                        context_string += f"\nFile: {path}\nThis file is massive. Semantic Chunk Index:\n{index_str}\n(Use `read_file_section` to pull raw code)\n"
                    else:
                        try:
                            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                                content = f.read()
                                if len(content.splitlines()) > 500:
                                    context_string += f"\nFile: {path}\n```\n{content[:15000]}\n... [TRUNCATED] ...\n```\n"
                                else:
                                    context_string += f"\nFile: {path}\n```\n{content}\n```\n"
                        except Exception as e:
                            context_string += f"\nFile: {path}\nError reading file: {e}\n"
                elif target["type"] == "selection":
                    context_string += f"\nUser Highlighted Selection:\n```\n{target['value']}\n```\n"

        if all_attached_files:
            indices = []
            for f_path in all_attached_files:
                try:
                    index_text = await create_book_index(f_path)
                    indices.append(index_text)
                except Exception as e:
                    logger.error(f"Failed to index {f_path}: {e}")
            if indices:
                context_string += f"\n\n--- ATTACHED FILES (BOOK INDEX) ---\n" + "\n\n".join(indices)
                context_string += "\nIMPORTANT: Use the `read_section` tool to read specific sections of these files."

        if context_string:
            system_msg["content"] += context_string

        # SOTA Context Compression:
        # Strip out historical tool calls and massive raw tool outputs to prevent token explosion.
        # We only keep the clean 'user' prompts and the synthesized 'assistant' conclusions.
        compressed_messages = []
        for msg in messages:
            if msg.get("role") == "tool":
                continue # Drop historical raw tool outputs entirely
            
            # Remove custom 'attached_files' and raw 'tool_calls' arrays from historical turns
            clean_msg = {k: v for k, v in msg.items() if k not in ("attached_files", "tool_calls")}
            compressed_messages.append(clean_msg)

        # Sliding Window & Book Index Generator
        # Keep only the most recent 10 messages for active RAM to guarantee no token explosion.
        active_ram_limit = 10
        if len(compressed_messages) > active_ram_limit:
            active_ram = compressed_messages[-active_ram_limit:]
            archived_messages = compressed_messages[:-active_ram_limit]
            
            toc = []
            section_size = 6 # group every 6 messages into a section
            sections = [archived_messages[i:i + section_size] for i in range(0, len(archived_messages), section_size)]
            
            for idx, section in enumerate(sections):
                summary = "Archived conversation chunk"
                for msg in section:
                    if msg.get("role") == "user" and msg.get("summary"):
                        summary = msg["summary"]
                        break
                
                start_id = section[0].get("id", 0)
                end_id = section[-1].get("id", 0)
                if start_id and end_id:
                    toc.append(f"Section {idx}: {summary} (Message IDs {start_id} to {end_id})")
                    
            if toc:
                context_string += "\n\n--- CHAT HISTORY INDEX (VECTORLESS RAG) ---\n" + "\n".join(toc)
                context_string += "\nNOTE: These older turns are archived. Use the `read_chat_section(start_id, end_id)` tool to load the full text of these past turns into your active memory if needed."
        else:
            active_ram = compressed_messages

        if context_string:
            system_msg["content"] += context_string

        full_messages = [system_msg] + active_ram

        new_messages = []
        for _ in range(5):
            if self.model.startswith("ollama/"):
                logger.info(f"[{self.name}] Routing explicitly to Local Ollama ({self.model})...")
                response_msg = await self._call_ollama(full_messages)
            elif self.model.startswith("openrouter/"):
                if not self.openrouter_api_key:
                    return [{"role": "assistant", "content": "Error: You selected an OpenRouter model, but no OPENROUTER_API_KEY was found. Please create a `.env` file in the `backend/` directory with your API key, or select a local Ollama model."}]
                try:
                    logger.info(f"[{self.name}] Calling OpenRouter API...")
                    response_msg = await self._call_openrouter(full_messages)
                except Exception as e:
                    return [{"role": "assistant", "content": f"Error: OpenRouter API call failed. Details: {str(e)}"}]
            else:
                logger.warning(f"[{self.name}] Unknown model prefix for {self.model}. Defaulting to Ollama.")
                response_msg = await self._call_ollama(full_messages)

            new_messages.append(response_msg)

            if response_msg.get("tool_calls"):
                full_messages.append(response_msg)
                for tool_call in response_msg["tool_calls"]:
                    function_data = tool_call.get("function", {})
                    function_name = function_data.get("name")
                    if not function_name:
                        continue
                    try:
                        arguments = json.loads(function_data.get("arguments", "{}"))
                    except:
                        arguments = {}
                    
                    logger.info(f"[{self.name}] Executing tool: {function_name}")
                    tool_result = await asyncio.to_thread(self._execute_tool, function_name, arguments)
                    
                    tool_msg = {
                        "role": "tool",
                        "tool_call_id": tool_call.get("id", "fallback_id"),
                        "name": function_name,
                        "content": str(tool_result)
                    }
                    full_messages.append(tool_msg)
                    new_messages.append(tool_msg)
                continue
            else:
                return new_messages

        new_messages.append({"role": "assistant", "content": "Error: Max tool iterations reached."})
        return new_messages

    def _execute_tool(self, name: str, args: Dict[str, Any]) -> str:
        for tool in self.tools:
            if tool.name == name:
                return tool.execute(**args)
        return f"Tool {name} not found."

    async def _call_openrouter(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.openrouter_api_key}",
            "HTTP-Referer": "http://localhost:8000",
            "X-Title": "Multi-Agent SDK",
        }
        
        payload = {
            "model": self.model,
            "messages": messages
        }
        if self.tools:
            payload["tools"] = [tool.to_schema() for tool in self.tools]
            payload["tool_choice"] = "auto"

        async with httpx.AsyncClient(timeout=300.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]

    async def _call_ollama(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        url = "http://127.0.0.1:11434/api/chat"
        
        # Format messages for Ollama (it doesn't natively support tool calls out of the box in the same way, but some models do)
        # We strip tool messages for basic fallback compatibility
        clean_messages = [m for m in messages if m["role"] in ["system", "user", "assistant"]]
        
        target_model = self.model.replace("ollama/", "") if self.model.startswith("ollama/") else "qwen2.5-coder:7b"
        
        payload = {
            "model": target_model,
            "messages": clean_messages,
            "stream": False,
            "keep_alive": -1
        }

        urls = ["http://localhost:11434/api/chat", "http://127.0.0.1:11434/api/chat"]
        last_error = None
        
        for url in urls:
            try:
                async with httpx.AsyncClient(timeout=300.0) as client:
                    response = await client.post(url, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    # Return standard message dict
                    return data["message"]
            except Exception as e:
                last_error = e
                continue

        logger.error(f"[{self.name}] Local Ollama failed: {last_error}. Is Ollama running?")
        return {"role": "assistant", "content": f"Error: Local Ollama fallback failed. Details: {str(last_error)}"}
