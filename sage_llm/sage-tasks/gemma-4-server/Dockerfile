FROM sage-base:latest

ENV GPU_BACKEND=rocm
ENV PYTHONUNBUFFERED=1
ENV HSA_OVERRIDE_GFX_VERSION=11.0.0

# Ensure video/render groups exist for ROCm GPU access
RUN groupadd -f video && groupadd -f render

# Install PyTorch ROCm + dependencies
RUN pip3 install --quiet --no-cache-dir \
    --extra-index-url https://download.pytorch.org/whl/rocm6.2 \
    torch==2.5.1+rocm6.2 \
    && pip3 install --quiet --no-cache-dir \
    transformers accelerate sentencepiece protobuf requests fastapi uvicorn

WORKDIR /app
