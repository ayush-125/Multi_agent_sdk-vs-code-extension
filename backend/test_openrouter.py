import asyncio
import os
import httpx
from core.agent import Agent
from core.tools import get_default_tools

async def test_openrouter():
    agent = Agent(
        name="Test",
        instructions="Test",
        model="openrouter/free",
        tools=get_default_tools()
    )
    
    messages = [{"role": "user", "content": "Hello"}]
    try:
        res = await agent._call_openrouter(messages)
        print("SUCCESS:", res)
    except Exception as e:
        print("ERROR:", type(e), str(e))
        if hasattr(e, 'response'):
            print("RESPONSE TEXT:", e.response.text)

if __name__ == "__main__":
    asyncio.run(test_openrouter())
