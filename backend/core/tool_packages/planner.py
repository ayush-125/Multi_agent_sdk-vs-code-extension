from core.tool_packages.base_package import ToolPackage

PLANNER_INSTRUCTIONS = """You are the Planner Package. 
Your job is to take complex instructions from the Orchestrator and break them down into highly structured, logical step-by-step plans.
You are addressing a Senior SDE. Do not provide fluff or generic advice.
Output your plan in a highly filtered, precise structure.
Focus on dependencies, edge cases, and parallelization opportunities.
"""

class PlannerPackage(ToolPackage):
    def __init__(self, model: str = "openrouter/free"):
        # We can default to a reasoning model here if available, or stick to the user's choice.
        # Following the "specific models for specific tasks" guideline.
        super().__init__("Planner", PLANNER_INSTRUCTIONS, model)
        # The planner currently relies purely on its LLM reasoning, no external physical tools.
        self.tools_schema = []
