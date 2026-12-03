# autoidm-transform pins numpy==1.26.4, whose last prebuilt wheel is Python 3.12.
FROM ghcr.io/astral-sh/uv:python3.12-trixie-slim
RUN pip uninstall -y --root-user-action=ignore pip
# meltano.yml installs the MeltanoLabs plugins from GitHub.
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --user-group --create-home pdt \
    && mkdir -p /workspace/salesforce-netsuite-customer-sync && chown -R pdt:pdt /workspace
USER pdt
COPY --chown=pdt:pdt .pdt-lifecycle /opt/pdt-lifecycle
RUN uv sync --script /opt/pdt-lifecycle/pdt/lifecycle.py
WORKDIR /workspace/salesforce-netsuite-customer-sync
ENV PDT_PROJECT=/workspace NO_COLOR=1 DBT_USE_COLORS=false PYTHONUNBUFFERED=1
COPY --chown=pdt:pdt salesforce-netsuite-customer-sync/run.py .
RUN uv sync --script run.py && rm -rf "$(uv python dir)"/*/lib/python*/site-packages/pip*
COPY --chown=pdt:pdt . /workspace
RUN uv sync --script scripts/sf-refresh-token-keyvault.py
RUN uv run --script run.py --install-only
ENTRYPOINT ["sh", "-c", "stop() { kill -s $1 $pid; wait $pid; finish $?; }; finish() { echo \"pdt: exit $1\"; exit $1; }; trap \"stop TERM\" TERM; trap \"stop INT\" INT; uv run --script /opt/pdt-lifecycle/pdt/lifecycle.py -- uv run --script run.py & pid=$!; wait $pid; finish $?"]
