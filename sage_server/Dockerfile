FROM python:3.11-slim

WORKDIR /app

# This Dockerfile expects the repository root as the build context so sage_api
# is included in the final image.
COPY sage_server/requirements.txt .
RUN grep -Ev '^(alembic|netifaces|psycopg2-binary|sqlalchemy)' requirements.txt > runtime-requirements.txt \
    && pip install --no-cache-dir -r runtime-requirements.txt \
    && rm runtime-requirements.txt

# Copy only runtime files; keep local databases, packages, logs, migrations,
# and tests out of the public deployment image.
COPY sage_server/MANIFEST.json ./
COPY sage_server/sage_server/ ./sage_server/
COPY sage_api/ ./sage_api/

ENV PYTHONPATH=/app

# Expose port
EXPOSE 54321

# Default command
CMD ["python3", "-m", "sage_server.main"]
