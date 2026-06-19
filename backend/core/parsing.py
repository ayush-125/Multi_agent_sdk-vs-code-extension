import os
import json
import asyncio
import ast
import re
from typing import Dict, List, Any

# mtime cache for AST skeletons
_AST_CACHE = {}

def extract_structure(file_path: str) -> str:
    """Extracts class and function signatures from Python or JS/TS files."""
    ext = os.path.splitext(file_path)[1]
    structure = []
    
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
            if '\ufffd' in content:
                structure.append("# [WARNING] Unreadable binary/unicode chunks were ignored in this file.")
            
        if ext == '.py':
            tree = ast.parse(content)
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    structure.append(f"class {node.name}:")
                elif isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
                    args = [arg.arg for arg in node.args.args]
                    structure.append(f"def {node.name}({', '.join(args)}):")
                    
        elif ext in ['.ts', '.js']:
            class_matches = re.finditer(r'class\s+([A-Za-z0-9_]+)', content)
            for m in class_matches:
                structure.append(f"class {m.group(1)} {{}}")
                
            func_matches = re.finditer(r'(?:function\s+([A-Za-z0-9_]+)\s*\(|const\s+([A-Za-z0-9_]+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)', content)
            for m in func_matches:
                name = m.group(1) or m.group(2)
                if name:
                    structure.append(f"function {name}()")
                    
    except Exception as e:
        return f"Error parsing {file_path}: {str(e)}"
        
    return "\n".join(structure) if structure else "No structural elements found."

def semantic_chunk_file(file_path: str, max_lines: int = 500) -> List[Dict[str, Any]]:
    """Chunks a file logically using AST to avoid splitting classes/functions."""
    ext = os.path.splitext(file_path)[1]
    
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
    except FileNotFoundError:
        return []
        
    chunks = []
    
    if ext == '.py':
        try:
            content = "".join(lines)
            tree = ast.parse(content)
            
            current_chunk_lines = []
            current_start = 1
            
            for node in tree.body:
                if hasattr(node, 'lineno') and hasattr(node, 'end_lineno'):
                    node_lines = node.end_lineno - node.lineno + 1
                    
                    if len(current_chunk_lines) + node_lines > max_lines and current_chunk_lines:
                        end_line = node.lineno - 1
                        chunks.append({
                            'start': current_start,
                            'end': end_line,
                            'text': "".join(lines[current_start-1:end_line])
                        })
                        current_start = node.lineno
                        current_chunk_lines = []
                    
                    current_chunk_lines.extend(lines[node.lineno-1:node.end_lineno])
                    
            if current_chunk_lines:
                chunks.append({
                    'start': current_start,
                    'end': len(lines),
                    'text': "".join(lines[current_start-1:])
                })
                
            if chunks:
                return chunks
        except Exception:
            pass # Fallback to naive chunking
            
    # Fallback/Naive chunking for non-Python or failed parses
    for i in range(0, len(lines), max_lines):
        end = min(i + max_lines, len(lines))
        chunks.append({
            'start': i + 1,
            'end': end,
            'text': "".join(lines[i:end])
        })
        
    return chunks

