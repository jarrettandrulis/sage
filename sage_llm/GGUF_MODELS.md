# GGUF Models Registry (llama.cpp Engine)

Quantized models for deployment via llama.cpp. This is the **primary registry**
for deploying LLM servers on Sage — llama.cpp is faster, uses less VRAM, loads
with minimal RAM (mmap), and handles huge models on limited hardware.

At deploy time, the task's `main.py` calls `list_repo_files(GGUF_REPO)` and picks
the GGUF whose name ends in `-<QUANT>.gguf`. So the filename naming convention
(bartowski's `google_gemma-3-1b-it-Q5_K_M.gguf` vs older `gemma-3-1b-it.Q5_K_M.gguf`)
doesn't matter — we just specify the repo and the quant level.

At deploy time, `deploy.py` prompts for llama-server flags (e.g. `--embedding`,
`--flash-attn`). Models can specify default flags via an optional **Flags** field.

## Hardware tiers

Capacity bands the model entries below refer to. Adjust to the actual nodes
in your Sage cluster:

| Backend | VRAM tier | RAM tier |
|---------|-----------|----------|
| CUDA | ~10 GB | ~32 GB |
| ROCm | ~32 GB | ~64 GB |
| ROCm | ~64 GB | ~64 GB |
| ROCm | ~96 GB | ~32 GB |

VRAM estimates below are approximate at the default quant level. llama.cpp loads
weights via mmap so RAM usage during load is minimal (~2 GB regardless of model size).

---

## Tiny (1-3B params)

### 1. Gemma 3 1B
- **GGUF Repo:** `bartowski/google_gemma-3-1b-it-GGUF`
- **Quant:** `Q6_K`
- **VRAM:** ~1.5 GB
- **Backend:** CUDA or ROCm
- **Notes:** Tiny but capable. Q6_K is near-lossless at this size.

### 2. Llama 3.2 1B
- **GGUF Repo:** `bartowski/Llama-3.2-1B-Instruct-GGUF`
- **Quant:** `Q6_K`
- **VRAM:** ~1.5 GB
- **Backend:** CUDA or ROCm
- **Notes:** Meta's smallest chat model.

### 3. Llama 3.2 3B
- **GGUF Repo:** `bartowski/Llama-3.2-3B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~3 GB
- **Backend:** CUDA or ROCm
- **Notes:** Strong for size, fits on small CUDA node with tons of headroom.

### 4. Qwen 2.5 3B
- **GGUF Repo:** `bartowski/Qwen2.5-3B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~3 GB
- **Backend:** CUDA or ROCm
- **Notes:** Great multilingual, strong at code.

### 5. Phi-4 Mini
- **GGUF Repo:** `bartowski/Phi-4-mini-instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~3.5 GB
- **Backend:** CUDA or ROCm
- **Notes:** Strong reasoning and code. MIT license.

---

## Small (4-8B params)

### 6. Gemma 3 4B
- **GGUF Repo:** `bartowski/google_gemma-3-4b-it-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~3.5 GB
- **Backend:** CUDA or ROCm
- **Notes:** Text-only in llama.cpp (vision stripped).

### 7. Llama 3.1 8B
- **GGUF Repo:** `bartowski/Meta-Llama-3.1-8B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~6 GB
- **Backend:** CUDA or ROCm
- **Notes:** Meta's workhorse. Fits on small CUDA node now.

### 8. Qwen 2.5 7B
- **GGUF Repo:** `bartowski/Qwen2.5-7B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~5.5 GB
- **Backend:** CUDA or ROCm
- **Notes:** Top 7B class. Fits on small CUDA node with llama.cpp.

### 9. Mistral 7B v0.3
- **GGUF Repo:** `bartowski/Mistral-7B-Instruct-v0.3-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~5.5 GB
- **Backend:** CUDA or ROCm
- **Notes:** Classic, Apache 2.0.

---

## Medium (12-14B params)

### 10. Phi-4
- **GGUF Repo:** `bartowski/phi-4-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~10.5 GB
- **Backend:** ROCm
- **Notes:** 14B. Use Q4_K_M for small CUDA node if needed.

### 11. Gemma 3 12B
- **GGUF Repo:** `bartowski/google_gemma-3-12b-it-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~9 GB
- **Backend:** CUDA or ROCm
- **Notes:** Text-only under llama.cpp.

### 12. Qwen 2.5 14B
- **GGUF Repo:** `bartowski/Qwen2.5-14B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~11 GB
- **Backend:** ROCm
- **Notes:** Excellent reasoning for size.

---

## Large (24-32B params)

### 13. Gemma 3 27B
- **GGUF Repo:** `bartowski/google_gemma-3-27b-it-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~20 GB
- **Backend:** ROCm
- **Notes:** Text-only under llama.cpp. Was 54 GB in bf16, now 20 GB.

### 14. Gemma 4 26B (MoE)
- **GGUF Repo:** `unsloth/gemma-4-26B-A4B-it-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~20 GB
- **Backend:** ROCm
- **Notes:** MoE variant — 26B total, 4B active per token. Unsloth Dynamic (UD) quants.

### 15. Gemma 4 31B
- **GGUF Repo:** `bartowski/google_gemma-4-31B-it-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~23 GB
- **Backend:** ROCm
- **Notes:** Dense 31B variant. Stronger than the 26B MoE at single-request inference.

### 16. Qwen 2.5 32B
- **GGUF Repo:** `bartowski/Qwen2.5-32B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~23 GB
- **Backend:** ROCm
- **Notes:** Near-flagship. Fits on any ROCm node with room to spare.

### 17. Qwen3 30B-A3B Instruct (MoE)
- **GGUF Repo:** `unsloth/Qwen3-30B-A3B-Instruct-2507-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~21 GB
- **Backend:** ROCm
- **Notes:** 30B total, 3B active per token — punches well above its active-param weight while keeping inference cheap. 2507 refresh of the original Qwen3 30B-A3B. Apache 2.0. Unsloth Dynamic quants — use UD- prefix variants if you want UD-Q4_K_XL etc. Recommended params: temperature=0.7, top_p=0.8, top_k=20.

### 18. Qwen3 30B-A3B Thinking (MoE)
- **GGUF Repo:** `unsloth/Qwen3-30B-A3B-Thinking-2507-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~21 GB
- **Backend:** ROCm
- **Notes:** Reasoning variant of 30B-A3B — emits `<think>...</think>` chains before answering. Use for math/code/agent tasks where deliberation helps. Recommended params: temperature=0.6, top_p=0.95, top_k=20. Bump `--ctx-size` (≥16k) since reasoning chains eat tokens.

### 19. Qwen3 Coder 30B-A3B (MoE)
- **GGUF Repo:** `unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~21 GB
- **Backend:** ROCm
- **Notes:** Code-tuned 30B-A3B MoE — strong on agentic code workflows and tool calls. Apache 2.0. Native function-calling support; pairs well with the research-agent's OpenAI-spec `tools` path. Recommended params: temperature=0.7, top_p=0.8.

---

## Huge (70B+ params) — now viable

### 20. Llama 3.3 70B
- **GGUF Repo:** `bartowski/Llama-3.3-70B-Instruct-GGUF`
- **Quant:** `Q4_K_M`
- **VRAM:** ~43 GB
- **Backend:** ROCm
- **Notes:** Meta's current flagship. Fits on a 64 GB ROCm node, comfortable on 96 GB.

### 21. Qwen 2.5 72B
- **GGUF Repo:** `bartowski/Qwen2.5-72B-Instruct-GGUF`
- **Quant:** `Q4_K_M`
- **VRAM:** ~45 GB
- **Backend:** ROCm
- **Notes:** Top-tier open model.

### 22. Mixtral 8x7B Instruct (MoE)
- **GGUF Repo:** `TheBloke/Mixtral-8x7B-Instruct-v0.1-GGUF`
- **Quant:** `Q5_K_M`
- **VRAM:** ~33 GB
- **Backend:** ROCm
- **Notes:** Classic 47B-A13B MoE (8 experts, 2 active). Apache 2.0. Older but reliable, native OpenAI-spec tool calling. Drop to `Q4_K_M` (~28 GB) on a 64 GB ROCm node for headroom. Filename pattern is `mixtral-8x7b-instruct-v0.1.Q5_K_M.gguf` (lowercase, dot-separated) — the launcher's case-insensitive `-Q5_K_M.gguf` suffix match still picks it up.

### 23. GLM-4.5-Air (MoE)
- **GGUF Repo:** `unsloth/GLM-4.5-Air-GGUF`
- **Quant:** `Q4_K_M`
- **VRAM:** ~63 GB
- **Backend:** ROCm
- **Notes:** 106B total, 12B active per token — Zhipu's flagship-tier MoE. Top open-model scores on agentic/tool-use benchmarks. Fits a 64 GB ROCm node at Q3 (~48 GB) or a 96 GB ROCm node at Q4 with room for KV. Unsloth Dynamic quants — use UD- prefix.

### 24. Llama 4 Scout (MoE)
- **GGUF Repo:** `unsloth/Llama-4-Scout-17B-16E-Instruct-GGUF`
- **Quant:** `Q4_K_M`
- **VRAM:** ~62 GB
- **Backend:** ROCm
- **Notes:** 109B total, 17B active per token (16 experts). Meta's first Llama 4 release. Long-context strength (10M native, but cap `--ctx-size` to keep KV reasonable). Needs a 96 GB ROCm node at Q4; a 64 GB ROCm node needs Q3 (~48 GB). Vision tower stripped under llama.cpp — text-only.

---

## Massive (200B+ params) — MoE flagships

### 25. MiniMax M2.7 (IQ3)
- **GGUF Repo:** `unsloth/MiniMax-M2.7-GGUF`
- **Quant:** `UD-IQ3_XXS`
- **VRAM:** ~80 GB
- **Backend:** ROCm
- **Notes:** 229B MoE flagship at 3-bit. Fits fully on a 96 GB ROCm node with ~16 GB headroom for KV cache. Recommended params: temperature=1.0, top_p=0.95, top_k=40. Do NOT use CUDA 13.2. Unsloth Dynamic quants — use UD- prefix.

### 26. MiniMax M2.7 (IQ4)
- **GGUF Repo:** `unsloth/MiniMax-M2.7-GGUF`
- **Quant:** `UD-IQ4_XS`
- **VRAM:** ~108 GB (partial GPU offload on 96 GB ROCm node, remainder on CPU)
- **Backend:** ROCm
- **Notes:** 229B MoE flagship at 4-bit — higher quality than IQ3 but needs partial offload. 96 GB ROCm node only — offload ~96 GB to GPU, rest to CPU via N_GPU_LAYERS tuning. Needs 128GB+ addressable memory (VRAM+RAM). Recommended params: temperature=1.0, top_p=0.95, top_k=40. Do NOT use CUDA 13.2. Unsloth Dynamic quants — use UD- prefix.

### 27. Qwen3 235B-A22B Instruct (MoE)
- **GGUF Repo:** `unsloth/Qwen3-235B-A22B-Instruct-2507-GGUF`
- **Quant:** `UD-IQ3_XXS`
- **VRAM:** ~95 GB
- **Backend:** ROCm
- **Notes:** 235B total, 22B active per token — Qwen's flagship MoE. 2507 refresh. Fits a 96 GB ROCm node at IQ3_XXS with thin headroom — drop to `UD-IQ2_M` (~80 GB) if KV cache pressure shows up. Apache 2.0. Recommended params: temperature=0.7, top_p=0.8, top_k=20. Unsloth Dynamic quants — use UD- prefix.

### 28. Qwen3 235B-A22B Thinking (MoE)
- **GGUF Repo:** `unsloth/Qwen3-235B-A22B-Thinking-2507-GGUF`
- **Quant:** `UD-IQ3_XXS`
- **VRAM:** ~95 GB
- **Backend:** ROCm
- **Notes:** Reasoning variant of 235B-A22B — emits `<think>...</think>` chains. SOTA-class open reasoning, rivals MiniMax M2.7 on math/code. 96 GB ROCm node only. Bump `--ctx-size` (≥32k) since reasoning chains are long. Recommended params: temperature=0.6, top_p=0.95, top_k=20. Drop to `UD-IQ2_M` if VRAM is tight.

---

## Embedding models

Dedicated semantic-encoder servers. Not for completion — deploy alongside a completion LLM so embedding calls don't queue behind the heavy model's single inference slot. Use `--pooling mean` for BERT-style encoders; a typical consumer handles both pooled and per-token returns.

### 29. Snowflake Arctic Embed L
- **GGUF Repo:** `ChristianAzinn/snowflake-arctic-embed-l-gguf`
- **Quant:** `f16`
- **VRAM:** ~1.5 GB
- **Backend:** CUDA or ROCm
- **Flags:** `--embedding --pooling cls`
- **Notes:** 335M params, BERT encoder with native CLS pooling. 1024-dim output. Top-tier MTEB retrieval (~55.9, vs BGE-small ~51.7 / BGE-large ~54.3). Well-tested with llama.cpp. Crank `PARALLEL` to 8 so multiple embedding calls can run concurrently. Use for `KnowledgeStore.embedding_fn` so retrieval doesn't queue behind the teacher LLM's single inference slot. Repo uses uppercase `.GGUF` extension — the launcher `main.py` and `deploy.py` both filter case-insensitively to match. Previously tried `nomic-embed-text-v1.5`: produced 4096-dim noisy vectors (llama.cpp nomic integration appears broken at current base-image version) — avoid until upstream fixes land.

### 30. BGE Small EN v1.5
- **GGUF Repo:** `ChristianAzinn/bge-small-en-v1.5-gguf`
- **Quant:** `Q8_0`
- **VRAM:** ~0.5 GB
- **Backend:** CUDA or ROCm
- **Flags:** `--embedding --pooling cls`
- **Notes:** 33M params, 384-dim. Lightweight alternative if VRAM is tight. MTEB ~51.7 — prefer Arctic Embed L if you can spare the VRAM.

### 31. Llama Embed Nemotron 8B
- **GGUF Repo:** `mradermacher/llama-embed-nemotron-8b-GGUF`
- **Quant:** `Q6_K`
- **VRAM:** ~7 GB
- **Backend:** ROCm (too big for ~10 GB CUDA)
- **Flags:** `--embedding --pooling mean`
- **Notes:** NVIDIA's 8B embedding model, Llama-3.1-8B base with bidirectional attention. 4096-dim output. Purpose-built for retrieval, reranking, semantic similarity, and classification. Much larger than BGE/Arctic but significantly stronger on reasoning-heavy retrieval tasks. Use mean pooling (standard for this model family). Consider `--pooling=rank` when using for reranking specifically. Available quants: Q2_K, Q3_K_{S,M,L}, Q4_K_{S,M}, Q6_K, Q8_0, f16 (no Q5 in this repo).

### 32. all-MiniLM-L6-v2
- **GGUF Repo:** `second-state/All-MiniLM-L6-v2-Embedding-GGUF`
- **Quant:** `Q8_0`
- **VRAM:** ~0.1 GB
- **Backend:** CUDA or ROCm
- **Flags:** `--embedding --pooling mean`
- **Notes:** 22M params, 384-dim. The classic sentence-transformers baseline — tiny, fast, and ubiquitous (matches what most off-the-shelf RAG tutorials and existing pgvector/Chroma indexes assume). MTEB ~56.3 average — surprisingly competitive for the size. Mean pooling per the upstream model card (NOT CLS). Use when compatibility with an existing 384-dim index matters more than raw retrieval quality; otherwise prefer Arctic Embed L. Quant barely matters at 22M params — Q8_0 is effectively lossless at 25 MB.
