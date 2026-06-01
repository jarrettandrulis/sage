"""
Gemma 4 Server — standalone OpenAI-compatible LLM on Sage.

Serves google/gemma-4-27b-it via /v1/chat/completions.
Other Sage tasks discover this server through sidecar shared state
at key "llm_server_url".
"""

import logging
import os
import socket
import threading
import time

import requests as http_requests
import torch
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from transformers import AutoModelForCausalLM, AutoTokenizer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("gemma-4-server")

MODEL_ID = os.environ.get("MODEL_ID", "google/gemma-4-27b-it")
HF_TOKEN = os.environ.get("HF_TOKEN")
PORT = int(os.environ.get("PORT", "8080"))
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

app = FastAPI(title="Gemma 4 Server")

model = None
tokenizer = None
lock = threading.Lock()


def load_model():
    global model, tokenizer
    logger.info(f"Loading model: {MODEL_ID} on {DEVICE}")
    if DEVICE == "cuda":
        logger.info(f"GPU: {torch.cuda.get_device_name(0)}")
        logger.info(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, token=HF_TOKEN)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID,
        torch_dtype=torch.float16,
        device_map="auto",
        token=HF_TOKEN,
    )
    model.eval()

    params = sum(p.numel() for p in model.parameters())
    logger.info(f"Model loaded: {params / 1e9:.1f}B params")


@app.on_event("startup")
async def startup_event():
    load_model()
    register_with_sidecar()


def register_with_sidecar():
    """Register server URL via sidecar shared state + pub/sub."""
    sidecar = os.environ.get("SAGE_SIDECAR_URL")
    if not sidecar:
        logger.warning("SAGE_SIDECAR_URL not set, skipping registration.")
        return

    hostname = socket.gethostname()
    server_url = f"http://{hostname}:{PORT}"

    # Shared state — other tasks can poll this key
    try:
        http_requests.post(
            f"{sidecar}/state/llm_server_url",
            json={"value": server_url},
            timeout=5,
        )
        logger.info(f"Published llm_server_url to shared state: {server_url}")
    except Exception as e:
        logger.warning(f"Shared state publish failed: {e}")

    # Pub/sub — tasks get notified immediately
    try:
        http_requests.post(
            f"{sidecar}/message/llm_ready",
            json={"payload": {"url": server_url, "model": MODEL_ID}},
            timeout=5,
        )
        logger.info("Published llm_ready message")
    except Exception as e:
        logger.warning(f"Pub/sub publish failed: {e}")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model": MODEL_ID,
        "device": DEVICE,
        "ready": model is not None,
    }


@app.get("/v1/models")
async def list_models():
    return {
        "data": [{"id": MODEL_ID, "object": "model"}],
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    data = await request.json()
    messages = data.get("messages", [])
    max_tokens = data.get("max_tokens", 512)
    temperature = data.get("temperature", 0.7)
    top_p = data.get("top_p", 1.0)
    top_k = data.get("top_k", 50)


    if not messages:
        raise HTTPException(status_code=400, detail="messages is required")

    # Flatten multimodal content blocks to text-only
    flat_messages = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if isinstance(content, list):
            text_parts = [item.get("text", "") for item in content if item.get("type") == "text"]
            content = "\n".join(text_parts)
        flat_messages.append({"role": role, "content": content})

    # Apply chat template
    if hasattr(tokenizer, "apply_chat_template"):
        prompt = tokenizer.apply_chat_template(flat_messages, tokenize=False, add_generation_prompt=True)
    else:
        parts = [f"{m['role']}: {m['content']}" for m in flat_messages]
        parts.append("assistant:")
        prompt = "\n".join(parts)

    with lock:
        inputs = tokenizer(prompt, return_tensors="pt").to(DEVICE)
        input_len = inputs["input_ids"].shape[1]

        with torch.no_grad():
            outputs = model.generate(
                **inputs,
                max_new_tokens=max_tokens,
                temperature=max(temperature, 0.01),
                top_p=top_p,
                top_k=top_k,
                do_sample=temperature > 0,
                pad_token_id=tokenizer.eos_token_id,
            )

        new_tokens = outputs[0][input_len:]
        response_text = tokenizer.decode(new_tokens, skip_special_tokens=True)

    return {
        "choices": [
            {
                "message": {"role": "assistant", "content": response_text.strip()},
                "finish_reason": "stop",
            }
        ],
        "model": MODEL_ID,
        "usage": {
            "prompt_tokens": input_len,
            "completion_tokens": len(new_tokens),
            "total_tokens": input_len + len(new_tokens),
        },
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
