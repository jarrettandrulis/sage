FROM docker.io/searxng/searxng:latest

# Override SearXNG config — enables JSON format, disables rate limiter
COPY settings.yml /etc/searxng/settings.yml

RUN python3 -c "from pathlib import Path; import secrets; p=Path('/etc/searxng/settings.yml'); p.write_text(p.read_text().replace('__SAGE_SEARXNG_SECRET__', secrets.token_hex(32)))"

# Port is controlled via SEARXNG_PORT env var (aliased to GRANIAN_PORT
# by the entrypoint). Set at runtime in MANIFEST.json.

EXPOSE 8888
