import os
import requests
import base64
import httpx
from io import BytesIO
from PIL import Image
import pytesseract
from core.tool_packages.base_package import ToolPackage
from core.tools import Tool

def extract_image_to_markdown(file_path_or_url: str) -> str:
    """Extracts text and information from an image file (.jpg, .png) or URL using OCR and returns it in Markdown format."""
    try:
        if file_path_or_url.startswith("http://") or file_path_or_url.startswith("https://"):
            response = requests.get(file_path_or_url, timeout=10)
            response.raise_for_status()
            img = Image.open(BytesIO(response.content))
            filename = file_path_or_url.split("/")[-1] or "downloaded_image"
        else:
            if not os.path.exists(file_path_or_url):
                return f"Error: Image file {file_path_or_url} not found."
            img = Image.open(file_path_or_url)
            filename = os.path.basename(file_path_or_url)
        
        # Use pytesseract to do OCR on the image
        extracted_text = pytesseract.image_to_string(img)
        
        if not extracted_text.strip():
            return f"### Image Analysis for {filename}\n\nNo text could be extracted from this image. It may be purely visual or require an advanced Vision LLM."
            
        # Format the extracted text into markdown
        markdown_output = f"### Image Analysis for {filename}\n\n"
        markdown_output += "#### Extracted Text (OCR):\n"
        markdown_output += f"```text\n{extracted_text}\n```\n"
        
        return markdown_output
    except Exception as e:
        return f"Error analyzing image: {e}\n(Ensure tesseract-ocr is installed on the system: e.g., 'sudo apt-get install tesseract-ocr')"

async def analyze_ui_with_vision(image_url_or_path: str, prompt: str) -> str:
    """Analyzes an image (UI screenshot, diagram, etc.) using a Vision LLM to extract structure, code, or details."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return "Error: OPENROUTER_API_KEY is not set. Vision models require an OpenRouter key. Use extract_image_to_markdown for local OCR instead."
        
    try:
        if image_url_or_path.startswith("http://") or image_url_or_path.startswith("https://"):
            response = requests.get(image_url_or_path, timeout=10)
            response.raise_for_status()
            img_data = response.content
            mime_type = response.headers.get('Content-Type', 'image/jpeg')
        else:
            if not os.path.exists(image_url_or_path):
                return f"Error: File {image_url_or_path} not found."
            with open(image_url_or_path, "rb") as f:
                img_data = f.read()
            ext = os.path.splitext(image_url_or_path)[1].lower()
            mime_type = f"image/{ext.strip('.')}" if ext else 'image/jpeg'
            
        base64_image = base64.b64encode(img_data).decode('utf-8')
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "model": "google/gemini-1.5-flash",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{base64_image}"
                            }
                        }
                    ]
                }
            ]
        }
        
        async with httpx.AsyncClient() as client:
            resp = await client.post("https://openrouter.ai/api/v1/chat/completions", json=payload, headers=headers, timeout=60.0)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
            
    except Exception as e:
        return f"Vision Analysis Failed: {e}"

IMAGE_TOOLS_INSTRUCTIONS = """You are the Image Tools Package.
Your job is to extract textual information from image files (like .jpg, .jpeg, .png).
You have two tools:
1. `extract_image_to_markdown`: Uses local OCR. Use this for standard text extraction if no cloud vision is needed.
2. `analyze_ui_with_vision`: Uses a state-of-the-art Vision model (Gemini/GPT). Use this when asked to analyze UI layouts, generate React code from screenshots, or understand complex diagrams.

Synthesize the extracted text if necessary to directly answer the Orchestrator's request.
"""

class ImageToolsPackage(ToolPackage):
    def __init__(self, model: str = "openrouter/free"):
        super().__init__("ImageTools", IMAGE_TOOLS_INSTRUCTIONS, model)
        
        self._tools_map = {
            "extract_image_to_markdown": extract_image_to_markdown,
            "analyze_ui_with_vision": analyze_ui_with_vision
        }
        
        self.tools_schema = [Tool(func).to_schema() for func in self._tools_map.values()]

    async def execute_tool(self, function_name: str, args: dict) -> str:
        if function_name in self._tools_map:
            func = self._tools_map[function_name]
            try:
                import asyncio
                if asyncio.iscoroutinefunction(func):
                    return await func(**args)
                else:
                    return func(**args)
            except Exception as e:
                return f"Error executing {function_name}: {e}"
        return await super().execute_tool(function_name, args)
