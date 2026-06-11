FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src

RUN pip install --no-cache-dir -e .

# Port is set at runtime via SERVICENOW_MCP_PORT. EXPOSE is informational only.

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request,sys; p=os.environ.get('SERVICENOW_MCP_PORT','8080'); r=urllib.request.urlopen(f'http://localhost:{p}/healthz', timeout=4); sys.exit(0 if r.status==200 else 1)" || exit 1

CMD ["python", "-m", "servicenow_mcp"]
