FROM ghcr.io/ggml-org/llama.cpp:server-cuda

ENV GPU_BACKEND=cuda
ENV PYTHONUNBUFFERED=1

# Sage bind-mounts its task dir over /app, shadowing the base image's files.
# Move the entire /app dir to /opt/llama-cpp so llama-server and all its
# shared libraries survive the mount.
RUN cp -a /app /opt/llama-cpp
ENV LD_LIBRARY_PATH=/opt/llama-cpp:/usr/local/cuda/lib64:${LD_LIBRARY_PATH}

# Install Python + huggingface_hub for model download
RUN apt-get update && apt-get install -y python3 python3-pip curl && rm -rf /var/lib/apt/lists/* \
    && (pip3 install --no-cache-dir --break-system-packages huggingface_hub requests \
        || pip3 install --no-cache-dir huggingface_hub requests)

COPY main.py /app/main.py
WORKDIR /app
ENTRYPOINT []
