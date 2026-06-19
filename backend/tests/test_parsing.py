import os
import uuid
from core.parsing import extract_structure, semantic_chunk_file

def test_extract_structure_python():
    filename = f"/tmp/test_py_{uuid.uuid4()}.py"
    with open(filename, "w") as f:
        f.write("class TestClass:\n  def my_func(self, a, b):\n    pass\n")
    
    struct = extract_structure(filename)
    assert "class TestClass:" in struct
    assert "def my_func(self, a, b):" in struct
    
    os.remove(filename)

def test_extract_structure_typescript():
    filename = f"/tmp/test_ts_{uuid.uuid4()}.ts"
    with open(filename, "w") as f:
        f.write("export class MyComponent {}\nconst myFunc = async () => {}\n")
        
    struct = extract_structure(filename)
    assert "class MyComponent" in struct
    assert "function myFunc()" in struct
    
    os.remove(filename)

def test_semantic_chunk_file_missing():
    # Should safely handle missing files without crashing
    chunks = semantic_chunk_file("/tmp/does_not_exist_9999.py")
    assert chunks == []

def test_semantic_chunk_file_python():
    filename = f"/tmp/test_py_{uuid.uuid4()}.py"
    # Create 800 lines of python
    content = ""
    for i in range(800):
        content += f"def func_{i}():\n  pass\n"
        
    with open(filename, "w") as f:
        f.write(content)
        
    chunks = semantic_chunk_file(filename, max_lines=500)
    # 800 lines of python (each 2 lines), so 1600 lines total.
    # Max lines is 500. So we expect about 4 chunks.
    assert len(chunks) > 1
    
    for chunk in chunks:
        assert "start" in chunk
        assert "end" in chunk
        assert "text" in chunk
        
    os.remove(filename)
