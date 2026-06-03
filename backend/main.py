import os
import json
import uvicorn
import logging
import uuid
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from core.agent import Agent
from core.sessions import SessionManager
from core.tools import get_default_tools
from core.parsing import get_workspace_context, create_book_index, semantic_chunk_file
from core.index_db import FileIndexManager
from pydantic import BaseModel
import os

index_manager = FileIndexManager()
_ACTIVE_TASKS = {}

class IndexEvent(BaseModel):
    action: str
    path: str
    old_path: str = None

async def generate_file_summary(file_path: str):
    """Background worker to generate a 1-sentence semantic summary of a saved file."""
    try:
        if not os.path.exists(file_path):
            return
        # Only summarize code files
        if not file_path.endswith(('.py', '.js', '.ts', '.tsx', '.jsx', '.html', '.css', '.go', '.rs')):
            return
            
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
        
        # If file is massive, we also build its Hybrid Vectorless Index
        if len(lines) > 500:
            index_manager.clear_chunks(file_path)
            chunks = semantic_chunk_file(file_path, max_lines=400)
            
            for idx, chunk in enumerate(chunks):
                chunk_text = chunk['text']
                # Summarize this specific chunk
                summarizer = Agent(
                    name="ChunkSummarizer",
                    instructions="You are a codebase analyzer. Respond ONLY with a 1-sentence Semantic Purpose of this code section.",
                    model="openrouter/free", 
                    tools=[]
                )
                chunk_resp = await summarizer.run([{"role": "user", "content": f"Summarize this code chunk:\n\n{chunk_text[:1000]}"}]) # Limit to 1000 chars for summary
                chunk_summary = chunk_resp[-1].get("content", "").strip().strip('"').strip("'")
                
                index_manager.insert_chunk(file_path, idx, chunk['start'], chunk['end'], chunk_summary)
            
        content = "".join(lines[:300]) # First 300 lines for the main file summary
        
        summarizer = Agent(
            name="FileSummarizer",
            instructions="You are a codebase analyzer. Respond ONLY with a single sentence Semantic Purpose of this code file. Do not use quotes or introductory text.",
            model="openrouter/free", # fast free model
            tools=[]
        )
        new_messages = await summarizer.run([{"role": "user", "content": f"Summarize the purpose of this file:\n\n{content}"}])
        final_summary = new_messages[-1].get("content", "").strip().strip('"').strip("'")
        
        if final_summary and not final_summary.startswith("Error"):
            mtime = os.path.getmtime(file_path)
            index_manager.update_summary(file_path, final_summary, mtime)
    except Exception as e:
        logger.error(f"Failed to generate file summary for {file_path}: {e}")
load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def generate_message_summary(message_id: int, content: str, model_choice: str):
    """Asynchronous worker to generate a fast semantic title for a user prompt."""
    summarizer = Agent(
        name="Summarizer",
        instructions="You are a title generator. Respond ONLY with a 5-7 word title. Do not use quotes or introductory text.",
        model=model_choice,
        tools=[]
    )
    try:
        new_messages = await summarizer.run([{"role": "user", "content": f"Summarize this query in 5 to 7 words:\n\n{content}"}])
        final_summary = new_messages[-1].get("content", "").strip().strip('"').strip("'")
        if final_summary and not final_summary.startswith("Error"):
            session_manager.update_message_summary(message_id, final_summary)
    except Exception as e:
        logger.error(f"Failed to generate summary for {message_id}: {e}")

app = FastAPI(title="Multi-Agent SDK Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/api/index_event")
async def handle_index_event(event: IndexEvent):
    if event.action == "save":
        asyncio.create_task(generate_file_summary(event.path))
    elif event.action == "delete":
        index_manager.delete_summary(event.path)
    elif event.action == "rename" and event.old_path:
        index_manager.rename_summary(event.old_path, event.path)
    return {"status": "ok"}

session_manager = SessionManager()

