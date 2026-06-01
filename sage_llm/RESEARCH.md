# Research Infrastructure

This document explains the research capability deployed on a Sage cluster: a
self-hosted meta-search engine, a Python toolset, an agentic loop wrapper, and
an HTTP service that makes all of it accessible to any Sage task.

---

## Architecture

```
┌──────────────────┐      ┌─────────────────────┐      ┌──────────────────┐
│  Any Sage task   │─────▶│   research-agent    │─────▶│     SearXNG      │
│  chat.py UI      │      │   (FastAPI, 8899)   │      │  (metasearch,    │
│  Local script    │      │                     │      │   port 8888)     │
└──────────────────┘      │   /search           │      └──────────────────┘
                          │   /wikipedia        │
                          │   /duckduckgo       │      ┌──────────────────┐
                          │   /fetch            │─────▶│  Wikipedia REST  │
                          │   /research  ───┐   │      │  DDG Instant API │
                          └─────────────────┼───┘      └──────────────────┘
                                            │
                                            ▼
                                 ┌──────────────────┐
                                 │  llama.cpp LLM   │
                                 │  (any model)     │
                                 │  Qwen / Mistral /│
                                 │  Gemma / ...     │
                                 └──────────────────┘
```

Four loosely-coupled services, each on its own Sage task. Services discover
each other via the sidecar shared state, so any component can be rescheduled
to a different node without breaking the others.

---

## Components

### 1. SearXNG — self-hosted meta-search

- **Task dir:** `sage-tasks/searxng/`
- **Default host:port:** `<node>:8888` (wherever Sage schedules it)
- **What it does:** Aggregates results from Google, Bing, DuckDuckGo, Wikipedia,
  Wikidata, GitHub, StackOverflow, and arXiv. Returns JSON via
  `/search?q=<query>&format=json`.
- **Why self-hosted:** Public SearXNG instances aggressively rate-limit JSON
  requests (429 within a few queries). Running our own gives us unlimited,
  deduplicated, diverse results.
- **Settings:** `settings.yml` enables `json` format, disables the rate limiter
  (internal network only), and locks down a curated engine list.
