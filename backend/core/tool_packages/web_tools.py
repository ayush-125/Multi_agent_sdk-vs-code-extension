import httpx
from bs4 import BeautifulSoup
from core.tool_packages.base_package import ToolPackage
from core.tools import search_web, Tool

def scrape_url(url: str) -> str:
    """Fetches and extracts the main text content from a web page using BeautifulSoup."""
    try:
        # We use a synchronous wrapper for simplicity, though httpx supports async
        import requests
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Remove script and style elements
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.decompose()
            
        text = soup.get_text(separator=' ', strip=True)
        
        # Simple text truncation if the page is absolutely massive
        if len(text) > 20000:
            text = text[:20000] + "... [TRUNCATED DUE TO SIZE]"
            
        return f"--- SCRAPED CONTENT FROM {url} ---\n{text}"
    except Exception as e:
        return f"Error scraping URL: {e}"

WEB_TOOLS_INSTRUCTIONS = """You are the Web Tools Package.
Your job is to search the internet and scrape web pages to extract highly relevant information.
Filter out all noise, boilerplate, and irrelevant data.
Provide the Orchestrator with a concise, highly precise summary of the findings that directly answer the task's instruction.
"""

class WebToolsPackage(ToolPackage):
    def __init__(self, model: str = "openrouter/free"):
        super().__init__("WebTools", WEB_TOOLS_INSTRUCTIONS, model)
        
        self._tools_map = {
            "search_web": search_web,
            "scrape_url": scrape_url
        }
        
        self.tools_schema = [Tool(func).to_schema() for func in self._tools_map.values()]

    async def execute_tool(self, function_name: str, args: dict) -> str:
        """Execute the mapped physical tool."""
        if function_name in self._tools_map:
            func = self._tools_map[function_name]
            try:
                return func(**args)
            except Exception as e:
                return f"Error executing {function_name}: {e}"
        return super().execute_tool(function_name, args)
