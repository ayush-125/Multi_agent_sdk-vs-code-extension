import os
import uuid
import pytest
from core.tools import run_terminal_command, read_log_section, write_to_file, _LOG_CACHE

def test_run_terminal_command_success():
    res = run_terminal_command("echo 'Hello World'")
    assert "Hello World" in res
    assert "COMMAND OUTPUT" in res

def test_run_terminal_command_no_output():
    res = run_terminal_command("true")
    assert "Command executed successfully with no output" in res

def test_run_terminal_command_massive_output():
    # Generate 150 lines of output
    res = run_terminal_command("seq 1 150")
    assert "Output is massive (151 lines). It has been chunked." in res
    assert "View Log ID:" in res
    
    # Extract log ID from the response
    log_id_line = [line for line in res.split('\n') if "View Log ID:" in line][0]
    log_id = log_id_line.split("View Log ID:")[1].strip().split()[0]
    
    assert log_id in _LOG_CACHE
    
    chunk_0 = read_log_section(log_id, "0")
    assert "1" in chunk_0
    assert "100" in chunk_0
    
    chunk_1 = read_log_section(log_id, "1")
    assert "101" in chunk_1
    assert "150" in chunk_1

def test_run_terminal_command_unicode_error():
    # If we output raw invalid utf-8 bytes
    res = run_terminal_command("python3 -c 'import sys; sys.stdout.buffer.write(b\"\\xff\\xfe\")'")
    # With errors='replace', it should not throw a UnicodeDecodeError and instead return the replaced string
    assert "COMMAND OUTPUT" in res
    assert "\ufffd" in res or "\ufffe" in res

def test_write_to_file_and_replace():
    import uuid
    from core.tools import replace_file_content
    filename = f"/tmp/test_file_{uuid.uuid4()}.py"
    
    res = write_to_file(filename, "print('hello')")
    assert "Successfully wrote to" in res
    
    res = replace_file_content(filename, "print('hello')", "print('world')")
    assert "Successfully replaced content" in res
    
    with open(filename, 'r') as f:
        content = f.read()
    assert "print('world')" in content
    
    if os.path.exists(filename):
        os.remove(filename)

def test_write_to_file_syntax_error():
    from core.tools import write_to_file
    import uuid
    filename = f"/tmp/test_file_{uuid.uuid4()}.py"
    
    # Write syntactically invalid Python
    res = write_to_file(filename, "def test(:\n  pass")
    assert "Syntax Error caught during write" in res
    
    # Assert file does not exist (rolled back)
    assert not os.path.exists(filename)
