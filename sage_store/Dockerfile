FROM python:3.11-slim

WORKDIR /app

# This Dockerfile expects the repository root as the build context so sage_api
# is included in the final image.
COPY sage_store/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only runtime files; keep tests and local artifacts out of the deployment
# image.
COPY sage_store/MANIFEST.json ./
COPY sage_store/sage_store/ ./sage_store/
COPY sage_api/ ./sage_api/

ENV PYTHONPATH=/app

# Expose port
EXPOSE 54322

# Default command
CMD ["python3", "-m", "sage_store.main"]
