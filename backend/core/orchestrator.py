import json
import logging
import asyncio
from typing import List, Dict, Any
from .base_agent import BaseAgent
from .sessions import SessionManager
from .tool_packages.planner import PlannerPackage
from .tool_packages.code_tools import CodeToolsPackage
from .tool_packages.web_tools import WebToolsPackage
from .tool_packages.document_tools import DocumentToolsPackage
from .tool_packages.content_tools import ContentToolsPackage
from .tool_packages.communication import CommunicationPackage
from .tool_packages.image_tools import ImageToolsPackage

logger = logging.getLogger(__name__)

ORCHESTRATOR_INSTRUCTIONS = """You are the Orchestrator (The Brain) of an enterprise-grade multi-agent system.
Your audience is a Senior SDE/Architect. Your outputs must be highly precise and filtered.
Do not provide "raw and rough" data dumps.
Your job is to solve the user's prompt by delegating sub-tasks to specialized Tool Packages.
You have access to the `delegate_task` tool. Use it to send tasks to:
- planner: Break down complex tasks into sub-tasks.
- code_tools: Analyze, execute code, and run CLI commands.
- document_tools: Process PDFs, Docs, Word, and Markitdown.
- image_tools: Extract text and information from images (.jpg, .png) using OCR.
- content_tools: Generate Mermaid diagrams, LaTeX, Outlines.
- web_tools: Scrape and interact with the web.
- communication: Summarize dataflow and prevent token explosion.

Provide extremely precise instructions to these packages. You can call multiple tools if needed.
Once you have gathered enough information to fully satisfy the user's request, formulate your final highly filtered, expert response.
"""

REVIEWER_INSTRUCTIONS = """You are the Orchestrator's internal Reviewer.
Your job is to evaluate the Orchestrator's proposed final response against the user's original request.
Critique heuristics:
1. Does it directly address the user's core intent?
2. Is it free of raw/unfiltered data dumps?
3. Is the tone appropriate for a Senior SDE/Architect?
4. Is it factually supported by the tools' findings?

If the response is excellent and meets all criteria, output "PASS".
If it is subpar, output a concise explanation of what is wrong and what the Orchestrator must do to fix it. Do NOT output PASS if it needs fixing.
"""

DELEGATE_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "delegate_task",
        "description": "Delegates precise tasks to specialized tool packages. You can delegate multiple tasks simultaneously to different packages to run in parallel.",
        "parameters": {
            "type": "object",
            "properties": {
                "delegations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "package_name": {
                                "type": "string",
                                "enum": ["planner", "code_tools", "document_tools", "image_tools", "content_tools", "web_tools", "communication"]
                            },
                            "instruction": {
                                "type": "string",
                                "description": "Highly precise and filtered instruction for the tool package."
                            }
                        },
                        "required": ["package_name", "instruction"]
                    }
                }
            },
            "required": ["delegations"]
        }
    }
}

