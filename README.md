# Multi-Agent SDK

A powerful Multi-Agent Software Development Life Cycle (SDLC) SDK and VS Code Extension that provides an intelligent, context-aware AI assistant right in your editor. This tool allows you to collaborate with AI agents to generate code, refactor existing files, run terminal commands, and perform complex tasks using advanced context management.

## Features

- **Interactive VS Code Extension**: A seamless webview-based chat interface right within Visual Studio Code.
- **High-Priority Intentional Context**: Mark specific files or code selections as "High Priority" so the AI strictly focuses on them.
- **Multi-Model Support**: Use cloud-based models via OpenRouter (e.g., Anthropic, OpenAI) or fully local, privacy-first models via Ollama (e.g., `qwen2.5-coder:7b`, `llama3:8b`).
- **Autonomous Tool Execution**: The agent can read files, write and replace code, search the web (DuckDuckGo), execute terminal commands, and handle massive log outputs dynamically.
- **SOTA Context Management**: Uses Vectorless RAG with semantic chunking to handle massive files and long conversation histories without running into token limits or context degradation.
- **Atomic Aborts & Safe Rollbacks**: Any file changes made by the AI during a turn are backed up and can be instantly rolled back if the task is aborted or errors occur.
- **Diff Previews**: Proposed code changes are shown using a VS Code Diff Editor before you choose to accept them.

## Architecture

The project is split into two primary components:

### 1. VS Code Extension (`/extension`)
Written in TypeScript, the extension provides the UI and IDE integrations.
- **Chat Panel**: A React-like vanilla JS webview communicating via WebSockets.
- **Workspace Watcher**: Listens for file saves, renames, and deletions to keep the backend semantic index updated.
- **Context Menus**: Right-click context menus in the explorer and editor to quickly attach files or selections to the active agent session.

### 2. Python Backend Server (`/backend`)
A FastAPI-based local server that orchestrates the AI agents and handles tools.
- **Agent Orchestrator (`core/agent.py`)**: Manages the prompt building, tool calling loop, and context window compression.
- **Vectorless File Indexing (`core/index_db.py`, `core/parsing.py`)**: Automatically chunks large files and generates 1-sentence semantic summaries using an asynchronous LLM worker. 
- **Tool Suite (`core/tools.py`)**: Provides the agent with capabilities such as executing terminal commands (`run_terminal_command`), reading files, and writing file edits securely.
- **Session Manager (`core/sessions.py`)**: Backs up conversational turns in SQLite databases (`.agent_sessions.db` and `.agent_index.db`).

## Setup & Installation

### Prerequisites
- Node.js & npm (for the extension)
- Python 3.10+ (for the backend)
- (Optional) [Ollama](https://ollama.com/) running locally for local models.

### Backend Setup
1. Navigate to the `backend` directory.
2. Create a virtual environment and install dependencies:
   ```bash
   cd backend
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Create a `.env` file in the `backend` folder. If using OpenRouter, add:
   ```env
   OPENROUTER_API_KEY=your_api_key_here
   ```
4. Start the backend server:
   ```bash
   python main.py
   ```
   *The server runs on `http://127.0.0.1:8000`.*

### Extension Setup
1. Navigate to the `extension` directory.
2. Install dependencies:
   ```bash
   cd extension
   npm install
   ```
3. Compile the extension:
   ```bash
   npm run compile
   ```
4. Open the project in VS Code and press `F5` to start debugging the extension, or package it into a `.vsix` file using `vsce`.

## Usage
Once the extension is installed and the backend is running:
1. Open the **Agent SDK** panel from the VS Code Activity Bar.
2. Click **New Conversation**.
3. Select your desired model (OpenRouter or Ollama) from the dropdown.
4. Right-click any file in the explorer and select **AI: Mark File as High Priority** to attach it to the context, or highlight text in the editor and choose **AI: Mark Selection as High Priority**.
5. Type your request and click **Send to Architect**.

