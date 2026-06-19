import os
import pdfplumber
from markitdown import MarkItDown
from core.tool_packages.base_package import ToolPackage
from core.tools import Tool
from core.parsing import read_section

def extract_pdf_text(file_path: str) -> str:
    """Extracts text from a PDF file using pdfplumber."""
    try:
        if not os.path.exists(file_path):
            return f"Error: File {file_path} not found."
            
        text_content = []
        with pdfplumber.open(file_path) as pdf:
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text()
                if page_text:
                    text_content.append(f"--- PAGE {i+1} ---\n{page_text}")
                    
        full_text = "\n\n".join(text_content)
        if len(full_text) > 20000:
            full_text = full_text[:20000] + "\n... [TRUNCATED DUE TO SIZE]"
            
        return full_text
    except Exception as e:
        return f"Error extracting PDF: {e}"

def convert_to_markdown(file_path: str) -> str:
    """Converts Word, Excel, PowerPoint, or HTML files to Markdown using MarkItDown."""
    try:
        if not os.path.exists(file_path):
            return f"Error: File {file_path} not found."
            
        md = MarkItDown()
        result = md.convert(file_path)
        
        text = result.text_content
        if len(text) > 20000:
            text = text[:20000] + "\n... [TRUNCATED DUE TO SIZE]"
            
        return text
    except Exception as e:
        return f"Error converting file to Markdown: {e}"

DOCUMENT_TOOLS_INSTRUCTIONS = """You are the Document Tools Package.
Your job is to read and extract precise information from documents (PDF, Word, Excel, PPT).
Do NOT return the raw document text. You must synthesize, filter, and extract ONLY the exact information requested by the Orchestrator.
Provide a highly precise summary or extraction.
"""

class DocumentToolsPackage(ToolPackage):
    def __init__(self, model: str = "openrouter/free"):
        super().__init__("DocumentTools", DOCUMENT_TOOLS_INSTRUCTIONS, model)
        
        self._tools_map = {
            "extract_pdf_text": extract_pdf_text,
            "convert_to_markdown": convert_to_markdown,
            "read_section": read_section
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
