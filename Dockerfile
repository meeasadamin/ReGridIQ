# ReGridIQ in one image. The default command runs the API; docker-compose.yml also runs the
# Streamlit app from the same image.
#   docker build -t regridiq .
#   docker run -p 8000:8000 regridiq        # then open http://localhost:8000/docs
FROM python:3.12-slim

# LightGBM needs the OpenMP runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# The dependencies first, so a code change doesn't reinstall them.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Run as an ordinary user, who may write only to data/ (the SQLite file, if no database is set).
RUN useradd --create-home --uid 1000 regridiq \
    && mkdir -p /app/data \
    && chown regridiq /app/data
USER regridiq

ENV PATH="/app/.venv/bin:$PATH" \
    REGRIDIQ_ROOT_DIR=/app

EXPOSE 8000 8501
CMD ["uvicorn", "regridiq.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