@app.websocket("/ws/run")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data_text = await websocket.receive_text()
            try:
                data = json.loads(data_text)
                if data.get("type") == "abort":
                    thread_id = data.get("thread_id")
                    if thread_id in _ACTIVE_TASKS:
                        _ACTIVE_TASKS[thread_id].cancel()
                        await websocket.send_text(json.dumps({"type": "status", "value": "Aborting..."}))
                    continue
                
                prompt = data.get("prompt", "")
                thread_id = data.get("thread_id")
                model_choice = data.get("model", "openrouter/free")
                priority_targets = data.get("priority_targets", [])
                attached_files = data.get("attached_files", [])
                
                if not prompt:
                    continue

                if not thread_id:
                    thread_id = str(uuid.uuid4())
                    
                async def process_prompt(thread_id, prompt, model_choice, priority_targets, attached_files):
                    try:
                        # We instantiate the agent per request to respect UI model toggles
                        architect_agent = Agent(
                            name="Architect",
                            instructions="You are a senior multi-agent SDLC architect. Write clean, efficient code and explain your reasoning clearly. Use tools when necessary.",
                            model=model_choice,
                            tools=get_default_tools()
                        )
                        
                        # Update memory FIRST with the pure user prompt
                        user_msg_id = session_manager.add_message(thread_id, {
                            "role": "user", 
                            "content": prompt,
                            "attached_files": attached_files
                        })
                        
                        # Fire-and-forget the summarizer worker
                        asyncio.create_task(generate_message_summary(user_msg_id, prompt, model_choice))
                        
                        # Send a processing status
                        await websocket.send_text(json.dumps({"type": "status", "value": f"Architect ({model_choice}) is planning..."}))
                        
                        # Run the agent natively
                        from core.tools import rollback_turn_backups, clear_turn_backups
                        
                        agent_task = asyncio.create_task(architect_agent.run(
                            session_manager.get_history(thread_id), 
                            priority_targets=priority_targets
                        ))
                        _ACTIVE_TASKS[thread_id] = agent_task
                        
                        try:
                            new_messages = await agent_task
                        except asyncio.CancelledError:
                            logging.info(f"Task for thread {thread_id} was aborted by user.")
                            rollback_turn_backups(thread_id)
                            await websocket.send_text(json.dumps({"type": "error", "value": "Operation aborted. Files safely rolled back."}))
                            return
                        finally:
                            if thread_id in _ACTIVE_TASKS:
                                del _ACTIVE_TASKS[thread_id]
                            clear_turn_backups(thread_id)
                        
                        final_response_text = ""
                        
                        # Update memory with the complete internal sequence of thoughts, tool calls, and tool responses.
                        for msg in new_messages:
                            if msg.get("content", "").startswith("Error: Local Ollama fallback failed"):
                                final_response_text = msg["content"]
                                continue
                            
                            # Only persist user/assistant messages to the SQLite Database.
                            if msg.get("role") in ["user", "assistant"]:
                                session_manager.add_message(thread_id, msg)
                                
                            if msg.get("role") == "assistant" and msg.get("content"):
                                final_response_text = msg["content"]
                        
                        if not final_response_text:
                            final_response_text = "Task completed using tools."
                        
                        # Send the final response to the UI
                        await websocket.send_text(json.dumps({"type": "reply", "value": final_response_text, "thread_id": thread_id}))
                    except Exception as e:
                        logging.error(f"Error in process_prompt: {e}")
                        await websocket.send_text(json.dumps({"type": "error", "value": f"Server Error: {str(e)}"}))

                # Spawn the task so we don't block the receive_text loop!
                asyncio.create_task(process_prompt(thread_id, prompt, model_choice, priority_targets, attached_files))

            except json.JSONDecodeError:
                await websocket.send_text(json.dumps({"type": "error", "value": "Invalid JSON format received."}))
            except Exception as e:
                logging.error(f"Error in websocket loop: {e}")
                await websocket.send_text(json.dumps({"type": "error", "value": f"Server Error: {str(e)}"}))
            
    except WebSocketDisconnect:
        logging.info("Client disconnected")

@app.get("/api/threads")
async def get_threads():
    return session_manager.get_all_threads()

@app.get("/api/threads/{thread_id}")
async def get_thread_history(thread_id: str):
    return session_manager.get_history(thread_id)

class RenameRequest(BaseModel):
    title: str

@app.put("/api/threads/{thread_id}")
async def rename_thread(thread_id: str, req: RenameRequest):
    session_manager.rename_thread(thread_id, req.title)
    return {"status": "ok"}

@app.delete("/api/threads/{thread_id}")
async def delete_thread(thread_id: str):
    session_manager.delete_thread(thread_id)
    return {"status": "ok"}

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
