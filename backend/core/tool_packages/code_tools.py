from core.tool_packages.base_package import ToolPackage
from core.tools import (
    run_terminal_command,
    read_log_section,
    write_to_file,
    replace_file_content,
    read_file_section,
    view_file_lines,
    Tool
)
from core.parsing import get_workspace_context

CODE_TOOLS_INSTRUCTIONS = """You are the Code Tools Package.
Your job is to analyze code, execute CLI commands, modify files precisely, and generate the Advanced Dynamic Map (Workspace Context) to understand the codebase.
You are addressing an automated Enterprise SDLC. Do not provide generic conversational text.
Your output must be the specific requested analysis, the result of a command, or confirmation of a file change.
Do not output raw file dumps; synthesize the information logically.
"""

class CodeToolsPackage(ToolPackage):
    def __init__(self, model: str = "qwen2.5-coder:7b"):
        # We default to a strong local coding model if available, but users can override.
        super().__init__("CodeTools", CODE_TOOLS_INSTRUCTIONS, model)
        
        # Load physical tools available to this package
        self._tools_map = {
            "run_terminal_command": run_terminal_command,
            "read_log_section": read_log_section,
            "write_to_file": write_to_file,
            "replace_file_content": replace_file_content,
            "read_file_section": read_file_section,
            "view_file_lines": view_file_lines,
            "get_workspace_context": get_workspace_context
        }
        
        self.tools_schema = [Tool(func).to_schema() for func in self._tools_map.values()]

    async def execute_tool(self, function_name: str, args: dict) -> str:
        """Execute the mapped physical tool."""
        if function_name in self._tools_map:
            func = self._tools_map[function_name]
            try:
                if asyncio.iscoroutinefunction(func):
                    return await func(**args)
                else:
                    return func(**args)
            except Exception as e:
                return f"Error executing {function_name}: {e}"
        return await super().execute_tool(function_name, args)
