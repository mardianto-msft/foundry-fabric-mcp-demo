# Adventure Works MCP server for Claude (azure.yaml service "mcp"). Build context: repository root.
# Supply chain: base images are pinned by digest, the .NET runtime is copied from Microsoft's runtime image (no install
# script), and Python packages are installed from a hash-pinned lockfile.
# To update: bump the digests (`docker pull <image> && docker inspect --format '{{index .RepoDigests 0}}' <image>`)
# and regenerate requirements.lock (see the README).

# .NET 10 runtime for Power Fx evaluation in the declarative workflow (pythonnet).
FROM mcr.microsoft.com/dotnet/runtime:10.0@sha256:116e9caba2b281671b9157a5ca8d1171ec0868b5cd00272500ab13a6dc384a48 AS dotnet

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV DOTNET_ROOT=/opt/dotnet PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Power Fx needs ICU (en-US culture).
RUN apt-get update \
    && apt-get install -y --no-install-recommends $(apt-cache search --names-only '^libicu[0-9]+$' | cut -d' ' -f1) \
    && rm -rf /var/lib/apt/lists/*
COPY --from=dotnet /usr/share/dotnet /opt/dotnet

WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes --no-deps -r requirements.lock
COPY foundry/workflows/adventureworks-orchestrator.workflow.yaml foundry/workflows/
COPY src/ src/

RUN useradd --uid 10001 --create-home app && chown -R app /app
USER app
EXPOSE 8000
CMD ["python", "src/server.py"]
