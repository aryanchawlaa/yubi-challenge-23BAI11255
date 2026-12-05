# Reproducible image: base pinned by multi-arch index digest, every Python
# dependency (incl. transitive) pinned by version AND sha256 in requirements.lock.
FROM python:3.12.15-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Wheels only (no source builds) and hash-checked: a changed artifact fails the build.
COPY requirements.lock ./
RUN pip install --require-hashes --only-binary=:all: --no-deps -r requirements.lock

RUN useradd --create-home --uid 10001 app && chown app:app /app
COPY --chown=app:app pyproject.toml policies.yaml ./
COPY --chown=app:app src ./src
COPY --chown=app:app tests ./tests
COPY --chown=app:app samples ./samples
USER app

# Default: test suite (unit, edge-case, property/invariant), then the end-to-end
# pipeline. Other entry points: `python -m voiceguard audit --input - < calls.jsonl`.
CMD ["sh", "-c", "python -m pytest && python -m voiceguard pipeline --out out"]
