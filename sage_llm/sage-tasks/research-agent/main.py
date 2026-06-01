"""
Research Agent Service — runs on Sage, exposes tools over HTTP.

Endpoints:
  GET  /health                  — liveness check
  POST /search                  — {"query": "..."}        → web_search results
  POST /wikipedia               — {"topic": "..."}         → article summary
  POST /duckduckgo              — {"query": "..."}         → DDG instant answer
  POST /fetch                   — {"url": "..."}           → stripped page text
  POST /research                — {"query": "...", "model_url": "...", "max_iterations": 6}
                                    → full agent loop, returns {answer, steps, iterations}
  GET  /tools                   — lists all available tools

The /research endpoint is the main one — it takes a query and an LLM endpoint
(e.g. http://<llm-host>:8080/v1/chat/completions, served by one of the llama.cpp
tasks on the same Sage cluster) and runs the ReAct-style agent loop, returning
the final synthesized answer with full trace of tool calls and results.

Clients inside the Sage cluster should point SEARXNG_URL at the local
self-hosted SearXNG. Default picks it up from SEARXNG_URL env var.
"""

import json
import logging
import os
import socket
import threading

import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Request

import agent
import research

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("research-agent")

PORT = int(os.environ.get("PORT", "8899"))

app = FastAPI(title="Sage Research Agent")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "tools": list(research.TOOLS.keys()),
        "searxng": research.SEARXNG_URL,
    }


@app.get("/tools")
async def list_tools():
    return {
        name: {
            "description": meta["description"],
            "args": meta["args"],
        }
        for name, meta in research.TOOLS.items()
    }


@app.post("/search")
async def search(req: Request):
    body = await req.json()
    query = body.get("query", "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query required")
    num = int(body.get("num_results", 5))
    return {"results": research.web_search(query, num_results=num)}


@app.post("/wikipedia")
async def wikipedia_route(req: Request):
    body = await req.json()
    topic = body.get("topic", "").strip()
    if not topic:
        raise HTTPException(status_code=400, detail="topic required")
    sentences = int(body.get("sentences", 5))
    return research.wikipedia(topic, sentences=sentences)


@app.post("/duckduckgo")
async def ddg_route(req: Request):
    body = await req.json()
    query = body.get("query", "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query required")
    return research.duckduckgo(query)


@app.post("/fetch")
async def fetch_route(req: Request):
    body = await req.json()
    url = body.get("url", "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url required")
    max_chars = int(body.get("max_chars", 4000))
    return research.fetch_url(url, max_chars=max_chars)


@app.post("/research")
async def research_route(req: Request):
    body = await req.json()
    query = body.get("query", "").strip()
    model_url = body.get("model_url", "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query required")
    if not model_url:
        raise HTTPException(
            status_code=400,
            detail="model_url required (e.g. http://<llm-host>:8080/v1/chat/completions)",
        )
    max_iterations = int(body.get("max_iterations", 6))
    extra_system = body.get("extra_system", "")

    try:
        result = agent.run_agent(
            endpoint=model_url,
            user_query=query,
            max_iterations=max_iterations,
            extra_system=extra_system,
        )
        return result
    except Exception as e:
        logger.exception("Agent loop failed")
        raise HTTPException(status_code=500, detail=f"agent failed: {e}")


def _local_ip() -> str:
    """Return the local outbound IP (so clients outside the Sage network
    can reach us by address instead of container hostname)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((os.environ.get("SAGE_LAN_PROBE_IP", "8.8.8.8"), 80))  # any IP; just to pick the right interface
            return s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        return socket.gethostname()  # fallback


def register_with_sidecar():
    sidecar = os.environ.get("SAGE_SIDECAR_URL")
    if not sidecar:
        logger.warning("SAGE_SIDECAR_URL not set, skipping registration.")
        return

    server_url = f"http://{_local_ip()}:{PORT}"
    try:
        requests.post(
            f"{sidecar}/state/research_agent_url",
            json={"value": server_url},
            timeout=5,
        )
        logger.info(f"Published research_agent_url: {server_url}")
    except Exception as e:
        logger.warning(f"Shared state publish failed: {e}")

    try:
        requests.post(
            f"{sidecar}/message/research_agent_ready",
            json={"payload": {"url": server_url, "tools": list(research.TOOLS.keys())}},
            timeout=5,
        )
        logger.info("Published research_agent_ready message")
    except Exception as e:
        logger.warning(f"Pub/sub publish failed: {e}")


@app.on_event("startup")
async def startup():
    logger.info(f"Research Agent starting on port {PORT}")
    logger.info(f"SearXNG backend: {research.SEARXNG_URL}")
    logger.info(f"Tools: {list(research.TOOLS.keys())}")
    threading.Thread(target=register_with_sidecar, daemon=True).start()


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
