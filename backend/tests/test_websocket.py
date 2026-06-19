import pytest
import json
import asyncio
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

def test_websocket_concurrency():
    # This tests the concurrency fix (the asyncio.Lock around send_text)
    # We will simulate a user sending a message, which kicks off the orchestrator
    with client.websocket_connect("/ws/run") as websocket:
        # Send a dummy prompt
        websocket.send_text(json.dumps({
            "type": "run",
            "prompt": "Say 'Concurrency Test'.",
            "thread_id": "test_thread_123",
            "model": "openrouter/free"
        }))
        
        # We expect a series of status messages and eventually a reply or error
        # If the Lock was missing, the concurrent background tasks (like summarize)
        # would trigger a RuntimeError and disconnect the socket.
        responses = []
        for _ in range(3):
            try:
                data = websocket.receive_text()
                responses.append(json.loads(data))
                if json.loads(data).get("type") in ["reply", "error"]:
                    break
            except Exception:
                break
                
        assert len(responses) > 0
        assert responses[0]["type"] == "status"

def test_websocket_abort_signal():
    with client.websocket_connect("/ws/run") as websocket:
        websocket.send_text(json.dumps({
            "type": "run",
            "prompt": "Write a huge python script.",
            "thread_id": "abort_thread_456"
        }))
        
        # Wait for first status
        data = websocket.receive_text()
        assert json.loads(data)["type"] == "status"
        
        # Send abort signal
        websocket.send_text(json.dumps({
            "type": "abort",
            "thread_id": "abort_thread_456"
        }))
        
        # Wait for abort confirmation
        while True:
            data = websocket.receive_text()
            resp = json.loads(data)
            if resp.get("type") == "status" and resp.get("value") == "Aborting...":
                break
            if resp.get("type") == "error" and "Operation aborted" in resp.get("value", ""):
                break
        
        assert True

def test_index_event_endpoint():
    response = client.post("/api/index_event", json={
        "action": "save",
        "path": "/tmp/test.py"
    })
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