async def get_workspace_context(workspace_path: str) -> str:
    """Generates a SOTA Hierarchical Repo Map + Semantic Triage for AST extraction."""
    def _build_context():
        # 1. Full Directory Tree (Zero Token Waste)
        tree_lines = []
        all_files = []
        
        for root, dirs, files in os.walk(workspace_path):
            # Ignore heavy/noisy directories
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ['node_modules', '__pycache__', 'dist', 'build', 'target', 'venv', 'env']]
            
            rel_root = os.path.relpath(root, workspace_path)
            if rel_root == '.':
                rel_root = ''
            
            # Format the tree hierarchy
            level = rel_root.count(os.sep) if rel_root else 0
            indent = '  ' * level
            if rel_root:
                tree_lines.append(f"{indent}{os.path.basename(root)}/")
                
            for file in files:
                if file.startswith('.'): continue
                file_path = os.path.join(root, file)
                rel_path = os.path.relpath(file_path, workspace_path)
                
                tree_lines.append(f"{indent}  {file}")
                
                try:
                    mtime = os.path.getmtime(file_path)
                except:
                    mtime = 0
                
                # Semantic Scoring: Boost files in root dir
                is_root = 1 if level == 0 else 0
                all_files.append({
                    'path': file_path,
                    'rel_path': rel_path,
                    'mtime': mtime,
                    'score': (is_root * 10000000000) + mtime # Rank root files higher, then by mtime
                })

        # 2. Semantic Triage: Take top 50 files
        all_files.sort(key=lambda x: x['score'], reverse=True)
        top_files = all_files[:50]
        
        # 3. Targeted AST Extraction
        ast_parts = []
        for file_data in top_files:
            file_path = file_data['path']
            rel_path = file_data['rel_path']
            mtime = file_data['mtime']
            
            if file_path in _AST_CACHE and _AST_CACHE[file_path]['mtime'] == mtime:
                struct = _AST_CACHE[file_path]['struct']
            else:
                struct = extract_structure(file_path)
                _AST_CACHE[file_path] = {'mtime': mtime, 'struct': struct}
                
            if struct:
                ast_parts.append(f"### File: {rel_path}\n{struct}")
                
        tree_str = "\n".join(tree_lines)
        ast_str = "\n".join(ast_parts)
        
        return f"--- FULL WORKSPACE DIRECTORY TREE ---\n{tree_str}\n\n--- CRITICAL / RECENT FILES AST (Top {len(top_files)}) ---\n{ast_str}"

    return await asyncio.to_thread(_build_context)

async def create_book_index(file_path: str) -> str:
    """Creates a 'Table of Contents' / Chunk index for large files (Book Index RAG)."""
    def _index():
        try:
            from markitdown import MarkItDown
            md = MarkItDown()
            result = md.convert(file_path)
            content = result.text_content
            
            lines = content.split('\n')
            if len(lines) <= 500:
                return f"--- FULL CONTENT OF {os.path.basename(file_path)} ---\n{content}\n--- END OF FILE ---"
                
            chunks = [lines[i:i + 500] for i in range(0, len(lines), 500)]
            
            toc = []
            for i, chunk in enumerate(chunks):
                header = "Section"
                for line in chunk[:20]:
                    if line.startswith('#'):
                        header = line.strip('#').strip()
                        break
                toc.append(f"Section {i}: {header} (Lines {i*500} to {(i+1)*500})")
                
            return f"Book Index for {os.path.basename(file_path)}:\n" + "\n".join(toc)
        except Exception as e:
            # Fallback for UnicodeDecodeError or MarkItDown failures
            try:
                with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                    warning = "[WARNING] Unreadable binary/unicode chunks were ignored." if '\ufffd' in content else ""
                    lines = content.split('\n')
                    chunks = [lines[i:i + 500] for i in range(0, len(lines), 500)]
                    toc = [f"Section {i} (Lines {i*500} to {(i+1)*500})" for i in range(len(chunks))]
                    return f"Book Index for {os.path.basename(file_path)} {warning}:\n" + "\n".join(toc)
            except Exception as inner_e:
                return f"Error indexing document {file_path}: {inner_e}"
            
    return await asyncio.to_thread(_index)

def read_section(file_path: str, section_index: int) -> str:
    """Reads a specific 500-line chunk from a large file."""
    try:
        from markitdown import MarkItDown
        md = MarkItDown()
        result = md.convert(file_path)
        content = result.text_content
        lines = content.split('\n')
        
        start = section_index * 500
        end = start + 500
        return "\n".join(lines[start:end])
    except Exception as e:
        # Fallback raw reading
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            lines = content.split('\n')
            start = section_index * 500
            end = start + 500
            chunk_data = "\n".join(lines[start:end])
            if '\ufffd' in chunk_data:
                return "[WARNING] Unreadable binary/unicode chunks were ignored in this read.\n" + chunk_data
            return chunk_data
        except Exception as inner_e:
            return f"Error reading section: {inner_e}"

def view_file_lines(file_path: str, start_line: int, end_line: int) -> str:
    """Read specific lines from a file."""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
        
        start = max(0, start_line - 1)
        end = min(len(lines), end_line)
        chunk_data = "".join(lines[start:end])
        if '\ufffd' in chunk_data:
            return "[WARNING] Unreadable binary/unicode chunks were ignored in this read.\n" + chunk_data
        return chunk_data
    except Exception as e:
        return f"Error viewing file lines: {e}"
