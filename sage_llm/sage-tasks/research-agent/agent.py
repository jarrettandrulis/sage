"""
Research agent loop with dual-mode tool calling.

Wraps an OpenAI-compatible chat endpoint (like our llama.cpp servers). Tries
native OpenAI-style tool calling first (via the `tools` parameter); if the
model doesn't produce a `tool_calls` field after a few prompts, falls back
to a text-pattern ReAct loop that works with any model.

Native mode (Mistral Nemo, Qwen 2.5, Llama 3.1+): model returns structured
`tool_calls` in the response, we execute them and feed results back as
`role: tool` messages. Clean, OpenAI-spec compliant.

Fallback mode (Gemma, older/smaller models): model outputs `TOOL: name {json}`
lines, we parse them with regex, run the tool, and feed back as RESULT: lines.

Ships a research toolset by default (see research.py).

Usage as a library:
    from agent import run_agent
    result = run_agent("http://<llm-host>:8080/v1/chat/completions", "Who won...")
    # result = {"answer": str, "steps": [...], "iterations": int, "mode": "native"|"text"}

CLI:
    python agent.py "http://<llm-host>:8080/v1/chat/completions" "your question"
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import date
from typing import Callable, Iterable

import research

MAX_ITERATIONS = 6
MAX_RESULT_CHARS = 4000  # truncate tool output fed back to the model

TOOL_LINE_RE = re.compile(r"^\s*TOOL\s*:\s*(\w+)\s*(\{.*\})\s*$", re.M)


_GROUNDING_RULES = (
    "CRITICAL RULES for using tool results:\n"
    "1. Your training data is out of date. The current year may be later than "
    "what you learned. ALWAYS trust tool results over your own memory for any "
    "fact about dates, current events, people's roles, prices, or versions.\n"
    "2. Read ALL results, not just the first one. The answer may be in result "
    "#3, #4, or #5. Scan each 'snippet' field carefully.\n"
    "3. When giving a factual answer, quote the exact text from the tool "
    "result that supports it. Do NOT paraphrase from memory.\n"
    "4. If the results contradict your prior knowledge, the results win.\n"
    "5. If the results don't clearly answer the question, call another tool "
    "with a more specific query rather than guessing.\n"
    "6. If a tool returns an error (403, timeout, etc.), do NOT give up or "
    "explain the error to the user. Instead, try a DIFFERENT tool or a "
    "different query. For example, if fetch_url fails, try web_search or "
    "wikipedia for the same topic. Never end with an error explanation.\n"
    "7. Cite sources as URLs from the result's 'url' field."
)


def _build_system_prompt() -> str:
    tool_docs = []
    for name, meta in research.TOOLS.items():
        args_doc = ", ".join(f"{k}: {v}" for k, v in meta["args"].items())
        tool_docs.append(f'  - {name}({args_doc})\n    {meta["description"]}')

    return (
        f"Today's date is {date.today().isoformat()}.\n\n"
        "You are a research assistant with access to these tools:\n\n"
        + "\n".join(tool_docs)
        + "\n\n"
        + _GROUNDING_RULES
        + "\n\n"
        + "To call a tool, output EXACTLY one line in this format:\n"
        + 'TOOL: <tool_name> {"arg": "value"}\n\n'
        + "Examples:\n"
        + 'TOOL: web_search {"query": "latest AI breakthroughs 2025"}\n'
        + 'TOOL: wikipedia {"topic": "Marie Curie"}\n'
        + 'TOOL: fetch_url {"url": "https://example.com/article"}\n\n'
        + "After calling a tool, you will receive a RESULT: line with JSON. "
        + "Read every entry in the list before deciding.\n"
        + "You may call tools multiple times to gather enough information.\n"
        + "When you have enough information, respond with your final answer "
        + "as normal prose. Do NOT include a TOOL: line in your final answer."
    )


def _call_llm(endpoint: str, messages: list, max_tokens: int = 1024,
              temperature: float = 0.3, tools: list | None = None) -> dict:
    """POST to an OpenAI-compatible chat endpoint. Returns the full message dict
    from choices[0] so callers can inspect tool_calls if present."""
    body = {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": 0.9,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    payload = json.dumps(body).encode()
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]


# --- OpenAI tool-schema conversion ---

def _tools_as_openai_schema() -> list:
    """Convert research.TOOLS into OpenAI function-calling schema."""
    schemas = []
    for name, meta in research.TOOLS.items():
        # Build a loose JSON schema for the args — all strings for simplicity,
        # with one required field (the first arg listed).
        arg_names = list(meta["args"].keys())
        properties = {k: {"type": "string", "description": v} for k, v in meta["args"].items()}
        required = arg_names[:1]  # first arg is required
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": meta["description"],
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                    },
                },
            }
        )
    return schemas


def _parse_tool_call(content: str) -> tuple[str, dict] | None:
    m = TOOL_LINE_RE.search(content)
    if not m:
        return None
    name = m.group(1)
    try:
        args = json.loads(m.group(2))
    except json.JSONDecodeError:
        return None
    if not isinstance(args, dict):
        return None
    return name, args


def _truncate(obj: object, limit: int) -> str:
    s = json.dumps(obj, default=str, ensure_ascii=False)
    if len(s) <= limit:
        return s
    return s[:limit] + f"\n... (truncated, {len(s) - limit} more chars)"


def _run_native(
    endpoint: str,
    user_query: str,
    max_iterations: int,
    on_step: Callable[[str, object], None] | None,
    extra_system: str,
) -> dict | None:
    """Try running with OpenAI-spec native tool calling. Returns result dict
    on success, None if the model doesn't seem to understand tool_calls."""
    tool_schemas = _tools_as_openai_schema()
    system = (
        f"Today's date is {date.today().isoformat()}.\n\n"
        "You are a research assistant with access to web search, Wikipedia, "
        "DuckDuckGo, and URL fetching tools. Call tools to gather up-to-date "
        "information before answering.\n\n"
        + _GROUNDING_RULES
    )
    if extra_system:
        system += "\n\n" + extra_system

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_query},
    ]
    trace = []
    used_native_tools = False

    for i in range(max_iterations):
        try:
            msg = _call_llm(endpoint, messages, tools=tool_schemas)
        except Exception as e:
            # llama.cpp may reject unknown schemas on some models — fall through
            trace.append({"role": "error", "content": str(e)})
            return None

        tool_calls = msg.get("tool_calls") or []
        content = msg.get("content") or ""
        trace.append({"role": "assistant", "content": content, "tool_calls": tool_calls})

        if not tool_calls:
            # No tool call — if we never used a tool, fall back to text mode.
            if not used_native_tools and i == 0:
                return None
            if on_step:
                on_step("final", content)
            return {
                "answer": content,
                "steps": trace,
                "iterations": i + 1,
                "mode": "native",
            }

        used_native_tools = True
        # Append the assistant's tool_calls message verbatim so the model's
        # expected conversation state is preserved
        messages.append(
            {
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls,
            }
        )

        # Run each tool call and append a role:tool message
        for tc in tool_calls:
            fn = tc.get("function", {})
            name = fn.get("name", "")
            args_raw = fn.get("arguments", "{}")
            try:
                args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
            except json.JSONDecodeError:
                args = {}
            if on_step:
                on_step("tool_call", {"name": name, "args": args})

            result = research.run_tool(name, args)
            result_str = _truncate(result, MAX_RESULT_CHARS)
            if on_step:
                on_step("tool_result", result)

            trace.append({"role": "tool", "name": name, "content": result_str})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", ""),
                    "name": name,
                    "content": result_str,
                }
            )

    # Hit iteration cap — force final
    messages.append(
        {
            "role": "user",
            "content": "Budget exhausted. Give your best final answer now.",
        }
    )
    try:
        msg = _call_llm(endpoint, messages)
    except Exception as e:
        return None
    content = msg.get("content", "")
    trace.append({"role": "assistant", "content": content})
    if on_step:
        on_step("final", content)
    return {
        "answer": content,
        "steps": trace,
        "iterations": max_iterations,
        "mode": "native",
    }


