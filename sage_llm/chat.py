"""
Sage LLM Chat UI — local web interface that auto-discovers running LLM tasks.

Queries the Sage Server for RUNNING tasks whose project name contains
"llamacpp", resolves each task's node to an IP, and builds a model dropdown
from whatever is live. Refreshes on every page load and every /api/models
call, so deploying or cancelling a model shows up without a chat.py restart.

Usage:
    python chat.py
    Open http://localhost:8090
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import HTTPServer, SimpleHTTPRequestHandler

SAGE_SERVER_URL = os.environ.get("SAGE_SERVER_URL", "http://127.0.0.1:54321")
RESEARCH_AGENT_URL = os.environ.get("RESEARCH_AGENT_URL", "")  # auto-discover if empty
DISCOVERY_CACHE_SECONDS = 10


def _today() -> str:
    from datetime import date
    return date.today().isoformat()


PERSONALITIES = {
    "default": {
        "label": "Balanced",
        "prompt": "Answer clearly, accurately, and directly.",
    },
    "concise": {
        "label": "Concise",
        "prompt": (
            "Prefer short answers. Lead with the result, keep caveats specific, "
            "and avoid filler."
        ),
    },
    "technical": {
        "label": "Technical",
        "prompt": (
            "Use precise engineering language. Include assumptions, commands, and "
            "tradeoffs when they materially affect the answer."
        ),
    },
    "exploratory": {
        "label": "Exploratory",
        "prompt": (
            "Help explore options before converging. Surface unknowns and suggest "
            "concrete ways to verify them."
        ),
    },
}

BASE_SYSTEM_PROMPT = (
    "Today's date is {date}.\n\n"
    "Response style: {personality}\n\n"
    "You are running on a local Sage compute cluster as a llama.cpp model, not a cloud API. "
    "You have no internet access unless the "
    "user enables Research mode, which gives you access to web search, Wikipedia, and "
    "URL fetching tools via a research agent.\n\n"
    "Guidelines:\n"
    "- Avoid filler phrases and generic AI pleasantries.\n"
    "- When you don't know something, say so rather than guessing.\n"
    "- Format responses with markdown when it helps readability.\n"
    "- For code, always specify the language in fenced code blocks.\n"
    "- You can reason through problems step by step when the question is complex.\n"
    "- If the user asks about current events and Research mode is off, remind them "
    "they can enable it for up-to-date information."
)


def build_system_prompt(personality_key: str = "default") -> str:
    persona = PERSONALITIES.get(personality_key, PERSONALITIES["default"])
    return BASE_SYSTEM_PROMPT.format(date=_today(), personality=persona["prompt"])

_cache = {"models": {}, "ts": 0.0}


def _hf_get(url: str, timeout: int = 5) -> object:
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def discover_models(force: bool = False) -> dict:
    """Query Sage for RUNNING llamacpp tasks and build {key: {url, label}} dict."""
    now = time.time()
    if not force and (now - _cache["ts"]) < DISCOVERY_CACHE_SECONDS and _cache["models"]:
        return _cache["models"]

    try:
        tasks_resp = _hf_get(f"{SAGE_SERVER_URL}/tasks?status=RUNNING&limit=100")
        tasks = tasks_resp.get("data", []) if isinstance(tasks_resp, dict) else tasks_resp

        hosts_resp = _hf_get(f"{SAGE_SERVER_URL}/hosts")
        hosts = hosts_resp.get("data", []) if isinstance(hosts_resp, dict) else hosts_resp
    except Exception as e:
        print(f"[chat] Discovery failed: {e}")
        return _cache["models"]  # stale fallback

    # Build worker_id -> (hostname, ip) lookup
    node_lookup = {}
    for h in hosts:
        wid = h.get("worker_id")
        if wid:
            node_lookup[wid] = {
                "hostname": h.get("hostname", "unknown"),
                "ip": h.get("ip_address", ""),
            }

    models = {}
    seen_keys = set()
    # Fallback list: tasks where sage doesn't yet know ready state
    # (either pre-healthcheck-feature deploys or still warming up).
    needs_probe = []

    for t in tasks:
        project = t.get("project_name", "")
        if "llamacpp" not in project:
            continue

        # Double-check status — API filter may include transitioning tasks
        if t.get("status", "").upper() != "RUNNING":
            continue

        node_id = t.get("assigned_node_id")
        if not node_id or node_id not in node_lookup:
            continue
        node = node_lookup[node_id]

        ports = t.get("ports") or []
        if isinstance(ports, str):
            try:
                ports = json.loads(ports)
            except Exception:
                ports = []
        if not ports:
            continue
        port_entry = ports[0]
        if isinstance(port_entry, dict):
            port = port_entry.get("host", 8080)
        else:
            port = int(port_entry)

        # Deduplicate by (node, port) — only one process can bind a host port
        dedupe_key = f"{node_id}-{port}"
        if dedupe_key in seen_keys:
            continue
        seen_keys.add(dedupe_key)

        key_base = project.replace("-llamacpp", "")
        name = key_base.replace("-", " ").title()
        label = f"{name} ({node['hostname']}:{port})"
        key = f"{key_base}:{node['hostname']}:{port}"
        info = {
            "url": f"http://{node['ip']}:{port}",
            "label": label,
            "project": project,
            "node": node["hostname"],
            "port": port,
        }

        # Sage now tracks `ready` via sagent's health probe of the task's
        # health_endpoint. Trust that if it's set; otherwise probe ourselves
        # (covers legacy tasks deployed before the health_endpoint feature).
        ready = t.get("ready")
        if ready is True:
            models[key] = info
        elif ready is False:
            continue  # sagent says it's down — skip
        else:
            needs_probe.append((key, info))

    if needs_probe:
        import concurrent.futures

        def _probe(item):
            k, i = item
            try:
                urllib.request.urlopen(f"{i['url']}/health", timeout=1.5).read()
                return k, i
            except Exception:
                return k, None

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
            for k, i in ex.map(_probe, needs_probe):
                if i is not None:
                    models[k] = i

    _cache["models"] = models
    _cache["ts"] = now
    print(f"[chat] Discovered {len(models)} ready LLM task(s)")
    for k, v in models.items():
        print(f"  - {k}: {v['url']}")
    return models


def get_models() -> dict:
    return discover_models()


_research_cache = {"url": "", "ts": 0.0}


def discover_research_agent() -> str:
    """Find the research-agent URL by looking for its RUNNING task in sage."""
    if RESEARCH_AGENT_URL:
        return RESEARCH_AGENT_URL
    now = time.time()
    if (now - _research_cache["ts"]) < DISCOVERY_CACHE_SECONDS and _research_cache["url"]:
        return _research_cache["url"]

    try:
        tasks_resp = _hf_get(f"{SAGE_SERVER_URL}/tasks?status=RUNNING&limit=100")
        tasks = tasks_resp.get("data", []) if isinstance(tasks_resp, dict) else tasks_resp
        hosts_resp = _hf_get(f"{SAGE_SERVER_URL}/hosts")
        hosts = hosts_resp.get("data", []) if isinstance(hosts_resp, dict) else hosts_resp
    except Exception:
        return _research_cache["url"]

    node_ips = {h["worker_id"]: h.get("ip_address", "") for h in hosts if h.get("worker_id")}
    for t in tasks:
        if "research-agent" not in t.get("project_name", ""):
            continue
        node_id = t.get("assigned_node_id")
        if not node_id or node_id not in node_ips:
            continue
        ports = t.get("ports") or []
        if isinstance(ports, str):
            try:
                ports = json.loads(ports)
            except Exception:
                continue
        if not ports:
            continue
        port_entry = ports[0]
        port = port_entry.get("host", 8899) if isinstance(port_entry, dict) else int(port_entry)
        url = f"http://{node_ips[node_id]}:{port}"
        _research_cache["url"] = url
        _research_cache["ts"] = now
        return url
    return ""

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sage LLM Chat</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
    background: #0a0a0a;
    color: #e0e0e0;
    height: 100vh;
    display: flex;
    flex-direction: column;
}
header {
    padding: 12px 20px;
    background: #141414;
    border-bottom: 1px solid #2a2a2a;
    display: flex;
    align-items: center;
    gap: 16px;
}
header h1 {
    font-size: 16px;
    font-weight: 600;
    color: #fff;
}
select {
    background: #1e1e1e;
    color: #e0e0e0;
    border: 1px solid #333;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 13px;
    cursor: pointer;
}
select:hover { border-color: #555; }
#refresh {
    background: #1e1e1e;
    color: #e0e0e0;
    border: 1px solid #333;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 14px;
    cursor: pointer;
}
#refresh:hover { border-color: #555; color: #fff; }
.mode {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: #9ca3af;
    cursor: pointer;
    user-select: none;
}
.mode input { cursor: pointer; }
.tool-step {
    font-size: 12px;
    color: #7cacf8;
    background: #0f1a2f;
    border-left: 2px solid #2563eb;
    padding: 6px 10px;
    margin: 4px 0;
    border-radius: 0 4px 4px 0;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    white-space: pre-wrap;
    word-break: break-word;
}
.tool-step.result { color: #8bc78b; border-left-color: #16a34a; background: #0f1f13; }
#status {
    margin-left: auto;
    font-size: 12px;
    color: #666;
}
#chat {
    flex: 1;
    overflow-y: auto;
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 16px;
}
.msg {
    max-width: 720px;
    width: 100%;
    margin: 0 auto;
    display: flex;
    gap: 12px;
}
.msg-role {
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    min-width: 48px;
    padding-top: 2px;
}
.msg-role.user { color: #7cacf8; }
.msg-role.assistant { color: #8bc78b; }
.msg-content {
    flex: 1;
    line-height: 1.6;
    white-space: pre-wrap;
    word-wrap: break-word;
}
.msg-content strong { color: #fff; font-weight: 600; }
.msg-content em { color: #d0d0d0; }
.msg-content code {
    background: #1a1a2e;
    padding: 1px 5px;
    border-radius: 3px;
    font-size: 13px;
    color: #f0a0ff;
}
.msg-content pre {
    background: #111;
    padding: 12px;
    border-radius: 6px;
    overflow-x: auto;
    margin: 8px 0;
}
.msg-meta {
    font-size: 11px;
    color: #555;
    margin-top: 4px;
}
.thinking {
    color: #888;
    font-style: italic;
}
#input-area {
    padding: 16px 20px;
    background: #141414;
    border-top: 1px solid #2a2a2a;
}
#input-wrap {
    max-width: 720px;
    margin: 0 auto;
    display: flex;
    gap: 10px;
}
#input {
    flex: 1;
    background: #1e1e1e;
    color: #e0e0e0;
    border: 1px solid #333;
    border-radius: 8px;
    padding: 10px 14px;
    font-size: 14px;
    font-family: inherit;
    resize: none;
    min-height: 44px;
    max-height: 200px;
}
#input:focus { outline: none; border-color: #555; }
#send {
    background: #2563eb;
    color: #fff;
    border: none;
    border-radius: 8px;
    padding: 10px 20px;
    font-size: 14px;
    cursor: pointer;
    font-weight: 500;
}
#send:hover { background: #1d4ed8; }
#send:disabled { background: #333; color: #666; cursor: not-allowed; }
</style>
</head>
<body>
<header>
    <h1>Sage LLM Chat</h1>
    <select id="model"><option>Discovering…</option></select>
    <select id="personality">PERSONALITY_OPTIONS</select>
    <label class="mode"><input type="checkbox" id="research"> Research</label>
    <button id="refresh" onclick="refreshModels()" title="Re-query Sage for running LLM tasks">↻</button>
    <span id="status"></span>
</header>
<div id="chat"></div>
<div id="input-area">
    <div id="input-wrap">
        <textarea id="input" rows="1" placeholder="Send a message..." autofocus></textarea>
        <button id="send" onclick="send()">Send</button>
    </div>
</div>
<script>
const chat = document.getElementById('chat');
const input = document.getElementById('input');
const sendBtn = document.getElementById('send');
const status = document.getElementById('status');
let history = [];

input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});
input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 200) + 'px';
});

function getAssistantLabel() {
    const sel = document.getElementById('personality');
    if (sel.value === 'default') return 'assistant';
    return sel.options[sel.selectedIndex].textContent.split(' (')[0];
}

function addMsg(role, content, meta) {
    const div = document.createElement('div');
    div.className = 'msg';
    const label = role === 'assistant' ? getAssistantLabel() : role;
    div.innerHTML = `
        <div class="msg-role ${role}">${label}</div>
        <div style="flex:1">
            <div class="msg-content">${renderMd(content)}</div>
            <div class="msg-meta">${meta || ''}</div>
        </div>`;
    chat.appendChild(div);
    chat.scrollTop = chat.scrollHeight;
    return div;
}

function escHtml(s) {
    return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// Minimal markdown renderer: escapes first, then applies inline formatting.
// Handles: fenced code blocks, inline code, bold, italic. Extend as needed.
// NOTE: this function is a Python raw-style string — backslashes in the
// regexes must be doubled so Python doesn't interpret them before the
// browser sees them.
function renderMd(s) {
    if (s == null) return '';
    // Extract fenced code blocks first with placeholders so their content
    // isn't touched by the other rules.
    const blocks = [];
    s = s.replace(/```(\\w+)?\\n?([\\s\\S]*?)```/g, function(_, lang, code) {
        const idx = blocks.length;
        blocks.push('<pre><code>' + escHtml(code.replace(/\\n$/, '')) + '</code></pre>');
        return '\\u0000BLOCK' + idx + '\\u0000';
    });

    // Escape HTML in the remainder
    s = escHtml(s);

    // Inline code: `foo`
    s = s.replace(/`([^`\\n]+)`/g, '<code>$1</code>');

    // Bold: **foo** or __foo__
    s = s.replace(/\\*\\*([^\\s*][^*]*?)\\*\\*/g, '<strong>$1</strong>');
    s = s.replace(/__([^\\s_][^_]*?)__/g, '<strong>$1</strong>');

    // Italic: *foo* or _foo_ (avoid matching inside words)
    s = s.replace(/(^|[^*])\\*([^\\s*][^*\\n]*?)\\*(?!\\*)/g, '$1<em>$2</em>');
    s = s.replace(/(^|[^_\\w])_([^\\s_][^_\\n]*?)_(?!\\w)/g, '$1<em>$2</em>');

    // Restore code blocks
    s = s.replace(/\\u0000BLOCK(\\d+)\\u0000/g, function(_, i) {
        return blocks[parseInt(i, 10)];
    });

    return s;
}

async function send() {
    const text = input.value.trim();
    if (!text) return;

    input.value = '';
    input.style.height = 'auto';
    sendBtn.disabled = true;

    addMsg('user', text);
    history.push({role: 'user', content: text});

    const research = document.getElementById('research').checked;
    const thinkDiv = addMsg('assistant', research ? 'Researching...' : 'Thinking...', '');
    thinkDiv.querySelector('.msg-content').className = 'msg-content thinking';
    const contentEl = thinkDiv.querySelector('.msg-content');

    const model = document.getElementById('model').value;
    const personality = document.getElementById('personality').value;
    const t0 = Date.now();

    try {
        const endpoint = research ? '/api/research' : '/api/chat';
        const resp = await fetch(endpoint, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({model, personality, messages: history, max_tokens: 1024, temperature: 0.3})
        });
        const data = await resp.json();

        if (data.error) throw new Error(data.error);

        let reply, metaText;
        if (research) {
            reply = data.answer;
            const elapsed = ((Date.now() - t0) / 1000).toFixed(1);
            metaText = `${model} | ${data.iterations} iteration(s) | ${elapsed}s`;

            // Render tool steps as separate blocks before the final answer
            contentEl.className = 'msg-content';
            contentEl.innerHTML = '';
            for (const step of (data.steps || [])) {
                if (step.role === 'tool') {
                    const div = document.createElement('div');
                    div.className = 'tool-step result';
                    div.textContent = `[${step.name}] ${step.content}`;
                    contentEl.appendChild(div);
                } else if (step.role === 'assistant' && /TOOL\\s*:/.test(step.content)) {
                    const m = step.content.match(/TOOL\\s*:\\s*(\\w+)\\s*(\\{.*\\})/);
                    if (m) {
                        const div = document.createElement('div');
                        div.className = 'tool-step';
                        div.textContent = `→ ${m[1]}(${m[2]})`;
                        contentEl.appendChild(div);
                    }
                }
            }
            const answerDiv = document.createElement('div');
            answerDiv.innerHTML = renderMd(reply);
            answerDiv.style.marginTop = '8px';
            contentEl.appendChild(answerDiv);
        } else {
            reply = data.choices[0].message.content;
            const elapsed = ((Date.now() - t0) / 1000).toFixed(1);
            const tokens = data.usage || {};
            metaText = `${data.model} | ${tokens.completion_tokens || '?'} tokens | ${elapsed}s`;
            contentEl.className = 'msg-content';
            contentEl.innerHTML = renderMd(reply);
        }

        history.push({role: 'assistant', content: reply});
        thinkDiv.querySelector('.msg-meta').textContent = metaText;
        chat.scrollTop = chat.scrollHeight;
    } catch(e) {
        contentEl.className = 'msg-content';
        contentEl.textContent = 'Error: ' + e.message;
        contentEl.style.color = '#f87171';
    }
    sendBtn.disabled = false;
    input.focus();
}

async function refreshModels() {
    const resp = await fetch('/api/models');
    const data = await resp.json();
    const sel = document.getElementById('model');
    const prev = sel.value;
    sel.innerHTML = '';
    if (!data.models || data.models.length === 0) {
        const opt = document.createElement('option');
        opt.textContent = 'No LLMs running';
        opt.value = '';
        sel.appendChild(opt);
        status.textContent = 'No models discovered';
        status.style.color = '#f87171';
        return;
    }
    for (const m of data.models) {
        const opt = document.createElement('option');
        opt.value = m.key;
        opt.textContent = m.label;
        sel.appendChild(opt);
    }
    if (prev && data.models.find(m => m.key === prev)) sel.value = prev;
    checkHealth();
}

async function checkHealth() {
    const model = document.getElementById('model').value;
    if (!model) return;
    try {
        const r = await fetch('/api/health?model=' + encodeURIComponent(model));
        const d = await r.json();
        status.textContent = d.ready ? 'Connected' : 'Model loading...';
        status.style.color = d.ready ? '#4ade80' : '#facc15';
    } catch(e) {
        status.textContent = 'Offline';
        status.style.color = '#f87171';
    }
}

document.getElementById('model').addEventListener('change', checkHealth);
document.getElementById('personality').addEventListener('change', () => {
    history = [];
    chat.innerHTML = '';
});
refreshModels();
setInterval(refreshModels, 15000);
</script>
</body>
</html>"""


class ChatHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            # Build personality <option> tags server-side (static list)
            p_opts = "\n".join(
                f'<option value="{k}"{"selected" if k == "default" else ""}>{v["label"]}</option>'
                for k, v in PERSONALITIES.items()
            )
            page = HTML.replace("MODEL_OPTIONS", "").replace("PERSONALITY_OPTIONS", p_opts)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page.encode())
        elif self.path == "/api/models" or self.path.startswith("/api/models?"):
            force = "refresh" in self.path
            models = discover_models(force=force)
            payload = {
                "models": [
                    {"key": k, "label": v["label"], "url": v["url"]}
                    for k, v in sorted(models.items())
                ]
            }
            self._json(200, payload)
        elif self.path.startswith("/api/health"):
            models = get_models()
            model_key = urllib.parse.unquote(self.path.split("model=")[-1]) if "model=" in self.path else ""
            info = models.get(model_key)
            if not info:
                self._json(503, {"ready": False, "error": "model not found"})
                return
            try:
                req = urllib.request.Request(f"{info['url']}/health", method="GET")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read())
                self._json(200, data)
            except Exception as e:
                self._json(503, {"ready": False, "error": str(e)})
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path in ("/api/chat", "/api/research"):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))

            models = get_models()
            if not models:
                self._json(503, {"error": "No LLM tasks running in Sage cluster"})
                return

            model_key = body.pop("model", "")
            personality_key = body.pop("personality", "default")
            info = models.get(model_key)
            if not info:
                info = next(iter(models.values()))
            url = f"{info['url']}/v1/chat/completions"

            # Build and inject system prompt
            system_prompt = build_system_prompt(personality_key)

            if self.path == "/api/research":
                # Proxy to the deployed research-agent Sage task. Auto-discover
                # its URL from sage's task list (or use RESEARCH_AGENT_URL env).
                try:
                    research_url = discover_research_agent()
                    if not research_url:
                        self._json(503, {"error": "research-agent task not found in sage cluster"})
                        return

                    messages = body.get("messages", [])
                    user_query = next(
                        (m["content"] for m in reversed(messages) if m.get("role") == "user"),
                        "",
                    )
                    if not user_query:
                        self._json(400, {"error": "no user query in messages"})
                        return

                    payload = json.dumps(
                        {
                            "query": user_query,
                            "model_url": f"{info['url']}/v1/chat/completions",
                            "max_iterations": 6,
                            "extra_system": system_prompt,
                        }
                    ).encode()
                    req = urllib.request.Request(
                        f"{research_url}/research",
                        data=payload,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=240) as resp:
                        self._json(200, json.loads(resp.read()))
                except Exception as e:
                    self._json(500, {"error": f"research agent failed: {e}"})
                return

            try:
                # Prepend system message to the conversation
                messages = body.get("messages", [])
                if not messages or messages[0].get("role") != "system":
                    messages.insert(0, {"role": "system", "content": system_prompt})
                else:
                    messages[0]["content"] = system_prompt
                body["messages"] = messages

                payload = json.dumps(body).encode()
                req = urllib.request.Request(
                    url, data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=120) as resp:
                    data = json.loads(resp.read())
                self._json(200, data)
            except Exception as e:
                self._json(500, {"error": str(e)})
        else:
            self.send_error(404)

    def _json(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, fmt, *args):
        print(f"[chat] {args[0]}")


if __name__ == "__main__":
    import urllib.parse  # ensure available for the handler

    port = 8090
    print(f"Sage LLM Chat UI: http://localhost:{port}")
    print(f"Discovering from Sage at: {SAGE_SERVER_URL}")
    discover_models(force=True)
    server = HTTPServer(("127.0.0.1", port), ChatHandler)
    server.serve_forever()
