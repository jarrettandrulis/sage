# LLM Models Registry

Curated list of open LLM models for deployment on a Sage cluster.

## Hardware tiers

Capacity bands the model entries below refer to. Adjust to the actual nodes
in your Sage cluster:

| Backend | VRAM tier | Usable models |
|---------|-----------|---------------|
| **CUDA** | ~10 GB | Up to ~5B params in fp16/bf16 |
| **ROCm** | ~32 GB | Up to ~15B params in fp16/bf16 |
| **ROCm** | ~64 GB | Up to ~30B params in fp16/bf16 |
| **ROCm** | ~96 GB | Up to ~45B params in fp16/bf16 |

GGUF quants relax these significantly — see `GGUF_MODELS.md`.

---

## Tiny (1-3B params)

Fits any node, including small ~10 GB CUDA cards.

### 1. Gemma 3 1B
- **HF ID:** `google/gemma-3-1b-it`
- **VRAM (bf16):** ~2.5 GB
- **RAM to load:** ~8 GB
- **Backend:** CUDA or ROCm
- **Notes:** Tiny but surprisingly capable. Good for fast lightweight teaching.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("google/gemma-3-1b-it")
  model = AutoModelForCausalLM.from_pretrained("google/gemma-3-1b-it")
  ```

### 2. Llama 3.2 1B
- **HF ID:** `meta-llama/Llama-3.2-1B-Instruct`
- **VRAM (bf16):** ~2.5 GB
- **RAM to load:** ~8 GB
- **Backend:** CUDA or ROCm
- **Notes:** Meta's smallest chat model.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("meta-llama/Llama-3.2-1B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("meta-llama/Llama-3.2-1B-Instruct")
  ```

