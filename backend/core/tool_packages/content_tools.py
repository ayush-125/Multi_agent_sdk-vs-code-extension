import os
from core.tool_packages.base_package import ToolPackage
from core.tools import Tool, write_to_file

def generate_mermaid_diagram(description: str, file_path: str) -> str:
    """Generates a Mermaid diagram string and saves it to a .mmd or .md file."""
    # The actual LLM logic will be handled by the agent's instructions,
    # this tool just saves the output that the agent formulates.
    return write_to_file(file_path, description)

def generate_latex_document(content: str, file_path: str) -> str:
    """Saves LaTeX content to a .tex file."""
    return write_to_file(file_path, content)

CONTENT_TOOLS_INSTRUCTIONS = """You are the Content Tools Package.
Your job is to generate highly structured content such as Outlines, Mermaid diagrams, and LaTeX documents.
When instructed to create a Mermaid diagram, you must use valid Mermaid syntax.
When instructed to create LaTeX, use valid LaTeX syntax.
When generating an outline, provide a clean, logical markdown structure.
You can use your tools to save these directly to files if the Orchestrator provides a file path.
Ensure your outputs are precise and strictly adhere to enterprise SOTA guidelines.
"""

class ContentToolsPackage(ToolPackage):
    def __init__(self, model: str = "openrouter/free"):
        super().__init__("ContentTools", CONTENT_TOOLS_INSTRUCTIONS, model)
        
        self._tools_map = {
            "generate_mermaid_diagram": generate_mermaid_diagram,
            "generate_latex_document": generate_latex_document
        }
        
        self.tools_schema = [Tool(func).to_schema() for func in self._tools_map.values()]

    async def execute_tool(self, function_name: str, args: dict) -> str:
        if function_name in self._tools_map:
            func = self._tools_map[function_name]
            try:
                return func(**args)
            except Exception as e:
                return f"Error executing {function_name}: {e}"
        return super().execute_tool(function_name, args)