def _run_text(
    endpoint: str,
    user_query: str,
    max_iterations: int,
    on_step: Callable[[str, object], None] | None,
    extra_system: str,
) -> dict:
    """Text-pattern fallback: model outputs `TOOL: name {json}` lines."""
    system = _build_system_prompt()
    if extra_system:
        system += "\n\n" + extra_system
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_query},
    ]
    trace = []

    for i in range(max_iterations):
        msg = _call_llm(endpoint, messages)
        content = msg.get("content", "")
        messages.append({"role": "assistant", "content": content})
        trace.append({"role": "assistant", "content": content})

        call = _parse_tool_call(content)
        if call is None:
            if on_step:
                on_step("final", content)
            return {
                "answer": content,
                "steps": trace,
                "iterations": i + 1,
                "mode": "text",
            }

        tool_name, tool_args = call
        if on_step:
            on_step("tool_call", {"name": tool_name, "args": tool_args})

        result = research.run_tool(tool_name, tool_args)
        result_str = _truncate(result, MAX_RESULT_CHARS)
        if on_step:
            on_step("tool_result", result)

        messages.append({"role": "user", "content": f"RESULT: {result_str}"})
        trace.append({"role": "tool", "name": tool_name, "content": result_str})

    messages.append(
        {
            "role": "user",
            "content": (
                "You've reached the max tool call budget. Based on what you "
                "have, give your best final answer now without another TOOL: line."
            ),
        }
    )
    msg = _call_llm(endpoint, messages)
    content = msg.get("content", "")
    trace.append({"role": "assistant", "content": content})
    if on_step:
        on_step("final", content)
    return {
        "answer": content,
        "steps": trace,
        "iterations": max_iterations,
        "mode": "text",
    }


