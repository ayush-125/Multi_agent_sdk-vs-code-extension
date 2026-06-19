import os
import uuid
import pytest
from core.sessions import SessionManager

@pytest.fixture
def session_mgr():
    db_path = f"/tmp/test_sessions_{uuid.uuid4()}.db"
    mgr = SessionManager(db_path=db_path)
    yield mgr
    if os.path.exists(db_path):
        os.remove(db_path)

def test_create_and_delete_thread(session_mgr):
    thread_id = session_mgr.create_thread("Test Thread")
    threads = session_mgr.get_all_threads()
    assert len(threads) == 1
    assert threads[0]["title"] == "Test Thread"
    
    session_mgr.delete_thread(thread_id)
    assert len(session_mgr.get_all_threads()) == 0

def test_add_and_get_message(session_mgr):
    thread_id = session_mgr.create_thread()
    msg_id = session_mgr.add_message(thread_id, {
        "role": "user",
        "content": "Hello",
        "attached_files": [{"path": "/tmp/test.py", "content": "print('hello')"}]
    })
    
    history = session_mgr.get_history(thread_id)
    assert len(history) == 1
    assert history[0]["role"] == "user"
    assert history[0]["content"] == "Hello"
    assert len(history[0]["attached_files"]) == 1
    
def test_task_bus_bloat_cleanup(session_mgr):
    thread_id = session_mgr.create_thread()
    task_id = session_mgr.create_task_bus_entry(thread_id, "TestPkg", "Do something")
    
    session_mgr.update_task_bus_status(task_id, "completed", response="THIS IS A MASSIVE 10MB RESPONSE STRING")
    
    entries = session_mgr.get_task_bus_entries(thread_id)
    assert entries[0]["response"] == "THIS IS A MASSIVE 10MB RESPONSE STRING"
    
    session_mgr.cleanup_thread_bloat(thread_id)
    
    entries_after = session_mgr.get_task_bus_entries(thread_id)
    assert entries_after[0]["response"] == "[CLEARED TO PREVENT DB BLOAT]"

def test_telemetry_logging(session_mgr):
    session_mgr.log_telemetry("openrouter/free", "testing", 500, True)
    session_mgr.log_telemetry("openrouter/free", "testing", 400, False)
    
    success_rate = session_mgr.get_model_success_rate("openrouter/free")
    assert success_rate == 0.5
