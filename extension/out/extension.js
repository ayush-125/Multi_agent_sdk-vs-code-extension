"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.activate = activate;
exports.deactivate = deactivate;
const vscode = __importStar(require("vscode"));
const ws_1 = __importDefault(require("ws"));
const path = __importStar(require("path"));
const fetch = require('node-fetch');
const API_URL = 'http://127.0.0.1:8000/api/threads';
// Global state for intentional context
let priorityTargets = [];
function notifyPriorityTargetsChange() {
    if (ChatPanel.currentPanel) {
        ChatPanel.currentPanel.sendPriorityTargets(priorityTargets);
    }
}
function activate(context) {
    const historyProvider = new HistoryProvider();
    vscode.window.registerTreeDataProvider('multiAgentSdkSidebar', historyProvider);
    const diffProvider = new AgentDiffProvider();
    context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider('agent-diff', diffProvider));
    const planProvider = new AgentPlanProvider();
    context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider('agent-plan', planProvider));
    const commentController = vscode.comments.createCommentController('agentPlanComments', 'Plan Feedback');
    context.subscriptions.push(commentController);
    commentController.commentingRangeProvider = {
        provideCommentingRanges: (document) => {
            if (document.uri.scheme === 'agent-plan') {
                return [new vscode.Range(0, 0, document.lineCount - 1, 0)];
            }
            return [];
        }
    };
    const activeCommentThreads = [];
    context.subscriptions.push(vscode.commands.registerCommand('multi-agent-sdk.createComment', (reply) => {
        const thread = reply.thread;
        const newComment = new PlanComment(reply.text, vscode.CommentMode.Preview, { name: 'You' }, thread, 'canDelete');
        thread.comments = [...thread.comments, newComment];
        thread.canReply = false;
        if (!activeCommentThreads.includes(thread)) {
            activeCommentThreads.push(thread);
        }
    }));
    context.subscriptions.push(vscode.commands.registerCommand('multi-agent-sdk.deleteComment', (comment) => {
        const thread = comment.parent;
        if (!thread)
            return;
        thread.comments = thread.comments.filter(c => c.id !== comment.id);
        if (thread.comments.length === 0) {
            thread.dispose();
            const index = activeCommentThreads.indexOf(thread);
            if (index > -1)
                activeCommentThreads.splice(index, 1);
        }
    }));
    const INDEX_URL = 'http://127.0.0.1:8000/api/index_event';
    context.subscriptions.push(vscode.workspace.onDidSaveTextDocument(async (doc) => {
        if (doc.uri.scheme === 'file') {
            try {
                await fetch(INDEX_URL, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ action: 'save', path: doc.uri.fsPath })
                });
            }
            catch (e) { }
        }
    }), vscode.workspace.onDidDeleteFiles(async (e) => {
        for (const file of e.files) {
            if (file.scheme === 'file') {
                try {
                    await fetch(INDEX_URL, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ action: 'delete', path: file.fsPath })
                    });
                }
                catch (e) { }
            }
        }
    }), vscode.workspace.onDidRenameFiles(async (e) => {
        for (const file of e.files) {
            if (file.oldUri.scheme === 'file') {
                try {
                    await fetch(INDEX_URL, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ action: 'rename', old_path: file.oldUri.fsPath, path: file.newUri.fsPath })
                    });
                }
                catch (e) { }
            }
        }
    }));
    context.subscriptions.push(vscode.commands.registerCommand('multi-agent-sdk.markPriorityFile', (uri) => {
        let targetPath = uri ? uri.fsPath : (vscode.window.activeTextEditor ? vscode.window.activeTextEditor.document.fileName : null);
        if (targetPath) {
            if (!priorityTargets.some(t => t.type === 'file' && t.value === targetPath)) {
                priorityTargets.push({ type: 'file', value: targetPath });
                vscode.window.showInformationMessage(`Marked ${path.basename(targetPath)} as High Priority.`);
                notifyPriorityTargetsChange();
            }
            else {
                vscode.window.showInformationMessage(`${path.basename(targetPath)} is already marked as High Priority.`);
            }
        }
    }), vscode.commands.registerCommand('multi-agent-sdk.markPrioritySelection', () => {
        const editor = vscode.window.activeTextEditor;
        if (editor && !editor.selection.isEmpty) {
            const text = editor.document.getText(editor.selection);
            const file = editor.document.fileName;
            const lines = `Lines ${editor.selection.start.line + 1}-${editor.selection.end.line + 1}`;
            const val = `File: ${file} (${lines})\n${text}`;
            if (!priorityTargets.some(t => t.type === 'selection' && t.value === val)) {
                priorityTargets.push({ type: 'selection', value: val });
                vscode.window.showInformationMessage(`Marked selection in ${path.basename(file)} as High Priority.`);
                notifyPriorityTargetsChange();
            }
            else {
                vscode.window.showInformationMessage(`This exact selection is already marked as High Priority.`);
            }
        }
        else {
            vscode.window.showWarningMessage('No text selected to mark.');
        }
    }), vscode.commands.registerCommand('multi-agent-sdk.clearPriorityTargets', () => {
        priorityTargets = [];
        notifyPriorityTargetsChange();
        vscode.window.showInformationMessage('Priority Targets cleared.');
    }));
    let currentPanel;
    context.subscriptions.push(vscode.commands.registerCommand('multi-agent-sdk.refreshChats', () => {
        historyProvider.refresh();
    }), vscode.commands.registerCommand('multi-agent-sdk.newChat', () => {
        if (!currentPanel) {
            currentPanel = ChatPanel.createOrShow(context.extensionUri, diffProvider, planProvider, historyProvider, activeCommentThreads, commentController);
        }
        currentPanel.startNewChat();
    }), vscode.commands.registerCommand('multi-agent-sdk.openChat', async (thread) => {
        if (!currentPanel) {
            currentPanel = ChatPanel.createOrShow(context.extensionUri, diffProvider, planProvider, historyProvider, activeCommentThreads, commentController);
        }
        await currentPanel.loadThread(thread.id, thread.label);
    }), vscode.commands.registerCommand('multi-agent-sdk.renameChat', async (thread) => {
        const newName = await vscode.window.showInputBox({ prompt: "New chat name", value: thread.label });
        if (newName) {
            await fetch(`${API_URL}/${thread.id}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title: newName })
            });
            historyProvider.refresh();
        }
    }), vscode.commands.registerCommand('multi-agent-sdk.deleteChat', async (thread) => {
        const confirm = await vscode.window.showWarningMessage(`Delete ${thread.label}?`, "Yes", "No");
        if (confirm === "Yes") {
            await fetch(`${API_URL}/${thread.id}`, { method: 'DELETE' });
            historyProvider.refresh();
            if (currentPanel && currentPanel.getCurrentThreadId() === thread.id) {
                currentPanel.startNewChat();
            }
        }
    }));
}
class ChatItem extends vscode.TreeItem {
    label;
    id;
    collapsibleState;
    constructor(label, id, collapsibleState) {
        super(label, collapsibleState);
        this.label = label;
        this.id = id;
        this.collapsibleState = collapsibleState;
        this.contextValue = 'chatThread';
        this.command = {
            command: 'multi-agent-sdk.openChat',
            title: 'Open Chat',
            arguments: [this]
        };
    }
}
class HistoryProvider {
    _onDidChangeTreeData = new vscode.EventEmitter();
    onDidChangeTreeData = this._onDidChangeTreeData.event;
    refresh() {
        this._onDidChangeTreeData.fire();
    }
    getTreeItem(element) {
        return element;
    }
    async getChildren(element) {
        if (!element) {
            // Root
            const wsName = vscode.workspace.name || "No Workspace";
            const wsNode = new vscode.TreeItem(wsName, vscode.TreeItemCollapsibleState.Expanded);
            wsNode.iconPath = new vscode.ThemeIcon("folder");
            return [wsNode];
        }
        else {
            // Children of Workspace (the threads)
            try {
                const res = await fetch(API_URL);
                if (!res.ok)
                    throw new Error("API failed");
                const threads = await res.json();
                return threads.map((t) => new ChatItem(t.title, t.id, vscode.TreeItemCollapsibleState.None));
            }
            catch (e) {
                const errNode = new vscode.TreeItem("Backend unreachable", vscode.TreeItemCollapsibleState.None);
                errNode.iconPath = new vscode.ThemeIcon("error");
                return [errNode];
            }
        }
    }
}
class ChatPanel {
    diffProvider;
    planProvider;
    historyProvider;
    activeCommentThreads;
    commentController;
    static currentPanel;
    _panel;
    _disposables = [];
    _currentThreadId = null;
    ws = null;
    constructor(panel, extensionUri, diffProvider, planProvider, historyProvider, activeCommentThreads, commentController) {
        this.diffProvider = diffProvider;
        this.planProvider = planProvider;
        this.historyProvider = historyProvider;
        this.activeCommentThreads = activeCommentThreads;
        this.commentController = commentController;
        this._panel = panel;
        ChatPanel.currentPanel = this;
        this._panel.onDidDispose(() => this.dispose(), null, this._disposables);
        this._panel.webview.html = this._getHtmlForWebview(this._panel.webview, extensionUri);
        this._panel.webview.onDidReceiveMessage(async (data) => {
            if (data.type === 'sendPrompt') {
                this._sendToBackend(data.value, data.payload);
            }
            else if (data.type === 'abort') {
                if (this.ws && this.ws.readyState === ws_1.default.OPEN) {
                    this.ws.send(JSON.stringify({ type: 'abort', thread_id: this._currentThreadId }));
                }
            }
            else if (data.type === 'removePriorityTarget') {
                priorityTargets.splice(data.index, 1);
                notifyPriorityTargetsChange();
            }
            else if (data.type === 'clearPriorityTargets') {
                priorityTargets = [];
                notifyPriorityTargetsChange();
            }
            else if (data.type === 'attachFile') {
                const uris = await vscode.window.showOpenDialog({ canSelectMany: true, openLabel: 'Attach' });
                if (uris && uris.length > 0) {
                    const files = uris.map(uri => ({ path: uri.fsPath, name: path.basename(uri.fsPath) }));
                    this._panel.webview.postMessage({ type: 'filesAttached', files });
                }
            }
            else if (data.type === 'planFeedback') {
                if (data.status === 'APPROVED') {
                    if (this.ws && this.ws.readyState === ws_1.default.OPEN) {
                        this.ws.send(JSON.stringify({ type: 'plan_feedback', thread_id: this._currentThreadId, status: 'APPROVED', content: null }));
                    }
                }
                else {
                    if (this.ws && this.ws.readyState === ws_1.default.OPEN) {
                        let compiledFeedback = data.value + '\n\n';
                        if (this.activeCommentThreads.length > 0) {
                            compiledFeedback += "--- IN-PLACE COMMENTS ---\n";
                            for (const thread of this.activeCommentThreads) {
                                const line = thread.range ? thread.range.start.line + 1 : 1;
                                for (const comment of thread.comments) {
                                    const text = typeof comment.body === 'string' ? comment.body : comment.body.value;
                                    compiledFeedback += `Line ${line}: "${text}"\n`;
                                }
                            }
                            this._clearComments();
                        }
                        this.ws.send(JSON.stringify({ type: 'plan_feedback', thread_id: this._currentThreadId, status: 'FEEDBACK', content: compiledFeedback.trim() }));
                    }
                }
            }
        }, null, this._disposables);
    }
    static createOrShow(extensionUri, diffProvider, planProvider, historyProvider, activeCommentThreads, commentController) {
        const column = vscode.window.activeTextEditor ? vscode.window.activeTextEditor.viewColumn : undefined;
        const panel = vscode.window.createWebviewPanel('multiAgentSdkChat', 'Antigravity Chat', column || vscode.ViewColumn.One, { enableScripts: true, retainContextWhenHidden: true });
        return new ChatPanel(panel, extensionUri, diffProvider, planProvider, historyProvider, activeCommentThreads, commentController);
    }
    getCurrentThreadId() { return this._currentThreadId; }
    _clearComments() {
        for (const thread of this.activeCommentThreads) {
            thread.dispose();
        }
        this.activeCommentThreads.length = 0;
    }
    startNewChat() {
        this._currentThreadId = null;
        this.diffProvider.clear();
        this._clearComments();
        this._panel.webview.postMessage({ type: 'loadThread', messages: [] });
    }
    async loadThread(threadId, title) {
        this._currentThreadId = threadId;
        this.diffProvider.clear();
        this._clearComments();
        this._panel.title = title;
        try {
            const res = await fetch(`${API_URL}/${threadId}`);
            const messages = await res.json();
            this._panel.webview.postMessage({ type: 'loadThread', messages });
        }
        catch (e) {
            vscode.window.showErrorMessage("Failed to load thread.");
        }
    }
    _sendToBackend(prompt, payload) {
        if (!this.ws || this.ws.readyState !== ws_1.default.OPEN) {
            this.ws = new ws_1.default('ws://127.0.0.1:8000/ws/run');
            this.ws.on('open', () => this._sendPayload(prompt, payload));
            this.ws.on('message', (msg) => this._handleMessage(msg));
            this.ws.on('error', () => {
                this._panel.webview.postMessage({ type: 'error', value: 'Backend disconnected.' });
            });
            this.ws.on('close', () => {
                this._panel.webview.postMessage({ type: 'error', value: 'Backend disconnected.' });
            });
        }
        else {
            this._sendPayload(prompt, payload);
        }
    }
    _sendPayload(prompt, payload) {
        this.ws.send(JSON.stringify({
            prompt,
            thread_id: this._currentThreadId,
            model: payload.model,
            priority_targets: priorityTargets,
            attached_files: payload.attached_files.map((f) => f.path) // only backend needs paths
        }));
        // Clear intentional context after sending
        priorityTargets = [];
        notifyPriorityTargetsChange();
    }
    sendPriorityTargets(targets) {
        this._panel.webview.postMessage({ type: 'updatePriorityTargets', targets });
    }
    _handleMessage(message) {
        try {
            const data = JSON.parse(message);
            // Capture thread_id immediately if this is a new chat
            if (data.thread_id && !this._currentThreadId) {
                this._currentThreadId = data.thread_id;
                this.historyProvider.refresh();
            }
            if (data.type === 'diff') {
                const originalUri = vscode.Uri.parse(`agent-diff:${data.file}-original`);
                const proposedUri = vscode.Uri.parse(`agent-diff:${data.file}-proposed`);
                this.diffProvider.update(originalUri, data.original || '');
                this.diffProvider.update(proposedUri, data.newCode || '');
                vscode.commands.executeCommand('vscode.diff', originalUri, proposedUri, `Proposed Change: ${data.file}`);
            }
            else if (data.type === 'reply') {
                this._panel.webview.postMessage(data);
            }
            else if (data.type === 'plan_review') {
                const uri = vscode.Uri.parse('agent-plan:Proposed_Plan.md');
                this.planProvider.update(data.value);
                vscode.workspace.openTextDocument(uri).then(doc => {
                    vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true });
                });
                this._panel.webview.postMessage({ type: 'plan_review_ui' });
            }
            else if (data.type === 'progress') {
                this._panel.webview.postMessage(data);
            }
            else {
                this._panel.webview.postMessage(data);
            }
        }
        catch (e) { }
    }
    dispose() {
        if (this.ws)
            this.ws.close();
        while (this._disposables.length) {
            const x = this._disposables.pop();
            if (x)
                x.dispose();
        }
    }
    _getHtmlForWebview(webview, extensionUri) {
        return `<!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline' https://cdn.jsdelivr.net; connect-src http://127.0.0.1:8000 ws://127.0.0.1:8000;">
            <title>Multi-Agent SDK</title>
            <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
            <style>
                body {
                    font-family: var(--vscode-font-family);
                    padding: 0; margin: 0;
                    color: var(--vscode-editor-foreground);
                    background-color: var(--vscode-editor-background);
                    display: flex; flex-direction: column; height: 100vh;
                }
                .header-controls {
                    display: flex; gap: 8px; padding: 15px;
                    background: var(--vscode-editorWidget-background);
                    border-bottom: 1px solid var(--vscode-widget-border);
                }
                select, button {
                    background: var(--vscode-dropdown-background); color: var(--vscode-dropdown-foreground);
                    border: 1px solid var(--vscode-dropdown-border); padding: 6px 10px; border-radius: 4px;
                }
                }
                button { background: var(--vscode-button-background); color: var(--vscode-button-foreground); border: none; cursor: pointer; font-weight: 600; }
                button:hover { background: var(--vscode-button-hoverBackground); }
                #abort-btn { background: #d32f2f; color: white; display: none; }
                #abort-btn:hover { background: #b71c1c; }
                
                .chat-container {
                    flex-grow: 1; overflow-y: auto; padding: 20px 10%;
                    display: flex; flex-direction: column; gap: 16px;
                }
                .message {
                    padding: 14px 18px; border-radius: 8px; max-width: 80%;
                    word-wrap: break-word; line-height: 1.6; font-size: 14px;
                }
                .user-msg {
                    align-self: flex-end; background-color: var(--vscode-editorWidget-border);
                    border: 1px solid var(--vscode-widget-border);
                }
                .agent-msg { align-self: flex-start; }
                
                .msg-attachments {
                    display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px;
                }
                .attachment-pill {
                    background: var(--vscode-badge-background); color: var(--vscode-badge-foreground);
                    padding: 2px 8px; border-radius: 12px; font-size: 11px; display: inline-flex; align-items: center; gap: 4px;
                }
                .attachment-pill.removable span { cursor: pointer; font-weight: bold; margin-left: 4px; }
                
                .input-area {
                    padding: 20px 10%; border-top: 1px solid var(--vscode-widget-border);
                    background: var(--vscode-editor-background); display: flex; flex-direction: column; gap: 12px;
                }
                textarea {
                    width: 100%; min-height: 80px; background: var(--vscode-input-background); color: var(--vscode-input-foreground);
                    border: 1px solid var(--vscode-input-border); padding: 12px; resize: vertical; border-radius: 6px; box-sizing: border-box; font-family: inherit;
                }
                .status-text { font-size: 12px; color: var(--vscode-descriptionForeground); text-align: center; font-style: italic; }
                pre { background: var(--vscode-textCodeBlock-background); padding: 12px; border-radius: 6px; overflow-x: auto; }
                code { font-family: var(--vscode-editor-font-family); }
            </style>
        </head>
        <body>
            <div class="header-controls">
                <select id="model-select">
                    <option value="openrouter/free">Model: OpenRouter (Cloud)</option>
                    <option value="ollama/qwen2.5-coder:7b">Model: Ollama (qwen2.5-coder:7b)</option>
                    <option value="ollama/llama3:8b">Model: Ollama (llama3:8b)</option>
                </select>
                <button id="attach-btn">📎 Attach Files</button>
                <button id="clear-priority-btn">🚫 Clear Priority</button>
            </div>
            
            <div class="chat-container" id="chat">
                <div class="message agent-msg"><strong>Architect:</strong><br>Ready!</div>
            </div>
            <div id="progress-container" class="status-text" style="margin-bottom: 10px;"></div>
            <div class="status-text" id="status"></div>
            
            <div class="input-area">
                <div id="priority-targets-view" class="msg-attachments"></div>
                <div id="staging-attachments" class="msg-attachments"></div>
                <textarea id="prompt" placeholder="Ask the agent..."></textarea>
                <div style="display: flex; gap: 8px;">
                    <button id="send-btn" style="flex: 1;">Send to Architect</button>
                    <button id="approve-plan-btn" style="flex: 1; display: none; background: #10b981; color: white;">Approve Plan</button>
                    <button id="abort-btn">Abort</button>
                </div>
            </div>
            
            <script>
                const vscode = acquireVsCodeApi();
                const chat = document.getElementById('chat');
                const status = document.getElementById('status');
                const promptInput = document.getElementById('prompt');
                const stagingView = document.getElementById('staging-attachments');
                
                let stagedFiles = [];
                let priorityTargets = [];

                function renderStagedFiles() {
                    stagingView.innerHTML = '';
                    stagedFiles.forEach((file, idx) => {
                        const pill = document.createElement('div');
                        pill.className = 'attachment-pill removable';
                        pill.innerHTML = \`📄 \${file.name} <span>✕</span>\`;
                        pill.querySelector('span').addEventListener('click', () => {
                            stagedFiles.splice(idx, 1);
                            renderStagedFiles();
                        });
                        stagingView.appendChild(pill);
                    });
                }
                
                function renderPriorityTargets() {
                    const ptView = document.getElementById('priority-targets-view');
                    ptView.innerHTML = '';
                    priorityTargets.forEach((target, idx) => {
                        const pill = document.createElement('div');
                        pill.className = 'attachment-pill removable';
                        pill.style.background = '#d97706'; // Distinct orange color for priority
                        
                        let name = target.type === 'file' ? target.value.split('/').pop().split('\\\\').pop() : 'Selection: ' + target.value.split('(')[0].replace('File: ', '').split('/').pop().split('\\\\').pop().trim();
                        pill.innerHTML = \`🎯 \${name} <span>✕</span>\`;
                        
                        pill.querySelector('span').addEventListener('click', () => {
                            vscode.postMessage({ type: 'removePriorityTarget', index: idx });
                        });
                        ptView.appendChild(pill);
                    });
                }

                function renderHistoricalAttachments(files) {
                    if (!files || files.length === 0) return '';
                    let html = '<div class="msg-attachments">';
                    // If files was just an array of paths in older messages, extract basename
                    files.forEach(f => {
                        const name = typeof f === 'string' ? f.split('/').pop().split('\\\\').pop() : f.name;
                        html += \`<div class="attachment-pill">📄 \${name}</div>\`;
                    });
                    html += '</div>';
                    return html;
                }

                function appendMessage(role, text, attachments = []) {
                    if (!text && attachments.length === 0) return;
                    const msgDiv = document.createElement('div');
                    msgDiv.className = 'message ' + (role === 'user' ? 'user-msg' : 'agent-msg');
                    
                    let innerHTML = '';
                    if (role === 'user') {
                        innerHTML += renderHistoricalAttachments(attachments);
                        innerHTML += \`<div>\${text.replace(/</g, "&lt;").replace(/>/g, "&gt;")}</div>\`;
                    } else {
                        innerHTML += '<strong>Architect:</strong><br>' + marked.parse(text);
                    }
                    
                    msgDiv.innerHTML = innerHTML;
                    chat.appendChild(msgDiv);
                    chat.scrollTop = chat.scrollHeight;
                }

                document.getElementById('attach-btn').addEventListener('click', () => vscode.postMessage({ type: 'attachFile' }));
                document.getElementById('clear-priority-btn').addEventListener('click', () => vscode.postMessage({ type: 'clearPriorityTargets' }));

                let isReviewingPlan = false;
                const progressContainer = document.getElementById('progress-container');
                const approveBtn = document.getElementById('approve-plan-btn');

                document.getElementById('send-btn').addEventListener('click', () => {
                    const text = promptInput.value.trim();
                    if (isReviewingPlan && text) {
                        vscode.postMessage({ type: 'planFeedback', status: 'FEEDBACK', value: text });
                        appendMessage('user', text);
                        promptInput.value = '';
                        status.textContent = 'Refining plan...';
                    } else if (!isReviewingPlan && (text || stagedFiles.length > 0)) {
                        appendMessage('user', text, stagedFiles);
                        status.textContent = 'Connecting...';
                        document.getElementById('abort-btn').style.display = 'block';
                        document.getElementById('send-btn').style.display = 'none';
                        
                        const payload = {
                            model: document.getElementById('model-select').value,
                            attached_files: stagedFiles
                        };

                        vscode.postMessage({ type: 'sendPrompt', value: text, payload });
                        promptInput.value = '';
                        stagedFiles = [];
                        renderStagedFiles();
                    }
                });

                approveBtn.addEventListener('click', () => {
                    isReviewingPlan = false;
                    approveBtn.style.display = 'none';
                    document.getElementById('send-btn').style.display = 'none';
                    document.getElementById('abort-btn').style.display = 'block';
                    status.textContent = 'Executing approved plan...';
                    vscode.postMessage({ type: 'planFeedback', status: 'APPROVED' });
                });

                document.getElementById('abort-btn').addEventListener('click', () => {
                    vscode.postMessage({ type: 'abort' });
                });

                window.addEventListener('message', event => {
                    const data = event.data;
                    switch (data.type) {
                        case 'loadThread':
                            chat.innerHTML = '';
                            if (data.messages.length === 0) {
                                chat.innerHTML = '<div class="message agent-msg"><strong>Architect:</strong><br>New chat started!</div>';
                            }
                            data.messages.forEach(m => {
                                if (m.role === 'user' || m.role === 'assistant') {
                                    appendMessage(m.role, m.content, m.attached_files || []);
                                }
                            });
                            break;
                        case 'status':
                            status.textContent = data.value;
                            break;
                        case 'progress':
                            progressContainer.innerHTML = \`<i>\${data.value}</i>\`;
                            break;
                        case 'plan_review_ui':
                            status.textContent = 'Plan generated. You can highlight text to leave comments, or provide feedback below.';
                            document.getElementById('abort-btn').style.display = 'none';
                            document.getElementById('send-btn').style.display = 'block';
                            approveBtn.style.display = 'block';
                            isReviewingPlan = true;
                            progressContainer.innerHTML = '';
                            break;
                        case 'reply':
                            status.textContent = '';
                            progressContainer.innerHTML = '';
                            isReviewingPlan = false;
                            approveBtn.style.display = 'none';
                            document.getElementById('abort-btn').style.display = 'none';
                            document.getElementById('send-btn').style.display = 'block';
                            appendMessage('assistant', data.value);
                            break;
                        case 'updatePriorityTargets':
                            priorityTargets = data.targets;
                            renderPriorityTargets();
                            break;
                        case 'filesAttached':
                            stagedFiles.push(...data.files);
                            renderStagedFiles();
                            break;
                        case 'error':
                            status.textContent = '';
                            progressContainer.innerHTML = '';
                            isReviewingPlan = false;
                            approveBtn.style.display = 'none';
                            document.getElementById('abort-btn').style.display = 'none';
                            document.getElementById('send-btn').style.display = 'block';
                            const errDiv = document.createElement('div');
                            errDiv.className = 'status-text';
                            errDiv.style.color = 'red';
                            errDiv.textContent = data.value;
                            chat.appendChild(errDiv);
                            break;
                    }
                });
            </script>
        </body>
        </html>`;
    }
}
class AgentDiffProvider {
    onDidChangeEmitter = new vscode.EventEmitter();
    onDidChange = this.onDidChangeEmitter.event;
    _documents = new Map();
    provideTextDocumentContent(uri) { return this._documents.get(uri.path) || ''; }
    update(uri, content) { this._documents.set(uri.path, content); this.onDidChangeEmitter.fire(uri); }
    clear() { this._documents.clear(); }
}
class AgentPlanProvider {
    onDidChangeEmitter = new vscode.EventEmitter();
    onDidChange = this.onDidChangeEmitter.event;
    content = '';
    provideTextDocumentContent(uri) { return this.content; }
    update(content) { this.content = content; this.onDidChangeEmitter.fire(vscode.Uri.parse('agent-plan:Proposed_Plan.md')); }
}
let commentId = 1;
class PlanComment {
    body;
    mode;
    author;
    parent;
    contextValue;
    id;
    label;
    savedBody;
    constructor(body, mode, author, parent, contextValue) {
        this.body = body;
        this.mode = mode;
        this.author = author;
        this.parent = parent;
        this.contextValue = contextValue;
        this.id = ++commentId;
        this.savedBody = this.body;
        this.label = 'User';
    }
}
function deactivate() { }
//# sourceMappingURL=extension.js.map