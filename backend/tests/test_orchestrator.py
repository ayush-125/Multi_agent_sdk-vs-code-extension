import pytest
import asyncio
from core.orchestrator import Orchestrator
from core.sessions import SessionManager

@pytest.fixture
def mock_session():
    import uuid
    import os
    db_path = f"/tmp/test_orch_{uuid.uuid4()}.db"
    mgr = SessionManager(db_path=db_path)
    yield mgr
    if os.path.exists(db_path):
        os.remove(db_path)

@pytest.mark.asyncio
async def test_orchestrator_malformed_tool_call(mock_session):
    async def dummy_status(msg_type, value):
        pass
        
    async def dummy_feedback():
        return {"status": "APPROVED", "content": ""}

    orch = Orchestrator(mock_session, "openrouter/free", dummy_status, dummy_feedback)
    
    call_count = 0
    async def mock_call_llm(messages, tools=None):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "type": "function",
                        "function": {
                            # Missing "name" key completely
                            "arguments": "{}"
                        }
                    }
                ]
            }
        return {
            "role": "assistant",
            "content": "Finished"
        }
    
    async def mock_reviewer_call_llm(messages, tools=None):
        return {
            "role": "assistant",
            "content": "PASS"
        }

    orch.agent.call_llm = mock_call_llm
    orch.reviewer.call_llm = mock_reviewer_call_llm
    
    # Execute orchestrator run
    try:
        results = await orch.run("test_thread", [{"role": "user", "content": "Test"}])
        # It should gracefully skip the malformed tool call and not crash with a KeyError
        assert len(results) >= 0
    except KeyError as e:
        pytest.fail(f"Orchestrator crashed due to KeyError: {e}")

@pytest.mark.asyncio
async def test_orchestrator_eval_complexity(mock_session):
    async def dummy_status(msg_type, value):
        pass
        
    orch = Orchestrator(mock_session, "openrouter/free", dummy_status, None)
    
    async def mock_call_llm(messages, tools=None):
        # Mock it returning SIMPLE
        return {
            "role": "assistant",
            "content": "SIMPLE"
        }
        
    orch.agent.call_llm = mock_call_llm
    
    plan = await orch._evaluate_and_plan([{"role": "user", "content": "print hello world"}])
    assert plan is None # SIMPLE returns None for plan