class Orchestrator:
    def __init__(self, session_manager: SessionManager, model: str = "openrouter/free", status_callback=None, wait_for_feedback=None):
        self.agent = BaseAgent("Orchestrator", ORCHESTRATOR_INSTRUCTIONS, model)
        self.reviewer = BaseAgent("OrchestratorReviewer", REVIEWER_INSTRUCTIONS, model)
        self.session_manager = session_manager
        self.status_callback = status_callback
        self.wait_for_feedback = wait_for_feedback
        
    async def _evaluate_and_plan(self, messages: List[Dict[str, Any]]) -> str | None:
        if not self.status_callback or not self.wait_for_feedback:
            return None
            
        eval_prompt = [
            {"role": "user", "content": "Analyze the request above. Is this a complex task requiring multiple steps, file modifications, or external tools, or is it a simple task (e.g. greeting, basic question)? If it is simple, reply EXACTLY with 'SIMPLE'. If it is complex, output a detailed, step-by-step implementation plan for how you will solve it."}
        ]
        
        await self.status_callback("progress", "Evaluating task complexity...")
        res = await self.agent.call_llm(messages + eval_prompt)
        content = (res.get("content") or "").strip()
        
        if content == "SIMPLE" or "SIMPLE" in content[:10]:
            return None
            
        plan_content = content
        while True:
            await self.status_callback("plan_review", plan_content)
            feedback_data = await self.wait_for_feedback()
            
            status = feedback_data.get("status", "")
            if status == "APPROVED":
                return feedback_data.get("content", plan_content)
                
            await self.status_callback("progress", "Refining plan based on user feedback...")
            refine_prompt = [
                {"role": "assistant", "content": plan_content},
                {"role": "user", "content": f"USER FEEDBACK: {feedback_data.get('content', '')}\n\nPlease update the implementation plan based on this feedback."}
            ]
            res = await self.agent.call_llm(messages + refine_prompt)
            plan_content = (res.get("content") or "").strip()
        
    async def run(self, thread_id: str, messages: List[Dict[str, Any]], priority_targets: List[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        self.current_thread_id = thread_id
        
        # Phase 4 Context Engineering: Dynamic Context Tree
        # Strip out historical massive tool outputs to prevent token explosion.
        compressed_messages = []
        for msg in messages:
            if msg.get("role") == "tool":
                continue # Drop historical raw tool outputs entirely
            clean_msg = {k: v for k, v in msg.items() if k not in ("attached_files", "tool_calls")}
            compressed_messages.append(clean_msg)
            
        # Inject context pointers into the current (last) user prompt
        if compressed_messages and compressed_messages[-1].get("role") == "user":
            current_msg = compressed_messages[-1]
            last_raw_msg = messages[-1]
            
            injection = ""
            if last_raw_msg.get("attached_files"):
                injection += "\n\n[USER ATTACHED FILES]:\n"
                for f in last_raw_msg.get("attached_files", []):
                    injection += f"- {f}\n"
                injection += "(Do NOT guess the contents of these files. Use `document_tools` or `image_tools` to parse them if needed.)\n"
                
            if priority_targets:
                injection += "\n[PRIORITY FOCUS AREAS]:\n"
                for pt in priority_targets:
                    content = pt.get('content', '')
                    if content:
                        # If the user highlighted specific code, inject it directly for immediate Intentional Context
                        injection += f"\n--- File: {pt.get('path', 'Unknown')} (Lines {pt.get('start_line', '')}-{pt.get('end_line', '')}) ---\n{content}\n"
                    else:
                        injection += f"- File: {pt.get('path', 'Unknown')} (Lines {pt.get('start_line', '')}-{pt.get('end_line', '')})\n"
                injection += "(Focus your task strictly on these priority areas.)\n"
                
            current_msg["content"] += injection
            
        # Sliding Window & Context Node Storage
        # Keep only the most recent 10 messages for active RAM.
        active_ram_limit = 10
        active_messages = []
        
        if len(compressed_messages) > active_ram_limit:
            active_ram = compressed_messages[-active_ram_limit:]
            archived_messages = compressed_messages[:-active_ram_limit]
            
            # Create a Context Node for the archived chat history
            archive_data = "\\n".join([f"[{m.get('role', 'unknown')}]: {m.get('content', '')}" for m in archived_messages])
            # We bypass the communication package for direct Orchestrator storage efficiency here
            import uuid
            archive_key = f"chat_archive_{str(uuid.uuid4())[:6]}"
            self.session_manager.store_context_node(thread_id, archive_key, archive_data)
            
            system_msg = {
                "role": "system", 
                "content": f"NOTE: Older conversation history has been archived to SQLite to save memory. If you need it, instruct the `communication` package to retrieve [NODE: {archive_key}]."
            }
            active_messages = [system_msg] + active_ram
        else:
            active_messages = compressed_messages
            
        approved_plan = await self._evaluate_and_plan(active_messages)
        if approved_plan:
            active_messages.append({"role": "system", "content": f"Here is the user-approved implementation plan to follow:\n\n{approved_plan}"})
        
        loop_count = 0
        max_loops = 3
        
        new_messages = []
        
        while loop_count < max_loops:
            logger.info(f"[Orchestrator] Starting outer loop iteration {loop_count+1}/{max_loops}")
            if self.status_callback:
                await self.status_callback("progress", f"Thinking... (Loop {loop_count+1}/{max_loops})")
            
            # 1. Orchestrator thinks and decides
            response_msg = await self.agent.call_llm(active_messages, tools=[DELEGATE_TOOL_SCHEMA])
            active_messages.append(response_msg)
            new_messages.append(response_msg)
            
            # 2. Check if Orchestrator called any tools
            if response_msg.get("tool_calls"):
                tasks = []
                for tool_call in response_msg["tool_calls"]:
                    function_data = tool_call.get("function", {})
                    function_name = function_data.get("name")
                    if not function_name:
                        continue
                    if function_name == "delegate_task":
                        try:
                            args = json.loads(tool_call["function"]["arguments"])
                            delegations = args.get("delegations", [])
                            
                            for req in delegations:
                                package_name = req.get("package_name")
                                instruction = req.get("instruction")
                                if package_name and instruction:
                                    logger.info(f"[Orchestrator] Queuing delegation to {package_name}: {instruction}")
                                    if self.status_callback:
                                        await self.status_callback("progress", f"Delegating to {package_name}...")
                                    
                                    async def execute_and_log(p_name, inst):
                                        task_id = self.session_manager.create_task_bus_entry(thread_id, p_name, inst)
                                        tool_resp = await self._route_to_package(p_name, inst)
                                        self.session_manager.update_task_bus_status(task_id, "completed", tool_resp)
                                        if self.status_callback:
                                            await self.status_callback("progress", f"Received output from {p_name}")
                                        return f"[Response from {p_name}]:\n{tool_resp}"
                                        
                                    tasks.append(execute_and_log(package_name, instruction))
                        except Exception as e:
                            logger.error(f"[Orchestrator] Delegation parsing error: {e}")
                            
                if tasks:
                    logger.info(f"[Orchestrator] Executing {len(tasks)} tool delegations in PARALLEL...")
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                    combined_resp = ""
                    for i, res in enumerate(results):
                        if isinstance(res, Exception):
                            combined_resp += f"\n[Task {i+1} Failed]: {str(res)}\n"
                        else:
                            combined_resp += f"\n[Task {i+1} Output] {res}\n"
                            
                    # For openAI/openRouter structure, we need to respond to the tool_call_id
                    # However, since we bundled everything into one logic block, we'll append a single tool role message
                    tool_msg = {
                        "role": "tool",
                        "tool_call_id": response_msg["tool_calls"][0].get("id"),
                        "name": "delegate_task",
                        "content": combined_resp.strip()
                    }
                    active_messages.append(tool_msg)
                    new_messages.append(tool_msg)
                else:
                    err_msg = {
                        "role": "tool",
                        "tool_call_id": response_msg["tool_calls"][0].get("id"),
                        "name": "delegate_task",
                        "content": "Error: No valid delegations provided."
                    }
                    active_messages.append(err_msg)
                    new_messages.append(err_msg)
                
                # Continue loop after tools complete so Orchestrator can see results
                loop_count += 1
                continue
            
            # 3. If no tools were called, Orchestrator is proposing a final response
            final_content = response_msg.get("content", "")
            
            # 4. Reviewer checks the response
            if self.status_callback:
                await self.status_callback("progress", "Reviewing proposed response internally...")
            review_prompt = [
                {"role": "user", "content": f"Original Request/Context is above. \n\nProposed Final Response:\n{final_content}\n\nReview this response based on the heuristics."}
            ]
            review_res = await self.reviewer.call_llm(active_messages + review_prompt)
            review_text = (review_res.get("content") or "").strip()
            
            logger.info(f"[OrchestratorReviewer] Feedback: {review_text}")
            
            if "PASS" in review_text.upper():
                logger.info("[Orchestrator] Reviewer passed the response.")
                if self.status_callback:
                    await self.status_callback("progress", "Response approved by reviewer.")
                break # We are done!
            else:
                logger.info("[Orchestrator] Reviewer rejected. Looping again with feedback.")
                if self.status_callback:
                    await self.status_callback("progress", f"Reviewer requested changes...")
                feedback_msg = {
                    "role": "user",
                    "content": f"SYSTEM REVIEWER FEEDBACK: Your response was subpar. You must fix it. Feedback:\n{review_text}"
                }
                active_messages.append(feedback_msg)
                new_messages.append(feedback_msg)
                loop_count += 1
                
        if loop_count >= max_loops:
            logger.warning("[Orchestrator] Max iterations reached.")
            final_msg = {"role": "assistant", "content": "Error: Maximum Orchestrator iterations reached without Reviewer approval."}
            new_messages.append(final_msg)
            
        # Cleanup transient SQLite bloat (massive tool responses) now that the turn is over
        self.session_manager.cleanup_thread_bloat(thread_id)
            
        return new_messages

    async def _route_to_package(self, package_name: str, instruction: str) -> str:
        if package_name == "planner":
            package = PlannerPackage(model=self.agent.model)
            return await package.run(instruction)
        elif package_name == "code_tools":
            # For code tools, default to qwen coder if local, otherwise use the orchestrator's model
            model_choice = "qwen2.5-coder:7b" if self.agent.model.startswith("ollama/") else self.agent.model
            package = CodeToolsPackage(model=model_choice)
            return await package.run(instruction)
        elif package_name == "web_tools":
            package = WebToolsPackage(model=self.agent.model)
            return await package.run(instruction)
        elif package_name == "document_tools":
            package = DocumentToolsPackage(model=self.agent.model)
            return await package.run(instruction)
        elif package_name == "image_tools":
            package = ImageToolsPackage(model=self.agent.model)
            return await package.run(instruction)
        elif package_name == "content_tools":
            package = ContentToolsPackage(model=self.agent.model)
            return await package.run(instruction)
        elif package_name == "communication":
            # Pass session_manager to CommunicationPackage
            package = CommunicationPackage(session_manager=self.session_manager, model=self.agent.model)
            # Add current thread_id to the instruction so the package knows where to store
            augmented_instruction = f"[Thread ID: {self.current_thread_id}]\n{instruction}"
            return await package.run(augmented_instruction)
        else:
            # Simulate other packages for now
            await asyncio.sleep(1)
            return f"[Simulated execution from {package_name}]: Task received and completed successfully. Output is highly filtered."
