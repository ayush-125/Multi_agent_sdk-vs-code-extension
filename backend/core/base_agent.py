import os
import httpx
import logging
import json
import time
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

class BaseAgent:
    def __init__(self, name: str, instructions: str, model: str = "openrouter/free"):
        self.name = name
        self.instructions = instructions
        self.model = model
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "")

    async def call_llm(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Calls the configured LLM and returns the message response."""
        system_msg = {"role": "system", "content": self.instructions}
        full_messages = [system_msg] + messages
        
        start_time = time.time()
        success = True
        
        try:
            if self.model.startswith("ollama/"):
                from .sessions import SessionManager
                sm = SessionManager()
                success_rate = sm.get_model_success_rate(self.model)
                if success_rate < 0.5 and "openrouter" not in self.model:
                    logger.warning(f"[{self.name}] Model {self.model} has poor success rate ({success_rate:.2f}). Fallback routing to openrouter/free")
                    self.model = "openrouter/free"
                    if not self.openrouter_api_key:
                        success = False
                        return {"role": "assistant", "content": "Error: Model fallback to OpenRouter failed (No API Key)."}
                    return await self._call_openrouter(full_messages, tools)
                    
                logger.info(f"[{self.name}] Routing explicitly to Local Ollama ({self.model})...")
                res = await self._call_ollama(full_messages, tools)
                if res.get("content", "").startswith("Error:"):
                    success = False
                return res
                
            elif self.model.startswith("openrouter/"):
                if not self.openrouter_api_key:
                    success = False
                    return {"role": "assistant", "content": "Error: You selected an OpenRouter model, but no OPENROUTER_API_KEY was found."}
                try:
                    logger.info(f"[{self.name}] Calling OpenRouter API...")
                    return await self._call_openrouter(full_messages, tools)
                except Exception as e:
                    logger.error(f"[{self.name}] OpenRouter API failed: {e}")
                    success = False
                    return {"role": "assistant", "content": f"Error: OpenRouter API call failed. Details: {str(e)}"}
            else:
                logger.warning(f"[{self.name}] Unknown model prefix for {self.model}. Defaulting to Ollama.")
                res = await self._call_ollama(full_messages, tools)
                if res.get("content", "").startswith("Error:"):
                    success = False
                return res
        finally:
            latency_ms = int((time.time() - start_time) * 1000)
            try:
                from .sessions import SessionManager
                SessionManager().log_telemetry(self.model, "llm_generation", latency_ms, success)
            except Exception as e:
                logger.error(f"[{self.name}] Failed to save telemetry: {e}")

    async def _call_openrouter(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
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
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        async with httpx.AsyncClient(timeout=300.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]

    async def _call_ollama(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        target_model = self.model.replace("ollama/", "") if self.model.startswith("ollama/") else "qwen2.5-coder:7b"
        
        # Strip tool messages for basic fallback compatibility if needed
        clean_messages = [m for m in messages if m["role"] in ["system", "user", "assistant"]]
        
        payload = {
            "model": target_model,
            "messages": clean_messages,
            "stream": False,
            "keep_alive": -1
        }
        if tools:
            payload["tools"] = tools

        urls = ["http://localhost:11434/api/chat", "http://127.0.0.1:11434/api/chat"]
        last_error = None
        
        for url in urls:
            try:
                async with httpx.AsyncClient(timeout=300.0) as client:
                    response = await client.post(url, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    return data["message"]
            except Exception as e:
                last_error = e
                continue

        logger.error(f"[{self.name}] Local Ollama failed: {last_error}. Is Ollama running?")
        return {"role": "assistant", "content": f"Error: Local Ollama fallback failed. Details: {str(last_error)}"}