### 3. Llama 3.2 3B
- **HF ID:** `meta-llama/Llama-3.2-3B-Instruct`
- **VRAM (bf16):** ~6 GB
- **RAM to load:** ~12 GB
- **Backend:** CUDA or ROCm
- **Notes:** Strong for size, fits comfortably on a small CUDA node.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("meta-llama/Llama-3.2-3B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("meta-llama/Llama-3.2-3B-Instruct")
  ```

### 4. Qwen 2.5 3B
- **HF ID:** `Qwen/Qwen2.5-3B-Instruct`
- **VRAM (bf16):** ~6 GB
- **RAM to load:** ~12 GB
- **Backend:** CUDA or ROCm
- **Notes:** Great multilingual, strong at code.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-3B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("Qwen/Qwen2.5-3B-Instruct")
  ```

### 5. Phi-4 Mini
- **HF ID:** `microsoft/Phi-4-mini-instruct`
- **VRAM (bf16):** ~7.5 GB
- **RAM to load:** ~16 GB
- **Backend:** CUDA or ROCm
- **Notes:** Strong reasoning and code. MIT license. Good for structured output.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-3B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("Qwen/Qwen2.5-3B-Instruct")
  ```

---

## Small (4-8B params)

Borderline on small CUDA nodes (4B only); comfortable on ROCm nodes.

### 6. Gemma 3 4B
- **HF ID:** `google/gemma-3-4b-it`
- **VRAM (bf16):** ~8 GB
- **RAM to load:** ~16 GB
- **Backend:** CUDA or ROCm
- **Notes:** Multimodal (text + image). Apache-ish license. A reasonable fit for a small CUDA card.
- **Loader code:**
  ```python
  from transformers import AutoProcessor, AutoModelForImageTextToText
  processor = AutoProcessor.from_pretrained("google/gemma-3-4b-it")
  model = AutoModelForImageTextToText.from_pretrained("google/gemma-3-4b-it")
  ```

### 7. Gemma 4 E4B
- **HF ID:** `google/gemma-4-E4B`
- **VRAM (bf16):** ~8 GB
- **RAM to load:** ~16 GB
- **Backend:** CUDA or ROCm
- **Notes:** Newer gen, multimodal. Uses `AutoProcessor` + `AutoModelForImageTextToText`.
- **Loader code:**
  ```python
  from transformers import AutoProcessor, AutoModelForImageTextToText
  processor = AutoProcessor.from_pretrained("google/gemma-4-E4B")
  model = AutoModelForImageTextToText.from_pretrained("google/gemma-4-E4B")
  ```

### 8. Llama 3.1 8B
- **HF ID:** `meta-llama/Llama-3.1-8B-Instruct`
- **VRAM (bf16):** ~16 GB
- **RAM to load:** ~20 GB
- **Backend:** ROCm (too big for CUDA)
- **Notes:** Meta's workhorse, very well supported.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("meta-llama/Llama-3.1-8B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("meta-llama/Llama-3.1-8B-Instruct")
  ```

### 9. Qwen 2.5 7B
- **HF ID:** `Qwen/Qwen2.5-7B-Instruct`
- **VRAM (bf16):** ~14 GB
- **RAM to load:** ~20 GB
- **Backend:** ROCm (too big for CUDA)
- **Notes:** Top of the 7B class. Strong at code, math, reasoning, multilingual.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-7B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("Qwen/Qwen2.5-7B-Instruct")
  ```

---

## Medium (12-14B params)

Needs a ~32 GB ROCm node or larger.

### 11. Phi-4
- **HF ID:** `microsoft/phi-4`
- **VRAM (bf16):** ~28 GB
- **RAM to load:** ~32 GB
- **Backend:** ROCm
- **Notes:** 14B, punches above its weight. MIT license.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("microsoft/phi-4")
  model = AutoModelForCausalLM.from_pretrained("microsoft/phi-4")
  ```

### 12. Gemma 3 12B
- **HF ID:** `google/gemma-3-12b-it`
- **VRAM (bf16):** ~24 GB
- **RAM to load:** ~32 GB
- **Backend:** ROCm
- **Notes:** Multimodal, strong mid-size option.
- **Loader code:**
  ```python
  from transformers import AutoProcessor, AutoModelForImageTextToText
  processor = AutoProcessor.from_pretrained("google/gemma-3-12b-it")
  model = AutoModelForImageTextToText.from_pretrained("google/gemma-3-12b-it")
  ```

### 13. Qwen 2.5 14B
- **HF ID:** `Qwen/Qwen2.5-14B-Instruct`
- **VRAM (bf16):** ~28 GB
- **RAM to load:** ~32 GB
- **Backend:** ROCm
- **Notes:** Excellent reasoning for size.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-14B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("Qwen/Qwen2.5-14B-Instruct")
  ```

---

## Large (24-32B params)

Needs a ~64 GB ROCm node, comfortable on ~96 GB.

### 15. Gemma 3 27B
- **HF ID:** `google/gemma-3-27b-it`
- **VRAM (bf16):** ~54 GB
- **RAM to load:** ~60 GB
- **Backend:** ROCm
- **Notes:** Multimodal. Google's best open model pre-Gemma 4.
- **Loader code:**
  ```python
  from transformers import AutoProcessor, AutoModelForImageTextToText
  processor = AutoProcessor.from_pretrained("google/gemma-3-27b-it")
  model = AutoModelForImageTextToText.from_pretrained("google/gemma-3-27b-it")
  ```

### 16. Gemma 4 27B
- **HF ID:** `google/gemma-4-27b-it`
- **VRAM (bf16):** ~54 GB
- **RAM to load:** ~60 GB
- **Backend:** ROCm
- **Notes:** Comfortable on a 64 GB ROCm node. Uses `AutoModelForCausalLM` + `AutoTokenizer`.
- **Loader code:**
  ```python
  from transformers import AutoProcessor, AutoModelForImageTextToText
  processor = AutoProcessor.from_pretrained("google/gemma-4-26B-A4B-it")
  model = AutoModelForImageTextToText.from_pretrained("google/gemma-4-26B-A4B-it")
  ```

### 17. Qwen 2.5 32B
- **HF ID:** `Qwen/Qwen2.5-32B-Instruct`
- **VRAM (bf16):** ~64 GB
- **RAM to load:** ~72 GB
- **Backend:** ROCm
- **Notes:** Near-flagship open model. Tight on a 64 GB ROCm node, comfortable on 96 GB.
- **Loader code:**
  ```python
  from transformers import AutoTokenizer, AutoModelForCausalLM
  tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-32B-Instruct")
  model = AutoModelForCausalLM.from_pretrained("Qwen/Qwen2.5-32B-Instruct")
  ```

---
