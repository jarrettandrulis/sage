FROM sage-base:latest

ENV PYTHONUNBUFFERED=1

RUN pip3 install --no-cache-dir --break-system-packages \
    fastapi uvicorn requests \
    || pip3 install --no-cache-dir fastapi uvicorn requests

WORKDIR /app
