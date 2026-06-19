# Multi-Agent SDK

A powerful, Enterprise-Grade Multi-Agent Software Development Life Cycle (SDLC) SDK and VS Code Extension. This system provides a fully decoupled, context-aware AI assistant right in your editor. It utilizes an advanced "Brain and Body" architecture to delegate tasks to specialized Tool Packages, ensuring state-of-the-art accuracy and context preservation.

## Features

- **Decoupled Cognitive Architecture**: A central "Orchestrator" brain delegates sub-tasks to independent, specialized Tool Packages (the "Body").
- **Enterprise-Grade Reviewers**: Both the Orchestrator and every Tool Package operate within a 3-loop cognitive cycle. An internal "Reviewer" agent audits outputs against strict SOTA heuristics before they are finalized.
- **Dynamic Context Tree (Zero Token Explosion)**: Massive tool outputs, deep conversation histories, and raw data dumps are automatically compressed and saved to a Hybrid SQLite vault (`context_nodes`). The Orchestrator interacts with tiny `[NODE: key]` pointers instead of bloating the active context window.
- **Specialized Tool Packages**:
  - `Code Tools`: Automates codebase analysis, terminal execution, and precise file modifications (routed to strong local coding models like `qwen2.5-coder:7b`).
  - `Web Tools`: Scrapes the internet using `beautifulsoup4` and `duckduckgo_search`.
  - `Document Tools`: Extracts structured data from PDFs (`pdfplumber`) and Office/HTML docs (`markitdown`).
  - `Image Tools`: Extracts text from images via local OCR (`pytesseract`).
  - `Content Tools`: Generates syntactically correct Mermaid diagrams and LaTeX.
  - `Planner`: Breaks down massive instructions into logical steps using reasoning models.
- **Interactive VS Code Extension**: Seamless webview-based chat interface inside Visual Studio Code.
- **Multi-Model Routing**: Supports cloud-based models via OpenRouter (e.g., Anthropic, OpenAI) or fully local, privacy-first models via Ollama.

## Architecture

The project is split into two primary components:

### 1. VS Code Extension (`/extension`)
Written in TypeScript, the extension provides the UI and IDE integrations.
- **Chat Panel**: A React-like vanilla JS webview communicating via WebSockets.
- **Workspace Watcher**: Listens for file saves, renames, and deletions.
- **Context Menus**: Right-click context menus in the explorer and editor to quickly attach files or selections to the active agent session.

### 2. Python Backend Server (`/backend`)
A FastAPI-based local server built on a decoupled, asynchronous multi-agent design.
- **The Brain (`core/orchestrator.py`)**: The central routing logic that analyzes the user's intent and delegates tasks over a Hybrid SQLite Task Bus.
- **The Body (`core/tool_packages/`)**: Independent, specialized agents that process instructions in isolation, review their own work, and return highly distilled insights.
- **Context Management (`core/sessions.py` & `core/tool_packages/communication.py`)**: Manages the SQLite vault, swapping heavy raw data out of RAM and replacing it with semantic pointers.

## Setup & Installation

### Prerequisites
- Node.js & npm (for the extension)
- Python 3.10+ (for the backend)
- System OCR: `sudo apt-get install tesseract-ocr` (for Image Tools)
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
4. Open the project in VS Code and press `F5` to start debugging the extension.
