FROM sage-base:latest

ENV GPU_BACKEND=cuda
ENV PYTHONUNBUFFERED=1

# Install PyTorch CUDA + dependencies
RUN pip3 install --quiet --no-cache-dir \
    --extra-index-url https://download.pytorch.org/whl/cu124 \
    torch==2.5.1+cu124 \
    && pip3 install --quiet --no-cache-dir \
    "transformers>=4.49.0" accelerate sentencepiece protobuf requests fastapi uvicorn

WORKDIR /app
