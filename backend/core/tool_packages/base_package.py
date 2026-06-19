import json
import logging
import asyncio
from typing import List, Dict, Any, Optional
from core.base_agent import BaseAgent

logger = logging.getLogger(__name__)

REVIEWER_PROMPT_TEMPLATE = """You are an internal Enterprise Quality Reviewer for the {package_name} package.
Your objective is to ensure the package strictly adhered to the assigned instruction from the Orchestrator,
and that the output is highly filtered, precise, and contains no raw data dumps.

Assigned Instruction:
{instruction}

Tool Package Output:
{output}

Review heuristics:
1. Did the package fully complete the instruction?
2. Is the output clean, precise, and filtered according to enterprise SOTA guidelines?
3. If code was generated, is it syntactically complete without placeholders?

If the output meets all criteria, respond exactly with "PASS".
If it is subpar, explain precisely what is wrong and what must be fixed in the next internal iteration.
"""

class ToolPackage:
    """Base class for all independent tool packages."""
    
    def __init__(self, name: str, instructions: str, model: str):
        self.name = name
        self.agent = BaseAgent(name, instructions, model)
        self.reviewer = BaseAgent(f"{name}_Reviewer", "You are an internal tool reviewer.", model)
        # Packages define their own schemas (OpenAI function calling format)
        self.tools_schema: List[Dict[str, Any]] = []

    async def run(self, instruction: str, context: Optional[List[Dict[str, Any]]] = None) -> str:
        """Runs the tool package in an independent loop (max 3 iterations) with internal review."""
        loop_count = 0
        max_loops = 3
        
        # Start with context if provided, else just the instruction
        messages = context or []
        messages.append({"role": "user", "content": f"Task Instruction: {instruction}\nExecute this precisely."})
        
        while loop_count < max_loops:
            logger.info(f"[{self.name}] Starting internal loop {loop_count+1}/{max_loops}")
            
            response_msg = await self.agent.call_llm(messages, tools=self.tools_schema if self.tools_schema else None)
            messages.append(response_msg)
            
            # Execute physical tools if called
            if response_msg.get("tool_calls"):
                for tool_call in response_msg["tool_calls"]:
                    function_data = tool_call.get("function", {})
                    function_name = function_data.get("name")
                    if not function_name:
                        continue
                    try:
                        args = json.loads(function_data.get("arguments", "{}"))
                        logger.info(f"[{self.name}] Executing internal tool: {function_name}")
                        tool_result = await self.execute_tool(function_name, args)
                        
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.get("id", "fallback_id"),
                            "name": function_name,
                            "content": tool_result
                        })
                    except Exception as e:
                        logger.error(f"[{self.name}] Tool {function_name} failed: {e}")
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.get("id", "fallback_id"),
                            "name": function_name,
                            "content": f"Error: {str(e)}"
                        })
                # After tool execution, loop back to let the agent synthesize the result
                loop_count += 1
                continue
            
            # No tools called -> agent generated an output. Time to review it.
            output_content = response_msg.get("content", "")
            if not output_content:
                loop_count += 1
                continue
                
            review_prompt = REVIEWER_PROMPT_TEMPLATE.format(
                package_name=self.name,
                instruction=instruction,
                output=output_content
            )
            
            review_res = await self.reviewer.call_llm([{"role": "user", "content": review_prompt}])
            review_feedback = (review_res.get("content") or "").strip()
            
            logger.info(f"[{self.name}_Reviewer] Feedback: {review_feedback}")
            
            if "PASS" in review_feedback.upper():
                logger.info(f"[{self.name}] Output passed internal review.")
                return output_content
            else:
                logger.info(f"[{self.name}] Output rejected internally. Looping to correct.")
                messages.append({
                    "role": "user",
                    "content": f"INTERNAL REVIEWER FEEDBACK: Output was subpar. Fix the following issues:\n{review_feedback}"
                })
                loop_count += 1
        
        logger.warning(f"[{self.name}] Max internal iterations reached without PASS.")
        # If we max out, return the last best output but denote it failed review
        return f"[WARNING: Max internal iterations reached. Output may be imperfect.]\n{response_msg.get('content', '')}"
        
    async def execute_tool(self, function_name: str, args: Dict[str, Any]) -> str:
        """Override this in subclasses to map function names to actual Python logic."""
        return f"Error: Tool {function_name} is not implemented in {self.name}."
