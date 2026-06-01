FROM ghcr.io/ggml-org/llama.cpp:server-rocm

ENV GPU_BACKEND=rocm
ENV PYTHONUNBUFFERED=1
ENV HSA_OVERRIDE_GFX_VERSION=11.0.0

# Sage bind-mounts its task dir over /app, shadowing the base image's files.
# Move the entire /app dir to /opt/llama-cpp so llama-server and all its
# shared libraries survive the mount. The base image has everything at the
# top of /app (not in /app/lib subdirectory).
RUN cp -a /app /opt/llama-cpp
ENV LD_LIBRARY_PATH=/opt/llama-cpp:/opt/rocm/lib:${LD_LIBRARY_PATH}

# Install Python + huggingface_hub for model download
RUN apt-get update && apt-get install -y python3 python3-pip curl && rm -rf /var/lib/apt/lists/* \
    && (pip3 install --no-cache-dir --break-system-packages huggingface_hub requests \
        || pip3 install --no-cache-dir huggingface_hub requests)

RUN groupadd -f video && groupadd -f render

COPY main.py /app/main.py
WORKDIR /app
ENTRYPOINT []