- **Health check:** `/healthz` (sage's `health_endpoint` probes it every 10s).

### 2. `research.py` — tool functions

- **Location:** `research.py` (root) and `sage-tasks/research-agent/research.py`
- **Dependencies:** Python stdlib only. No `pip install` needed.
- **Tools provided:**

| Function | Backend | Returns |
|----------|---------|---------|
| `web_search(query, num_results=5)` | SearXNG JSON API | list of `{title, url, snippet, engine}` |
| `wikipedia(topic, sentences=5)` | Wikipedia REST API | `{title, summary, url}` |
| `duckduckgo(query)` | DuckDuckGo Instant Answer API | `{heading, abstract, answer, definition, related, url}` |
| `fetch_url(url, max_chars=4000)` | HTTP + HTML strip | `{url, title, text, truncated}` |

- **Configuration:**
  - `SEARXNG_URL` env var (e.g. `http://<searxng-host>:8888` — point at the
    deployed task)
  - `USER_AGENT` env var (default `Sage-Research/1.0`)
  - Automatically falls back to public SearXNG instances if `SEARXNG_URL` is
    unset or unreachable.
- **Numeric args are coerced** from strings before use (handles the common
  case where LLMs pass `"5"` instead of `5`).
- **fetch_url follows 308 redirects** manually (urllib doesn't by default).

Run individual tools from the CLI for smoke testing:

```bash
python research.py wikipedia "Ada Lovelace"
python research.py web_search "latest ai news"
python research.py duckduckgo "python programming language"
python research.py fetch_url "https://example.com"
```

### 3. `agent.py` — dual-mode agent loop

- **Location:** `agent.py` (root) and `sage-tasks/research-agent/agent.py`
- **Signature:** `run_agent(endpoint, user_query, max_iterations=6, on_step=None, extra_system="", force_mode=None)`
- **Returns:** `{"answer": str, "steps": [...], "iterations": int, "mode": "native"|"text"}`

**Dual-mode explained:**

1. **Native mode** — Tries OpenAI-spec `tools` parameter first. Models like
   **Qwen 2.5**, **Mistral Nemo**, and **Llama 3.1+** return structured
   `tool_calls` in the response message. llama.cpp's server handles the
   schema translation automatically. Clean, reliable, standards-compliant.

2. **Text mode** — Fallback for models that don't understand `tool_calls`
   (older/smaller models like **Gemma 3 1B/4B**, **Llama 3.2 1B/3B**).
   Prompts the model to emit `TOOL: name {"arg": "value"}` lines, which
   the wrapper parses with regex and dispatches.

Auto-detection: if the model doesn't emit any `tool_calls` on the first
native attempt, `_run_native` returns `None` and `run_agent` transparently
retries with the text-pattern path. Force a specific mode with
`force_mode="native"` or `force_mode="text"` to skip detection.

**CLI usage:**

```bash
python agent.py http://<llm-host>:8080/v1/chat/completions "Who is the current CEO of OpenAI?"
```

Output shows each tool call as it happens, then the final synthesized answer
and which mode was used.

### 4. `research-agent` — HTTP service on Sage

- **Task dir:** `sage-tasks/research-agent/`
- **Default host:port:** `<node>:8899` (wherever Sage schedules it)
- **Framework:** FastAPI + uvicorn, runs on `sage-base:latest`
- **Resource request:** 2 cores, 5 GB RAM (adjust upward if you want to
  exclude very small nodes from scheduling)
- **Health check:** `GET /health` (returns `{status, tools, searxng}`)
- **Sidecar registration:** publishes to `state/research_agent_url` and
  sends a `research_agent_ready` pub/sub message on startup.

**Endpoints:**

| Method | Path | Body | Returns |
|--------|------|------|---------|
| GET | `/health` | — | liveness + metadata |
| GET | `/tools` | — | tool catalog |
| POST | `/search` | `{"query": str, "num_results": int}` | search results |
| POST | `/wikipedia` | `{"topic": str, "sentences": int}` | article summary |
| POST | `/duckduckgo` | `{"query": str}` | instant answer |
| POST | `/fetch` | `{"url": str, "max_chars": int}` | stripped text |
| POST | `/research` | `{"query": str, "model_url": str, "max_iterations": int, "extra_system": str}` | full agent loop |

---

## How Sage tasks use this

### Option A: Full agent loop (recommended for most use cases)

Hit the `/research` endpoint. The research-agent orchestrates the LLM call,
tool calls, and result synthesis. The calling task gets a final answer with
the full trace.

```python
import json
import os
import urllib.request


def sidecar_state(key: str) -> str | None:
    sidecar = os.environ.get("SAGE_SIDECAR_URL", "http://127.0.0.1:54323")
    try:
        r = urllib.request.urlopen(f"{sidecar}/state/{key}", timeout=3)
        return json.loads(r.read())["data"]["value"]
    except Exception:
        return None


def research(query: str, max_iterations: int = 4) -> dict:
    research_url = sidecar_state("research_agent_url") or "http://<research-host>:8899"
    llm_url = sidecar_state("llm_server_url") or "http://<llm-host>:8080"

    payload = json.dumps({
        "query": query,
        "model_url": f"{llm_url}/v1/chat/completions",
        "max_iterations": max_iterations,
    }).encode()

    req = urllib.request.Request(
        f"{research_url}/research",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read())


# Usage inside any Sage task that needs research
result = research("What is the current state of nuclear fusion research?")
print(result["answer"])
print(f"Used {result['iterations']} tool calls in {result['mode']} mode")

for step in result["steps"]:
    if step.get("role") == "tool":
        print(f"  [{step['name']}] {step['content'][:120]}...")
```

### Option B: Individual tools (faster, more deterministic)

When you know exactly what you need and don't want LLM-in-the-loop overhead,
call a specific tool directly. No LLM is invoked at all — these are pure
Python functions served over HTTP.

```python
def call_tool(tool: str, args: dict) -> dict:
    research_url = sidecar_state("research_agent_url") or "http://<research-host>:8899"
    req = urllib.request.Request(
        f"{research_url}/{tool}",
        data=json.dumps(args).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


# Just fetch Wikipedia — no LLM needed
facts = call_tool("wikipedia", {"topic": "photosynthesis"})
print(facts["summary"])

# Just search — no LLM synthesis
results = call_tool("search", {"query": "llama.cpp release notes", "num_results": 10})
for r in results["results"]:
    print(r["title"], "-", r["url"])
```

### Option C: Import `research.py` directly (in-process)

If your Sage task is Python and already has network access, you can skip the
HTTP hop and import the tools in-process. Just copy `research.py` into your
task dir (or ship it as a package). This is what the research-agent itself
does internally.

```python
import research

results = research.web_search("quantum computing 2026")
article = research.wikipedia("Shor's algorithm")
```

In that case set `SEARXNG_URL` to the deployed instance so it uses your
self-hosted search rather than public fallbacks.

---

## Discovery pattern reference

**Sidecar keys published by the research stack:**

| Key | Published by | Contents |
|-----|--------------|----------|
| `research_agent_url` | research-agent task on startup | `http://<node>:8899` |
| `llm_server_url` | Each llama.cpp task on startup (last one wins) | `http://<node>:8080` |

**Pub/sub channels:**

| Channel | Published by | Payload |
|---------|--------------|---------|
| `research_agent_ready` | research-agent task on startup | `{url, tools: [...]}` |
| `llm_ready` | Each llama.cpp task | `{url, model}` |

**Discovery code for any Sage task** (stdlib only, no dependencies):

```python
def sidecar_state(key: str, default: str | None = None) -> str | None:
    sidecar = os.environ.get("SAGE_SIDECAR_URL", "http://127.0.0.1:54323")
    try:
        r = urllib.request.urlopen(f"{sidecar}/state/{key}", timeout=3)
        return json.loads(r.read())["data"]["value"]
    except Exception:
        return default
```

---

## Deploying the stack

The stack assumes Sage is running and `sage build`/`sage deploy` work.

### 1. Deploy SearXNG

```bash
cd sage-tasks/searxng
sage build && sage deploy
```

Wait ~45s. Verify readiness with `sage task show <task_id>` — should show
`Readiness: ● ready` once the `/healthz` probe passes.

### 2. Deploy research-agent

```bash
cd sage-tasks/research-agent
sage build && sage deploy
```

The MANIFEST leaves `SEARXNG_URL` empty by default. Set it to your deployed
SearXNG (`http://<searxng-host>:8888`) if you want guaranteed routing instead
of relying on public fallbacks, or wire up sidecar discovery here too.

### 3. Deploy at least one LLM model

```bash
cd sage-tasks
make deploy          # interactive from GGUF_MODELS.md
# or: make search Q=qwen2.5-14b-instruct
```

Qwen 2.5 14B is recommended as the default research model — it supports
OpenAI-spec native tool calling, so the agent loop uses the clean path.

---

## Troubleshooting

**"All SearXNG instances failed"** — Check the task is running and
`http://<searxng-node>:8888/healthz` returns `OK`. Public fallbacks get
rate-limited quickly.

**Agent returns immediately without using tools** — Model doesn't understand
tool calling at all. Force `extra_system="You MUST use tools before answering."`
or pick a bigger model. Anything ≥ 7B typically works.

**`mode=native` but bad arguments** — Model passed strings where ints were
expected. All research.py functions already coerce numeric args, but if you
add new tools follow the same pattern.

**Research agent keeps landing on a node that's too small** — Bump
`resources.ram_gb` in the manifest above that node's total RAM to exclude it
from scheduling.

**Calling task can't reach the research-agent** — Verify sidecar
discovery works:

```bash
curl -s http://127.0.0.1:54323/state/research_agent_url
```

If that returns null, the research-agent may be on a different Sage server
than the calling task, or hasn't registered yet. Fall back to a hardcoded URL.
