import uuid
from core.tool_packages.base_package import ToolPackage
from core.tools import Tool
from core.sessions import SessionManager

COMMUNICATION_TOOLS_INSTRUCTIONS = """You are the Communication Package.
Your goal is to assist the Orchestrator by compressing data flows and preventing token explosion.
If a tool produces a massive payload, compress it into a highly dense semantic summary.
You also have access to the Context Tree (SQLite). You can store massive raw data as Context Nodes and return short pointers (e.g., [NODE: <key>]) to the Orchestrator.
When the Orchestrator needs the raw data back, it will ask you to retrieve the node.
Your outputs must be extremely concise and structural.
"""

class CommunicationPackage(ToolPackage):
    def __init__(self, session_manager: SessionManager, model: str = "openrouter/free"):
        super().__init__("Communication", COMMUNICATION_TOOLS_INSTRUCTIONS, model)
        self.session_manager = session_manager
        
        self._tools_map = {
            "compress_data": self.compress_data,
            "store_context_node": self.store_context_node,
            "retrieve_context_node": self.retrieve_context_node
        }
        
        self.tools_schema = [Tool(func).to_schema() for func in self._tools_map.values()]

    def compress_data(self, data: str) -> str:
        """Use this to simulate or handle string compression / summarization locally. For heavy summarization, the LLM loop will naturally compress."""
        # The LLM itself handles the compression when it reads the data and outputs a summary.
        # This function acts as a formal endpoint for it.
        return f"Data received for compression. Length: {len(data)}. Please output a dense semantic summary."

    def store_context_node(self, thread_id: str, data: str) -> str:
        """Stores massive text data into SQLite and returns a short pointer key."""
        try:
            key = str(uuid.uuid4())[:8]
            self.session_manager.store_context_node(thread_id, key, data)
            return f"[NODE: {key}] stored successfully. Use this pointer instead of the raw data."
        except Exception as e:
            return f"Error storing context node: {e}"

    def retrieve_context_node(self, key: str) -> str:
        """Retrieves raw data for a specific Context Node pointer."""
        try:
            data = self.session_manager.retrieve_context_node(key)
            return data
        except Exception as e:
            return f"Error retrieving context node: {e}"

    async def execute_tool(self, function_name: str, args: dict) -> str:
        if function_name in self._tools_map:
            func = self._tools_map[function_name]
            try:
                return func(**args)
            except Exception as e:
                return f"Error executing {function_name}: {e}"
        return super().execute_tool(function_name, args)