def run_agent(
    endpoint: str,
    user_query: str,
    max_iterations: int = MAX_ITERATIONS,
    on_step: Callable[[str, object], None] | None = None,
    extra_system: str = "",
    force_mode: str | None = None,
) -> dict:
    """Run the research agent loop.

    Tries native OpenAI tool calling first, falls back to text-pattern loop
    if the model doesn't emit tool_calls. Set force_mode="native" or "text"
    to skip detection.

    Returns {"answer", "steps", "iterations", "mode"}.
    """
    if force_mode == "text":
        return _run_text(endpoint, user_query, max_iterations, on_step, extra_system)

    if force_mode == "native":
        result = _run_native(endpoint, user_query, max_iterations, on_step, extra_system)
        if result is None:
            raise RuntimeError("Native tool calling requested but the model did not use tools")
        return result

    # Auto: try native, fall back to text
    result = _run_native(endpoint, user_query, max_iterations, on_step, extra_system)
    if result is not None:
        return result
    return _run_text(endpoint, user_query, max_iterations, on_step, extra_system)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print('Usage: python agent.py <endpoint_url> "<query>"')
        print('  endpoint_url: e.g. http://<llm-host>:8080/v1/chat/completions')
        sys.exit(1)

    endpoint = sys.argv[1]
    query = " ".join(sys.argv[2:])

    def print_step(kind: str, payload: object):
        if kind == "tool_call":
            print(f"\n  → tool_call: {payload['name']}({json.dumps(payload['args'])})", flush=True)
        elif kind == "tool_result":
            preview = json.dumps(payload, default=str)[:200]
            print(f"    result: {preview}...", flush=True)
        elif kind == "final":
            print(f"\nFinal answer:\n{payload}", flush=True)

    print(f"Query: {query}\nEndpoint: {endpoint}\n")
    result = run_agent(endpoint, query, on_step=print_step)
    print(f"\n(Used {result['iterations']} iteration(s), mode={result.get('mode', 'unknown')})")
