FROM python:3.10-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install sagent requirements
COPY sagent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source and sage_api
COPY sagent/ /app/sagent/
COPY sage_api/ /app/sage_api/
COPY sagent/VERSION .

# Set environment variables
ENV PYTHONPATH="/app:/app/sage_api"
ENV SAGENT_DATA_DIR="/data"

# Create data directory
RUN mkdir -p /data/tasks /data/logs /data/artifacts

# Default command
ENTRYPOINT ["python3", "-m", "sagent.main"]
